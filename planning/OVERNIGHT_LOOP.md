# Overnight Roadmap Loop — operator runbook

Implements ROADMAP tasks, one per fresh headless Claude session, up to `--workers N` at once
(DEC-372); lands each worker's commit behind a gate, ticking it in the same commit, and keeps
going until the queue drains. Built 2026-07-31. Design rationale and the
Windows port analysis: `OVERNIGHT_LOOP_PLAN.md`.

---

## Quick start

**The loop runs only in a dedicated git worktree** (ISSUE-139). In the primary checkout it
refuses to start: sessions commit with `git add -A`, so a concurrent interactive edit would be
swept into a roadmap commit nobody gated. From the primary checkout, once:

```bash
# 1. a worktree on its own branch (the loop also refuses to run on main), in its own parent
#    folder: the pool creates its -int and -w<k> worktrees beside it
mkdir -p C:/Users/lohan/loops/NPCSystem
git worktree add C:/Users/lohan/loops/NPCSystem/NPCSystem-loop -b auto/roadmap-night main
cd C:/Users/lohan/loops/NPCSystem/NPCSystem-loop

# 2. a FRESH .venv — do not link the primary one: its editable install imports the
#    primary checkout's src/, so the gate would test the wrong code
python -m venv .venv
.venv/Scripts/python.exe -m pip install -e ".[dev]"
.venv/Scripts/python.exe -m pip install -r demo_game/requirements.txt  # pygame for the demo gate

# 3. the .env (API_KEY for the Makefile, settings for the tests)
cp C:/Users/lohan/Documents/hackathons/GameEngine/NPCSystem/.env .env

# 4. one hand-run green gate, so the first red the loop sees is not the environment
make check                                # must be green; the FIRST run on a fresh
                                          # .venv is slow (cold caches, ~55 min measured)

# 5. keep Docker Desktop and Ollama running all night: live-check tasks rebuild the
#    isolated eval stack (app :8001, neo4j :7688) from their own commit with
#    scripts/eval_stack_at.sh, and reset its Neo4j — keep nothing you need in it

# 6. start the loop — from the worktree
git status --porcelain                    # must be empty
bash scripts/expand_loop.sh --max-tasks 1 # watch one task, foreground
```

The preflight refuses, with the command to fix it, when run in the primary checkout, when
`.venv` is missing or cannot import `pytest`/`mypy`/`ruff`, or when `.env` is missing. It also refuses when
the `claude` login has expired (ISSUE-396) or the last slow gate was red (ISSUE-407, `--ack-red`). Before
a later night, bring the worktree's branch up to date (`git merge` or `git rebase` onto the
work branch) and re-run `make check` there.

Then widen: `--max-phases 1`, then a real night. Three workers run by default (`--workers N` changes it):

```bash
bash scripts/expand_loop.sh --start-at 20:00 --stop-at 08:00
bash scripts/expand_loop.sh --dry-run                 # print the dispatch schedule only
bash scripts/expand_loop.sh --status                  # queue, what could start, pool branches
```

## Parallel workers (DEC-372)

- **Worktrees.** The loop worktree (`NPCSystem-loop`) holds the loop branch and the driver.
  Beside it the driver creates, once, `NPCSystem-loop-int` (the integrator) and
  `NPCSystem-loop-w1..wN` (workers), each with its own `.venv` (several minutes the first time;
  reinstalled only when `pyproject.toml` changes). Never edit in them by hand.
- **Order.** `roadmap_cursor.py --ready` starts a task when every id on its mandatory `Deps:`
  line is ticked; tasks naming one existing path never run together; a task naming a ledger
  (ROADMAP, ISSUES, DECISIONS, PATTERNS, `loc_baseline.txt`) or driving the eval stack runs alone.
- **A worker** implements on `loop/<task>`, runs the targeted tests and `make check-fast`
  (Neo4j unset, so integration tests skip), writes issues to `planning/inbox/<task>.md`, and
  makes one commit ending `Loop-Status: TASK_COMPLETE`. It never ticks.
- **The integrator** (`scripts/loop_integrate.py`) replays that commit onto the loop branch's
  tip in `-int`, ticks the task and numbers its issues, as one commit; the driver gates it
  (`make check-fast` + `make test`) and fast-forwards the loop branch. Failed tests are rerun
  alone once. A conflict or a red gate sends the task back, starting from its failed commit with the
  failure text. LOC growth never blocks; each change is a row in `planning/loc_log.csv` (DEC-379).
- **The slow tier** (`make check` + `make test-integration-fresh`) runs every `T2_EVERY` landings
  and at the end, in the background (DEC-412). An exclusive task waits while it runs. Red freezes landings and
  lists the suspect commits in the morning report. Integration tests that skipped are red too
  (DEC-387), so Docker must stay up: the loop starts it at launch, or refuses to run.
- **Failures block dependents, not the night**, up to `MAX_BLOCKED_TASKS`. An edit to a frozen path blocks its
  task and is kept on `loop-failed/<task>-frozen`; a rewritten history still halts the night.
- **Crash recovery** needs nothing: a relaunch lands any `loop/<task>` branch whose tip says
  `Loop-Status: TASK_COMPLETE` and whose task is unticked, and reruns the rest.

**After editing a loop script by hand, run `make test-loop`.** `make check` does not run the Git Bash
self-tests (DEC-378), and Linux CI skips them. The T1 gate runs them on every landing through `make test`.

## Stale lock recovery

The loop takes a `mkdir` lock at `planning/.loop-state/loop.lock/` holding its pid.
A killed run (Ctrl-C mid-teardown, power cut, `taskkill`) can leave it behind.

- **Holder pid dead** — reclaimed automatically on the next launch; you never see it.
- **Holder pid alive** — the launch aborts with
  `FATAL: another loop holds …/loop.lock (pid N)`. Either a loop really is running, or the
  stale pid has been reused by an unrelated process (common under MSYS). Check first:

```bash
ps -p "$(cat planning/.loop-state/loop.lock/pid)"   # is it a loop? (bash expand_loop.sh)
rm -rf planning/.loop-state/loop.lock               # only if no loop is running
```

The FATAL message and `bash scripts/expand_loop.sh --help` print the same recovery.

## Pausing (going offline)

To lose network without killing the run, pause it. Nothing new starts; running tasks
finish and land, then the loop idles. It never interrupts a running task. Use these from PowerShell, from any
directory. Git Bash must be called by its full path, because bare `bash` is the WSL shim:

```powershell
$loop = 'C:\Users\lohan\loops\NPCSystem\NPCSystem-loop\scripts\expand_loop.sh'
& 'C:\Program Files\Git\bin\bash.exe' $loop --pause         # request the pause
& 'C:\Program Files\Git\bin\bash.exe' $loop --pause-status  # repeat until it says idle
& 'C:\Program Files\Git\bin\bash.exe' $loop --resume        # back online
```

- `pause requested (task still running …)` means **do not disconnect yet**. A task that
  loses network mid-session ends with no status token; its one resume (below) needs the
  network too, and if that also ends tokenless the run halts.
- `paused (idle — safe to disconnect)` means the loop has written `.loop-state/paused` and is
  checking every `PAUSE_POLL_SECS`. The lock, docker services, counters and stop deadline are
  all kept.
- The request (`.loop-state/pause`) survives a restart. A loop launched while it exists
  logs a warning and idles until `--resume`.

## The pieces

| File | Role |
|---|---|
| `scripts/expand_loop.sh` | The driver: preflight, the worker session, clocks, pause. Bash, no state of its own. |
| `scripts/loop_pool.sh` | The pool: dispatch, landing, the slow tier, crash recovery (DEC-372). |
| `scripts/loop_integrate.py` | The integrator: one worker commit + tick + issue ids, as one commit. |
| `scripts/loop.config.sh` | Every knob. Edit this, not the loop. |
| `scripts/loop_gates.py` | Gate decomposition + frozen paths for the repair scanner. |
| `scripts/loop_compat.sh` | Windows substitutes: lock, tree-kill, UTF-8, services. |
| `scripts/roadmap_cursor.py` | The ONLY reader/writer of the roadmap grammar (`--ready`, `--lint-deps`, `--mark`). |
| `scripts/_roadmap_cursor_core.py` | Pure parse/mark logic behind the cursor. |
| `scripts/_roadmap_dag.py` | Pure dependency logic: what may start now, and the `Deps:` lint. |
| `scripts/worktree_guard.py` | Halts on a task that wrote into a worktree not the loop's own. |
| `scripts/quiet_gate.py` | Runs a make gate; prints `GREEN` or only the failed targets' last lines. |
| `scripts/loop_usage.py` | One row per session in `.loop-logs/usage.csv`: calls, context, tokens. |
| `.claude/commands/expand-linear-next.md` | The worker contract. The driver sends it on stdin, then the task. |
| `.claude/commands/expand-linear-resume.md` | The prompt that continues a tokenless or limit-cut session. |

`gate_baseline.py`, `classify_gate_failure.py`, `scan_fix_diff.py` and `/fix-make-failure`
served the serial loop's red-gate path and are no longer called by the driver (ISSUE-405).

## The work queue

Only tasks between `<!-- LOOP:QUEUE start -->` and `<!-- LOOP:QUEUE end -->` in
`ROADMAP.md` exist to the loop. Currently **EVAL-P0..P24** (Program 3 released 2026-08-09, DEC-160). **19 open tasks elsewhere in the
file** (Phase PERF, Phase EVAL, two bullets inside `## Completed`, Parked, optional PR-9)
are deliberately unreachable. To widen, move the `end` marker — never delete the fence.

```bash
make roadmap-verify                         # after ANY hand edit
python scripts/roadmap_cursor.py --status   # per-phase queue summary
python scripts/roadmap_cursor.py --list-flagged
```

A task is skipped without spending a session if its body carries `⚠️ ask-gate`, `(live`,
or `⏸️`. Today that is EVAL-P0.3, EVAL-P0.4, EVAL-P1.2, EVAL-P6.3.

### Owner-run tasks: the loop stops, it does not skip (DEC-361)

A task whose block carries a line of exactly this form is gated on the owner's own run:

```
Owner-run: `make judge-agreement-run` evidence: `planning/evidence/a.txt`, `planning/evidence/b.txt`
```

One backticked command, then `evidence:` and one or more backticked repo-relative paths. The
cursor (`_roadmap_cursor_core.py`) is the only reader; `make roadmap-verify` reports a line
that starts `Owner-run:` but does not parse, so a typo cannot silently dispatch the task.

Before spawning any session the driver runs `roadmap_cursor.py --owner-run-check <task>`:

- **Any evidence file absent, untracked by git, or whose first line after any `#`
  header is not `status: complete`** (exit 3): the loop logs
  `owner run needed: <command>` and the missing paths, writes the same into
  `overnight_logs/human_verification.md`, and **blocks that task and its dependents** for
  the run (DEC-372; independent tasks carry on). Run the command by hand, let its evidence
  be committed, relaunch the loop.
- **Every file present, tracked and complete** (exit 0): dispatched as normal. The task's spec is then
  "verify the evidence, commit if modified, tick"; it never runs the command.
- **The check itself fails** (any other exit): the loop halts rather than dispatching.

The contract with the owner's command: a file exists at an evidence path **only** when that
run is complete; it is written atomically with `status: complete` as its first line after a `#` header, and the
command commits it itself. Today T31.4c and T31.4d carry the marker.

### Long-run lint: `make check-roadmap-long-runs` (in `make check`)

Fails when an open queue task's block asks for a long run and carries no `Owner-run:` line.
The patterns are deliberately few and explicit (`LONG_RUN_PATTERNS` in
`_roadmap_cursor_core.py`), matched per line, case-insensitive:

| Pattern | Catches |
|---|---|
| `\bfull judge` | "full judge-agreement run", "full judge run" |
| `judge-agreement` with no `--limit` on the same line | an unbounded `make check-judge-agreement` |
| `\bfull eval(uation)? run` | a full eval run |
| `\bbatch run` | a live batch run |
| `mixtral` | the 26.4 GB judge model by name |

Fix a finding by adding the `Owner-run:` line, or by bounding the run (`ARGS="--limit 5"`).
Widen the list when a new long run appears; do not loosen it to silence a finding.

## Morning review

1. `overnight_logs/human_verification.md` — everything the night wants a human for (gitignored; not committed).
2. `git log --oneline` — one commit per landed task. A red gate never lands: blocked
   tasks are in the report, their work on `loop/<task>` branches (`--status` lists them).
3. A `slow gate (T2) red` entry lists the commits since the last green slow gate: one of
   them broke `make check` or the integration tests, and landings stopped there. A `slow gate
   (T2) could not run` entry is Docker or the eval stack, not a commit. Either way the loop refuses to
   start again (`.loop-state/t2-red` names the sha and the log): fix the cause and relaunch with `--ack-red`.
4. The session log's two end-of-run reports. Neither is a gate: neither fails a task nor
   turns anything red, and both always let the run finish.
   - `deferred work (end):` — flagged tasks the loop never dispatches (`make roadmap-audit`).
   - `demo-run-live:` — the scripted demo played through **real API calls** (T2.4,
     DEC-280(a)). The loop rebuilds the isolated eval stack at HEAD
     (`scripts/eval_stack_at.sh HEAD --reset`), reseeds it, and runs `make demo-run-live`.
     `PASS acts_reached=12/12 ...` is logged; `stack unavailable` (Docker down, or the
     rebuild/seed failed) is logged and nothing else happens; a `FAIL`, a hang, a stale
     image or a crash lands in `overnight_logs/human_verification.md` as **live demo broke**, with the
     act and scene it died in. This is the only nightly check that boots the app —
     `make check` never does, which is how the WS slot leak and the tick-5 defeat got past
     every gate. By hand: `make eval-stack-reset && make eval-stack-up && make
     eval-stack-seed && make demo-run-live` (exit 0 pass, 1 demo broke, 2 no stack).
5. ~~`planning/soft_review.md`~~ — deleted 2026-08-28 (DEC-225/DEC-227): 305 lines of
   loop-generated findings that nothing read. The loop rework (R6) must not recreate an
   unread output; findings go to `ISSUES.md` or nowhere.

## Flags

`--workers N` · `--t2-every N` · `--max-blocked N` · `--max-tasks N` · `--max-phases N` ·
`--start-at HH:MM` · `--stop-at HH:MM` · `--timeout-secs N` · `--model M` · `--no-review` ·
`--with-services` · `--push` · `--allow-main` · `--commit-dirty` · `--dry-run` · `--ack` · `--ack-red` ·
control-only (act and exit): `--pause` · `--resume` · `--pause-status` · `--status`

## Tolerances (why one bad test does not cost the night)

| Knob | Default | Meaning |
|---|---|---|
| `WORKERS` | 3 | tasks implemented at once |
| `T2_EVERY` | 8 | landings between slow-tier runs |
| `MAX_LAND_ATTEMPTS` | 2 | reruns of a task whose landing conflicts or whose T1 gate is red |
| `MAX_BLOCKED_TASKS` | 4 | blocked tasks in one run before the night halts |
| `WORKER_PYTEST_WORKERS` | 2 | xdist workers per worker, so N workers do not oversubscribe the box |

## Services (`--with-services`, default OFF)

Boots the dev Neo4j once at startup, and stops the loop's containers at exit. The slow tier does
not need it: it runs the integration tests on the eval stack's Neo4j (DEC-387).

The mixtral judge is deliberately NOT loop work: 26.44 GB on a 12 GB GPU means CPU
inference. Judging is a deliberate batch (see `OVERNIGHT_LOOP_PLAN.md` §6.4), run by the
owner; the owner-run marker and the long-run lint above enforce it.

## Resume once on no status token (DEC-361)

Every task session is started with a fresh `claude -p … --session-id <uuid>` (a v4 UUID
generated in bash). If it ends with no bare `AUTO_STATUS:` line, the driver resumes **that
same session once** with `--resume <uuid>` and the prompt in
`.claude/commands/expand-linear-resume.md` (finish in the foreground or clean the tree and
halt, then print the token). The resume gets its own log, `task-<id>-resume-<ts>.log`, and
the same post-session guards (frozen paths, worktree leak, timeout) run
again after it. The task is blocked only if the resume is also tokenless.

Not resumed this way: a usage-limit log (next section), a timeout (rc 124, blocked),
and a transient failure. After each wait in `TRANSIENT_RETRY_SLEEP_SECS` (1, 5 and 15 minutes), a log
holding only `Execution error` is re-run fresh (ISSUE-370), and one holding only `API Error: Unable to
connect to API` continues its session (ISSUE-388). Then the task is blocked.

## Waiting out a usage limit (DEC-379)

On a limit the pool drains, lands what is finished, and waits **in the same process** until the reset the
message names, plus 5 minutes. Flags, stop time, blocked list and attempt counts are kept. Each cut-off session
then continues with `--resume` in its own worktree (`.loop-state/resume-w<k>`); it starts fresh only if that
is impossible. There is no cap on the number of waits: only `--stop-at` bounds the run, and it defaults to `none` (DEC-380). If the reset falls past the
stop time the run ends, and the next launch continues the sessions. A second limit within
`MIN_SECS_BETWEEN_USAGE_WAITS` of a wait stops the run.

## What a worker session is given (DEC-379)

The contract, the sprint goal, the phase intro and its one task (`roadmap_cursor.py --brief <task>`), on stdin.
`CLAUDE_LEAN_ARGS` and `LOOP_SETTINGS` in `loop.config.sh` drop user plugins, rules, hooks, MCP servers, the CLI's git
guide and the Skill and Agent tools; auto-memory is off and effort is `medium` (DEC-380). The exact prompt is kept beside each log as `task-*.log.prompt`.

## Owner-run: judge agreement (T31.4c/d, DEC-360) — not loop work

The three mixtral agreement judges (tone, then commits, then affirms; about 15 h on this
machine, so plan on two nights) run by hand, in the foreground, **from the loop worktree**,
with the loop stopped:

```powershell
cd C:\Users\lohan\loops\NPCSystem\NPCSystem-loop
& 'C:\Program Files\Git\bin\bash.exe' scripts/judge_agreement_run.sh   # = make judge-agreement-run
```

- **Refuses to start** (and changes nothing) when the loop holds `planning/.loop-state/loop.lock`
  (exit 3), when Ollama is unreachable or `mixtral:8x7b` is not pulled, or when the judge is an
  Opus model (exit 2). While it runs it holds that same lock, so the loop cannot start.
- **Progress** shows in the same window: a pending-records / ETA line at start, then
  `[<judge>] N/M judged, ~X min left` every 5 records.
- **To stop:** Ctrl-C. The per-record checkpoint (`planning/.loop-state/judge_agreement/`,
  git-ignored) is kept and the lock released; the tree stays clean.
- **To resume:** run the same command again. It continues at the first unjudged record and
  skips every judge whose evidence is already committed.
- **Finished** when it prints `all judge-agreement evidence committed` and `git log` shows
  three `chore(evidence): T31.4 agreement for <judge>` commits. Each evidence file
  (`planning/evidence/T31.4_agreement_<judge>.txt`) starts `status: complete` and carries
  agreement, kappa (or `undefined`), n_scored, infra failures, git HEAD, judge model and Ollama
  digest, and the ground-truth and prompt sha256.
- `STOPPED: … consecutive judge infra failures` (exit 1) means Ollama died: restart it and
  re-run; nothing is lost.

Until all three files are committed, the loop stops at T31.4c/d with
`owner run needed: make judge-agreement-run` (the owner-run marker above).

## Validating a change to the loop — without burning a night

`scripts/expand_loop.sh` is exercised end-to-end by a throwaway rig with stub gates and a
fake `claude` earlier on `PATH`: the whole loop runs in ~40 s with **zero model calls**.
Two bugs were caught this way during the build (a double phase boundary, and
`checkpoint_reports` silently failing on a missing pathspec). Rebuild the rig before
touching the loop. When copying a fixed script into the rig, copy it **after** any
`git reset --hard` — a tracked script gets reverted otherwise.

## Sharing the machine with other loops (DEC-376)

- **GPU:** one lock, `%LOCALAPPDATA%\hackathons\gpu.lock`, shared with AssetLab generation and NpcDemoUnity. An
  exclusive task that drives the eval stack (`STACK=1` in `roadmap_cursor.py --ready`) waits for it (next poll); a
  ledger-only exclusive task takes no lock (DEC-377); the live demo waits up to `GPU_LOCK_WAIT_SECS`, then skips. The holder
  unloads Ollama's models before releasing. `cat "$LOCALAPPDATA/hackathons/gpu.lock/owner"` shows who holds it.
  For GPU work by hand, use `bash scripts/gpu_run.sh --owner <name> -- <command>`: it waits for the lock, and unloads and releases
  however the command ends. Not inside a loop task, where the loop already holds the lock.
- **Claude usage:** both loops use one account; on a limit this loop sleeps until the reset the message names.
- **Never** touch the `npc-engine-release` worktree (`../_work/NPCSystem/npc-engine-release`) during a night: the worktree guard stops the loop.

## Known Windows facts

- `timeout` reports 124 but leaves the process tree alive → all timeouts go through
  `compat_run_timeout`, which reaps via `taskkill //T //F` and **verifies** the reap.
- Every Python child runs with `PYTHONUTF8=1`; the roadmap is full of `—→✅⚠️` and a
  cp1252 child dies on it.
- `core.autocrlf=false`, and the cursor reads and writes `ROADMAP.md` with `newline=""`, so a
  `--mark` keeps whatever line endings the file has (LF as of 2026-11-26) and touches two
  lines, not thousands.
- Disable Windows sleep, or the run dies at the first suspend.
