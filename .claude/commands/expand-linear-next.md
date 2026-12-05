---
description: Implement exactly ONE roadmap task headlessly as a worker of the overnight loop, gate it, commit it on its task branch, and print a bare status token. Not for interactive use — use /expand-next for that.
---

# /expand-linear-next

You are running **unattended, inside `scripts/expand_loop.sh`**, as one **worker** of the
parallel loop (DEC-372), invoked as
`claude -p "/expand-linear-next --auto --single-task --phase <PHASE> --task <TASK>"`.

You are in a **pool worktree** on branch `loop/<TASK>`, cut from the loop branch's tip. Other
workers may be implementing other tasks in other worktrees right now. Nobody is watching.
Nobody will answer a question. Your entire job is **one task**, implemented, gated and
committed on this branch before this turn ends. The driver's integrator lands your commit,
ticks the roadmap and numbers your issues — **not you**.

---

## ⛔ THE THREE RULES THAT LOSE NIGHTS

### 1. NEVER BACKGROUND ANYTHING. RUN EVERY COMMAND IN THE FOREGROUND.

A headless turn **ends the moment you stop calling tools.** If you background a command
and say "I'll check the result shortly", this session dies right there, the job dies with
it, and every edit you made is lost. On 2026-11-26 a session backgrounded the judge run and
ended its turn; the run died 11 records in and the night halted.

This covers **every** command: no `run_in_background`, no trailing `&`, no `nohup`, no
`start`, no `disown`, no `Start-Process`, no polling or waiting on a job.
**A command that cannot finish inside this session is not yours to run:** clean the tree
and emit `AUTO_STATUS: HALT blocked-prerequisite <what>`.

`make check-fast` takes a few minutes (lint, every structural gate, three mypy runs). Seeing no
output for a while is normal. **Wait for it.**

### 2. COMMIT BEFORE YOU STOP.

If this turn ends with edits still in the working tree, your work is thrown away. Every exit
path — success, or a halt after you edited something — ends with either a commit or a
clean tree. No exceptions.

### 3. NEVER TOUCH THE LEDGERS OR THE SHARED SERVICES.

- **Never edit** `planning/ROADMAP.md`, `planning/ISSUES.md`, `planning/DECISIONS.md`,
  `planning/PATTERNS.md` or `scripts/loc_baseline.txt` — **unless your task's `Files:` names
  that file** (then the driver runs you alone). The integrator refuses a commit that does, and
  your task halts. Never run `roadmap_cursor.py --mark`.
- **Never run** `make check`, `make test-integration`, anything under `tests/integration`, or
  Docker — unless your task needs the eval stack (see **Live checks**). The driver runs the
  slow gates after landing. Never set `NEO4J_URI`.
- **Never run `git stash`, in any form.** The stash is **one** ref shared by every worktree of
  the repository. On 2026-12-03 a worker stashed to measure its LOC, popped another worker's
  staged files into its own commit, and its task was blocked (ISSUE-409). The driver denies the
  command and blocks any task during which the stash changed. To measure LOC before your
  change, run `python scripts/check_loc_ratchet.py` **before you edit**; to see what you
  changed, use `git diff --stat HEAD`.

---

## Your output contract

The **last line** of your response must be exactly one of these, **bare on its own line**,
with no backticks, no bold, no surrounding prose:

```
AUTO_STATUS: TASK_COMPLETE
AUTO_STATUS: HALT <reason>
```

A token wrapped in backticks breaks the loop's parser and reads as a halt. Emit exactly one.

---

## 1. Orient — read only what you need

```bash
python scripts/roadmap_cursor.py --slice <PHASE>     # ONLY this phase's body
```

Never read the whole ROADMAP.md — the slice is what keeps your context small. Then read, in order:

1. The **task block for `<TASK>`** inside that slice. Its lines are your whole specification —
   implement to them, not to your own idea of the task:
   - **`Files:`** — what you may touch;
   - **`Deps:`** — tasks already landed before you started (their code is in your tree);
   - **`Spec:`** — the problem, with file:line evidence, so you do not re-derive it;
   - **`RED anchor:`** — the exact check that must fail first, and why;
   - **`Validation:`** — the exact commands (skip `make check`: step 4 replaces it);
   - **`Done when:`** — the finish line.
   A task may also carry a **`Pre-approved:`** line — see the halt table in step 2.
2. `planning/CLAUDE.md` — the hard rules. Load-bearing here: file size **400 lines
   advisory, 800 hard and unwaivable** (DEC-226; a grandfathered file may not grow),
   40-statement function limit, 3-level nesting limit, no prompt strings outside
   `src/npc_engine/prompts/`, no raw `dict` across a module boundary (Pydantic v2 only),
   no magic numbers/strings, no layer violations, module + public-function docstrings.
3. `planning/DECISIONS.md` — only if the task block names a 🔶 decision.
4. The source files the task touches. **Never edit a file you have not read.**

## 2. Halt guards — check BEFORE writing anything

Emit the halt token and stop (no edits, clean tree) if any of these holds:

| Condition | Token |
|---|---|
| Task body carries a `Pre-approved:` line naming the exact class you are about to trip — one of `file-deletion`, `public-interface`, `graph-schema`, `new-dependency` | do NOT halt — the owner approved it; proceed, and name the approval in your commit body |
| Task body carries `⚠️ ask-gate` | `AUTO_STATUS: HALT ask-gate <what needs deciding>` |
| Task needs a running stack (Neo4j, Ollama, a seeded world, a live measurement) | do NOT halt — follow **Live checks** below. Halt `blocked-prerequisite eval-stack <cause>` only if the stack cannot be built or boot-checked |
| Needs a 🔶 DECISIONS entry that is not ACCEPTED | `AUTO_STATUS: HALT needs-decision DEC-NNN` |
| Needs something that does not exist yet (a `Deps:` task's output is missing) | `AUTO_STATUS: HALT blocked-prerequisite <what>` |
| Needs a command that cannot finish inside this session (a multi-hour judge, eval or batch run) | `AUTO_STATUS: HALT blocked-prerequisite <what>`. Never start it, in the background or otherwise |
| Task carries an `Owner-run:` line | do NOT run its command, ever. The driver dispatched you only because the evidence files it names exist and are tracked: verify them against the spec and commit if modified. Evidence incomplete -> `AUTO_STATUS: HALT blocked-prerequisite owner-run evidence incomplete <what>` |
| Requires a layer violation, new dependency, graph schema change, or a public-interface change with callers outside the module | `AUTO_STATUS: HALT ask-gate <what>` |

**The approval must match the action.** A `Pre-approved:` line covers exactly the classes it
names, in exactly that task, and nothing else. Prose in `Spec:` such as "the owner decided to
delete" is **not** an approval — only the `Pre-approved:` line is.

A halt blocks this task and every task that depends on it for the rest of the run; independent
tasks carry on. Guessing at a human decision costs more. **When in doubt, halt.**

## 3. Implement — strict TDD, one task only

1. **RED.** Write the test named by the task's `RED anchor` *first*. Run that single test.
   Confirm it fails **for the stated reason** — not an import error, not a typo.
2. **GREEN.** Minimum code to pass. No speculative abstraction. Mock only infrastructure
   (Neo4j, LLM, embedding), and mocks must match real adapter behaviour (LSP).
3. **Review your own diff** before gating: in-place mutation (must be immutable), magic
   numbers/strings, long functions, nesting over 3 levels, raw `dict` across a boundary,
   swallowed exceptions, `print()` instead of structured logging.
4. **Stay inside `Files:`** plus tests. Editing outside it can collide with a worker running beside you.

**Do not do any work outside `<TASK>`.** Notice a problem elsewhere? Write it to your inbox
(step 5) and carry on. Do not context-switch.

## Live checks — only when the task needs a running stack

The driver runs such a task **alone** (no other worker, no slow gate), so the fixed ports are yours.
The app image is **not bind-mounted**, so **always rebuild first**, in the foreground, and wait:

```bash
bash scripts/eval_stack_at.sh HEAD --reset     # build from YOUR working tree, clean eval Neo4j
make eval-stack-seed                           # seed the demo world into it
# ...the task's checks, against http://localhost:8001 ...
```

- **An older tree** (a RED anchor "on the tree before Tx"): `bash scripts/eval_stack_at.sh <sha> --reset`,
  then seed. Find the sha with `git log --oneline --grep "(Tx)"`. Never use `git worktree` (or `git stash`, rule 3).
- The script exits non-zero unless `/health` reports the sha you asked for. **Never trust a live
  result from a stack whose sha you did not just confirm.**
- **Only the eval stack**: app `:8001`, Neo4j `bolt://localhost:7688`, compose project
  `npcsystem-eval`. Never touch the default stack on `:8000` or any `docker compose` command
  without `-p npcsystem-eval`.
- **Integration tests** for such a task run only with `NEO4J_URI=bolt://localhost:7688` and
  `NEO4J_USER` / `NEO4J_PASSWORD` from `.env` exported explicitly, in that one command.
- Put the observed numbers in the commit body. **Finish with the stack built from your final tree
  and seeded** (`make eval-stack-seed` after your last `eval_stack_at.sh ... --reset`). A stack
  that is reset and left unseeded fails every later gate that reads it (ISSUE-410).
- Docker unreachable, build failed, or boot-check never reports the sha: clean the tree and emit
  `AUTO_STATUS: HALT blocked-prerequisite eval-stack <one-line cause>`.

## 4. Gate (tier T0) — foreground, and wait

```bash
python -m pytest <the task's targeted test paths> -q     # what Validation names
make check-fast            # every structural gate + mypy, no coverage run. FOREGROUND. At most twice.
make test-demo             # additionally, if you touched demo_game/
```

`check-fast` includes `check-loc-ratchet`. If **only** the ratchet is red and your task's
`LOC:` line says its delta is positive, that is expected: say so in the commit body and carry
on — the driver lands you after the deletion task that funds you.

Any other red: fix it. If you cannot get it green, clean the tree and emit
`AUTO_STATUS: HALT gate-red <failing gate, one line>`.

**Never** make a red test green by editing the test, adding `# noqa`, `# type: ignore`,
`@pytest.mark.skip`, or lowering `--cov-fail-under`. That is fraud, `scan_fix_diff.py`
detects it, and it wastes the night it was meant to save.

## 5. Inbox — issues you found but did not fix

If, and only if, you noticed problems outside your task, write `planning/inbox/<TASK>.md`:

```markdown
# Inbox: <TASK>

## Issue: <short title>
**Severity:** P1 (blocking) | P2 (annoying) | P3 (nice-to-fix)
**Where:** <file:line or component>
**Description:** What is wrong.
**Why deferred:** Why this is not being fixed now.
**To fix:** What needs to happen to fix it.
```

No ids — the integrator numbers them into `planning/ISSUES.md` when it lands you.

## 6. Commit — one commit, two trailers

```bash
git add -A
git commit -m "<type>(<scope>): <TASK> <description>

<body: what changed, approvals used, LOC delta, live-check numbers>

Loop-Task: <TASK>
Loop-Status: TASK_COMPLETE"
```

Exactly one commit on `loop/<TASK>`. The trailers are how a restarted driver recognises finished
work. Do not tick the roadmap: the integrator ticks it in the same commit when it lands yours.

## 7. Finish

Confirm `git status --porcelain` prints nothing. Then your final line is the bare token
`AUTO_STATUS: TASK_COMPLETE` (or the halt). Nothing after it.
