# audit-2026-11 — unattended multi-night repository audit

Replaces `/full-review`, `/fix-next`, `/fix-parallel` (DEC-328). Lives outside the Rule 1 LOC ratchet
(`project-harness/`, not `scripts/`). `PROMPT.md` is the brief this was built from.

**Goal:** before a large push into new features and a demo game, clean up and strengthen the repo: simpler code and a
legible organisation (*a new engineer can say what every top-level folder is for in 5 minutes, and no folder is a heap of
loose files*). Git history is the archive: the audit proposes deletion, never `archive/` folders. It may challenge the
project's own rules.

## Launch / watch / resume

Git Bash by full path (bare `bash` from PowerShell is the WSL shim):

```powershell
Start-Process -FilePath "C:\Program Files\Git\bin\bash.exe" -WindowStyle Hidden `
  -ArgumentList '-c','cd /c/Users/lohan/Documents/hackathons/NPCSystem && exec bash project-harness/audit-2026-11/run_audit.sh > project-harness/audit-2026-11/logs/launcher.log 2>&1'
```

- **Watch:** `STATUS.md` (rewritten after every agent): per-agent state, attempts, flags, last limit hit, next wake-up, and whether Part 1 is complete. `logs/runner.log` is the narrative.
- **Resume after a crash, limit or reboot:** run the **same command again**. An agent is *done* when its outputs exist and pass `validate.py`; finished agents are skipped, nothing needs reconciling.
- **Dry run:** `bash run_audit.sh --dry-run` prints manifest, dependency waves and resolved commands, touching nothing.
- **Knobs (env):** `AUDIT_PARALLEL` (2), `AUDIT_TIMEOUT_MIN` (per-agent, else the manifest column), `AUDIT_MAX_LIMIT_RESTARTS` (6), `AUDIT_MAX_WALL_SECS` (216000), `AUDIT_MAX_CONSEC_FAILS` (4), `AUDIT_USAGE_SLEEP_SECS` (18000, used when a limit message names no reset time), `AUDIT_MIN_LIMIT_GAP_SECS` (300).
- **Smoke / partial runs:** `--only S0-freeze,S1-measure,D14`.

## Part 1 → owner → Part 2

1. **Part 1** (`run_audit.sh`, stages 0–5) runs unattended, possibly across several nights, then **stops** and prints the path of
   `OWNER_DECISIONS_2026-11.md`. It checkpoints the outputs in one commit.
2. **You** answer that file: `default` accepts the recommended default, free text overrides, a **blank answer means undecided** (no tasks).
3. **Part 2** (`run_audit.sh --stage roadmap`) refuses until stage 5 is complete *and* at least one answer is filled in. It records the answers in
   `DECISIONS.md`, appends decision-free sprints to `ROADMAP.md` (cleanup before strengthening, net-negative LOC), then the **runner** (not the agent)
   runs `make roadmap-verify` and `make check-ledger-ids`; on failure it restores the three ledgers and retries once; on success it commits
   `docs(roadmap): merge audit-2026-11 sprints`. Existing open tasks are only amended/superseded where an answered decision says so.

## Stage map

| Stage | Who | Output |
|---|---|---|
| 0 Freeze | runner | `state/frozen.json` (HEAD sha + branch) |
| 1 Measure | runner, **no LLM** (`measure.py`) | `measurements/*` (each records its command) + `index.json` |
| 2 Inventory | 1 agent | `inventory/MAP.md`, `MAP.json` |
| 3 Dimensions | 29 **blind** agents, D01–D15 (D03/D04 ×8 shards, D07 ×2, D10 ×2) | `findings/<id>.json` + `.md` |
| 4 Challenge | C1 falsifier, C2 reconciler (not blind) | `challenge/C1.*`, `C2.*` |
| 5 Report | 1 agent | `REPORT.md`, `OWNER_DECISIONS_2026-11.md` — **Part 1 ends** |
| 6 Roadmap | 1 agent + runner checks (`--stage roadmap`) | edits to `ROADMAP.md`, `DECISIONS.md`; `roadmap/STAGE6.md` |

Manifest order is run order and is by value: D05 (organisation), D06 (harness weight), D01 (security) first, so a budget that dies early has still
bought the most valuable dimensions. Shards were fixed from Stage-1-style counts (src ≈ 700 files → 4 shards; tests ≈ 630 files → 2 for D07);
a dimension is sharded only where its scope exceeds ~150 non-test files.

## Behaviour worth knowing

- **Agents:** `claude -p --model sonnet --dangerously-skip-permissions` (the same permission args as `scripts/expand_loop.sh`; unattended sessions cannot answer prompts),
  `--output-format stream-json --verbose` so the runner can audit tool calls. Prompt = `prompts/_common.md` + the agent's prompt, rendered to `logs/<id>.prompt.md`.
  Default timeout 60 min (manifest column `timeout_min`), reaped with `taskkill` and verified (vendored in `lib/compat.sh`).
- **Usage limits:** the tail of a failed agent's log is matched with the loop's pattern; the agent is requeued and **not** counted as a failure. If the message names a reset time
  the runner sleeps until it +5 min (capped at 8 h), else `AUDIT_USAGE_SLEEP_SECS`. Guards ported from the loop: max restarts per invocation, max wall clock, max consecutive non-limit
  failures, two hits closer than 5 min, and no finished agent between two hits.
- **Failures:** a timeout, crash or invalid output is retried once; the second marks the agent `FAILED` and the run moves on. A stage whose inputs partly failed still runs when ≥70% of
  them are valid (the agents are told which are missing via `state/_inputs_stageN.json`); below that the runner stops with a clear `STATUS.md`.
- **Parallelism:** batches of `AUDIT_PARALLEL` agents; the fence check runs after **each** agent under a lock, so stray writes are attributed to whichever agent finished
  next (exact at parallel=1, approximate otherwise).
- **Self-validation:** every agent is told to run `validate.py <id>` itself until it prints `VALID`, so schema slips are fixed inside the session, not by a 60-minute retry.
- **Evidence grounding:** `validate.py` resolves every evidence path; more than 25% unresolvable invalidates the output (`findings/<id>.validation.txt` lists them).

## Freeze mode: main tree + guard (not a worktree)

A worktree at the frozen SHA would need its own `.venv` (an editable install imports the *primary* checkout's `src/`), a copied `.env`, a cold-cache `make check`
(~55 min measured by `OVERNIGHT_LOOP.md`), and agent outputs would have to be synced back. The guard is cheaper and keeps everything in one place:

- **Before every batch:** `HEAD` and branch must equal `state/frozen.json`, and `git status` outside `project-harness/audit-2026-11/` must be clean, else the run stops (exit 5).
- **After every agent:** anything changed outside the audit folder is saved to `logs/<id>.fence.diff`, the tree is restored (`reset`, `checkout`, `clean`), and the output is
  marked `fence_violation: true`. Runner files are also restored when committed (`protect_runner`).
- **Consequence:** do not commit, switch branch, or edit files in this checkout while Part 1 runs. Use another worktree for interactive work. The overnight loop must not run
  either (the runner refuses if `project-harness/.loop-state/loop.lock/` exists).
- Part 2 only requires a clean tree (the owner has legitimately moved on by then). Part 1's completion checkpoint commit moves HEAD; re-running Part 1 afterwards just reports "complete".

## Blind audit and its limits

Stages 2–3 may not read the *content* of `DECISIONS.md`, `ISSUES.md`, `ROADMAP.md`, `archive/`, or past reviews. This is enforced by prompt, and **detected** by scanning each agent's tool calls
(`tools.py blind-check`): a hit sets `blind_violation: true` on the output (it does not fail the run). Not enforceable: the always-loaded `CLAUDE.md` and the agent's own auto-memory.
C2 (not blind) tags every finding against the ledgers; a tag never drops a finding.

## Measurements (Stage 1) and what is skipped

`make check` (full), `make help` + real target count (**`make help` does not exist**; CLAUDE.md names it), unit + demo tests with coverage per tree, non-test LOC per tree and folder,
file counts per directory with heaps flagged (≥12 files directly inside a folder), largest files/functions (AST: length, cyclomatic estimate, nesting), ruff statistics, baseline sizes,
git recency (files untouched >60 days), root clutter, a **reference graph** (every tracked file: who references it, via imports, paths and dotted names), declared-vs-imported deps,
pinned versions and licences, vulture.

- **Integration tests** run only when the default Neo4j is up *and* no `npcsystem-eval-*` container is running (a corpus freeze or generation may be in progress). Otherwise they are skipped and
  `measurements/integration.json` says why (they share the live Neo4j and write to whatever `NEO4J_URI` names).
- **Not installed, and no `uvx`/`pipx` on this machine:** pip-audit, deptry, radon, xenon, bandit. Recorded in `measurements/skipped.json`. "Tests that never failed in git history" is not derivable (no CI history in the repo).

## Files

`run_audit.sh` runner · `manifest.tsv` agents (`id, stage, shard, prompt, depends-on, timeout_min`; `stage:N` = all agents of stage N, ≥70% valid) · `measure.py` Stage 1 ·
`validate.py` output validator (stdlib only; `jsonschema` is not installed) · `tools.py` scheduler/status/limit helpers · `finding.schema.json`, `RUBRIC.md` shared format ·
`prompts/` · `lib/compat.sh` Git Bash helpers. Deviations from the brief's layout: added `measure.py`, `tools.py`, `lib/` (a bash-only runner would have been unreadable), a `timeout_min`
manifest column, and `.gitignore` for `logs/ state/ scratch/`.
