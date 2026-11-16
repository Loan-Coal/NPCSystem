# Audit 2026-11 — build-and-launch prompt

Paste everything below the line into a fresh Claude Code session at the repo root.

---

You are setting up and launching a **full, unattended, multi-night audit** of this
repository (the NPC Engine: `src/`, `tests/`, `evals/`, `demo_game/`, `e2e/`, `dashboard/`,
`scripts/`, `docs/`, `prompts/`, `seeds/`, `packaging/`, `project-harness/`, `.claude/`,
root files — **every tree is in scope**). You build the runner, smoke-test it, and launch it
in the background. You do **not** perform the audit yourself, and you do **not** fix
anything the audit will find.

## Why this audit exists

The owner is about to make a large push into new features and a demo game. Before that,
they want the repo **cleaned up and strengthened**: simpler code, and a repo whose
*organisation* is legible. The legibility bar: **a new engineer can say what every
top-level folder is for in 5 minutes, and no folder is a heap of loose files.** Cleanup is
a first-class output, not a side note. **Git history is the archive**: the audit proposes
deletion, never `archive/` folders. Existing `archive/` folders are themselves candidates.

The audit **may challenge the project's own rules** (CLAUDE.md, the nine programme rules,
the layer model, file/function limits, the ledger system, the harness), not just
violations of them.

## Owner decisions already taken (do not reopen)

1. This process **replaces** `/full-review`, `/fix-next` and `/fix-parallel`; retire them (Step B).
2. Every `claude -p` agent the runner launches uses **`--model sonnet`**.
3. Agents may run tools, including the test suite and integration tests.
4. **Two-part run.** Part 1 (unattended, may span several nights) runs from freeze through
   the report and an owner-decisions file, then **stops**. The owner answers. Part 2
   (`--stage roadmap`) turns the answered decisions into roadmap tasks.
5. Roadmap tasks contain **no decisions**: every choice is made in the decisions file
   before any task is written. Tasks must be consumable by `scripts/expand_loop.sh` /
   `/expand-linear-next` as-is (`make roadmap-verify` green).
6. **Merge rule.** Audit tasks merge into the open `ROADMAP.md` without endangering or
   weakening it. An existing open task may be amended or superseded **only** through an
   owner-answered decision that is recorded in `DECISIONS.md`. Otherwise existing tasks are
   untouched.
7. **Anchoring.** Dimension agents audit **blind**: they may not read `DECISIONS.md`,
   `ISSUES.md`, `ROADMAP.md`, past reviews or `project-harness/archive/`. A later challenge
   stage reconciles their findings against those files and **tags** conflicts
   ("challenges DEC-xxx", "duplicates ISSUE-nnn", "conflicts with T23.4",
   "already covered by T25.2"). A tag never drops a finding.
8. The runner lives in `project-harness/audit-2026-11/`, **outside** the Rule 1 LOC ratchet.
   Do not put it in `scripts/`.
9. One shared findings format and rubric for every agent (defined in Step C).

## Hard constraints

- Read `CLAUDE.md` (auto-loaded) and obey it, except where a decision above overrides it.
- **Shell:** repo shell scripts need **Git Bash by full path** (`C:\Program Files\Git\bin\bash.exe`).
  From PowerShell, bare `bash` is the WSL shim and fails late and confusingly.
- **Live state:** the Docker app image is **not bind-mounted**, so rebuild it before any live
  measurement. Integration tests share the **live Neo4j**: before running them, confirm no
  corpus freeze or generation is in progress (see `project-harness/OVERNIGHT_LOOP.md` and
  the eval docs). If you cannot confirm that, have the runner skip integration tests and
  record why.
- **The overnight loop must not run** during the audit. Check for the lock at
  `project-harness/.loop-state/loop.lock/`. If a run is live, stop and tell the owner.
- No new entries in `pyproject.toml`. Use an analysis tool that isn't installed (radon,
  vulture, pip-audit, deptry, …) only through an ephemeral runner (`uvx`/`pipx run`) if one
  is available. Otherwise skip it and record the skip in the measurements.
- Agents write **only** inside `project-harness/audit-2026-11/`. The runner enforces this
  (Step C).
- Work on a new branch `audit-2026-11` cut from the current HEAD.

## Step A — Read before building

Read these. Don't summarise them back to the owner.
- `scripts/expand_loop.sh` and `scripts/loop.config.sh`, especially `looks_like_usage_limit`,
  `restart_after_usage_reset`, the four runaway guards, the per-session timeout, how `claude -p`
  is invoked, and the permission args. **Port these patterns; don't reinvent them.**
- `project-harness/OVERNIGHT_LOOP.md` (launch and recovery), plus the Makefile targets
  `roadmap-verify`, `check-ledger-ids`, `check-loc-ratchet` and `check`.
- `.claude/commands/full-review.md`: harvest what's still good before you delete it. That
  means "measured over asserted", "never quote a judged eval number as quality" (and why),
  and its reviewer prompt discipline.
- The **grammar** of `ROADMAP.md` (a task block from Sprint 11 or later, and the fence the
  loop reads) and the **format** of `OWNER_DECISIONS_2026-10-21.md`. Part 2's outputs must
  match both.

## Step B — Retire `/full-review`, `/fix-next`, `/fix-parallel`

1. Delete `.claude/commands/full-review.md`, `fix-next.md` and `fix-parallel.md`.
2. Grep for every **live** reference: `CLAUDE.md`, `project-harness/README.md`,
   `OVERNIGHT_LOOP.md`, `ROADMAP.md` (carry-forward/deferred notes only; never edit an
   open task), `.claude/`, `Makefile`, `scripts/`, `docs/`. Fix or remove each one.
   Leave `archive/`, `ISSUES_RESOLVED.md` and dated historical review files alone. They're
   history, and the audit will judge them.
3. Leave the artefacts those commands consumed (`review-fixes/`, `REVIEW_FINDINGS.md`,
   `review-2026-08/`, `roadmap-review/`). They're **audit findings**, not part of this step.
4. Add a `DECISIONS.md` entry for the retirement (next free id, checked against
   `make check-ledger-ids`). Run `make check` and commit (`chore: retire full-review,
   fix-next, fix-parallel in favour of audit-2026-11`).
5. Update the auto-memory file `project_full_review_command.md` (and its `MEMORY.md` line)
   to say the command is retired and point at this audit.

## Step C — Build the runner in `project-harness/audit-2026-11/`

Layout (adjust names only if you have a concrete reason, and note it in `README.md`):

```
audit-2026-11/
  README.md            what this is, how to launch / resume / run part 2, stage map
  PROMPT.md            this file
  run_audit.sh         the runner (Git Bash)
  manifest.tsv         one row per agent: id, stage, shard scope, prompt file, depends-on
  RUBRIC.md            severity / effort / confidence definitions + finding schema prose
  finding.schema.json  JSON Schema for one finding
  validate.py          validates an agent's output against the schema (stdlib + jsonschema
                       only if already installed in .venv; else hand-rolled checks)
  prompts/             one prompt file per agent, plus _common.md, which every prompt includes
  measurements/        Stage 1 output (written by the runner, no LLM)
  inventory/           Stage 2 output
  findings/            Stage 3 output: <id>.json + <id>.md
  challenge/           Stage 4 output
  REPORT.md            Stage 5
  OWNER_DECISIONS_2026-11.md   Stage 5
  STATUS.md            live progress, rewritten by the runner after every agent
  logs/                one log per agent attempt, plus runner.log
```

### Runner behaviour

- **Idempotent resume.** An agent is *done* when its outputs exist **and** pass `validate.py`.
  Each invocation skips finished agents and runs the rest in manifest order, respecting
  `depends-on`. Re-running after any crash, limit or reboot must be safe.
- **Batches.** At most `AUDIT_PARALLEL` concurrent `claude -p` sessions (default **2**,
  configurable). Each one: `--model sonnet`, the same permission args as `expand_loop.sh`,
  a per-session timeout (default 60 min), and cwd = the frozen tree.
- **Usage limits.** Detect them with the same pattern `expand_loop.sh` uses. On a hit: requeue
  the agent and don't count the attempt as a failure. If the message gives a reset time,
  sleep until that time plus 5 min; otherwise use a fixed sleep (configurable). Port the
  runaway guards: max limit-restarts per night, max total wall-clock, max consecutive
  non-limit failures.
- **Failures.** A non-limit failure (timeout, crash, invalid output) is retried **once**.
  A second failure marks the agent `FAILED` in `STATUS.md` and the run moves on. A stage
  whose required inputs failed still runs if at least 70% of its inputs are valid, and its
  outputs list what was missing. Below that threshold the runner stops with a clear STATUS.
- **Freeze (Stage 0).** Record the HEAD SHA in `STATUS.md`. Prefer a git worktree at that
  SHA as every agent's cwd. If the toolchain doesn't work from a worktree (`.venv`, docker
  compose project names, Neo4j ports), fall back to running in the main tree with a guard:
  before each agent, HEAD must equal the frozen SHA and the tree outside `audit-2026-11/`
  must be clean, otherwise abort. Document which mode you chose and why in `README.md`.
- **Write fence.** After every agent, check `git status --porcelain` for anything outside
  `project-harness/audit-2026-11/` (and gitignored caches). If the agent wrote outside its
  fence, save the stray diff to its log, restore the tree, and mark the output with
  `fence_violation: true`.
- **Part 1 / Part 2.** By default the runner executes Stages 0–5 and stops, printing the
  path to `OWNER_DECISIONS_2026-11.md`. `run_audit.sh --stage roadmap` runs Stage 6 only,
  and refuses to start unless Stage 5 is complete.
- **Observability.** `STATUS.md` shows per-agent state, attempt counts, the last limit hit
  and the next wake-up time, and states plainly whether Part 1 is complete.

### Shared finding format (`finding.schema.json`)

Each finding:
`id` (`<agent-id>-NNN`), `dimension`, `title`, `severity` (P0 broken/unsafe … P3 polish),
`effort` (S <1h, M <1 day, L >1 day), `confidence` (high/medium/low),
`evidence` (a list of `file:line` or `measurements/<file>#<key>` items; at least one, and
measured beats asserted), `action` (`delete | merge | move | rename | rewrite | split |
simplify | add-gate | add-test | document | decide`), `proposal` (concrete, imperative),
`loc_delta_estimate` (signed integer, non-test LOC), `challenges_rule` (null, or the rule
or DEC it argues against, with why), and `needs_decision` (null, or the question the owner
must answer before this can become a task).

Each agent also writes `<id>.md`: at most 600 words covering its top findings, what it
could not check, and why.

### Stages and agents (`manifest.tsv` + `prompts/`)

`_common.md` (included by every Stage 2–6 prompt) holds the legibility bar, the
"challenge the rules" licence, the finding format, the write fence, the blind-audit
read-ban (Stages 2–3), "measured over asserted", and "never quote a judged eval number as
quality". Each agent should **read `measurements/` and `inventory/` first** instead of
re-scanning the repo.

**Stage 1 — Measure (the runner, no LLM).** Write one file per measurement into
`measurements/`, each with the command that produced it:
- `make check` (full output) and `make help` (with a target count).
- Unit tests and integration tests (subject to the Neo4j constraint) with coverage per tree,
  plus a list of tests that never failed in git history if that's cheaply derivable.
- Non-test LOC per tree and per top-level folder, and file counts per directory with loose
  files flagged (files directly in a folder rather than in subfolders).
- The largest files and functions, ruff statistics, and mypy baseline sizes.
- Last git commit date per file, files untouched for more than 60 days, and untracked or
  ignored clutter at the root.
- A reference graph: for every tracked file, whether anything else references it (imports,
  Makefile, compose, Dockerfile, CI, `.claude/`, docs links, string paths).
- The dependency list with pinned versions, plus pip-audit, deptry and licences if the
  tools are available. Dead-code and complexity runs if available.

**Stage 2 — Inventory (1 agent).** Write `inventory/MAP.md`: every top-level folder and
root file, plus every loose-file cluster. For each, give its apparent purpose (one line),
who reads it, the last-touched date, and whether a newcomer could guess the purpose from
the name. Also a JSON twin for downstream agents.

**Stage 3 — Dimensions (blind; shard where noted by tree:
`src` | `evals` | `demo_game+dashboard+e2e` | `scripts+packaging+root` | `tests`).**

| id | dimension | focus |
|---|---|---|
| D01 | Security | auth on every route, input caps, secrets in tree/history, prompt injection via player text, Cypher injection, docker/compose exposure |
| D02 | Extensibility / ease of change | trace "add an engine / a backend / a node type / a prompt": files touched, friction |
| D03 | Maintainability *(sharded)* | complexity, duplication, error handling, typing, coupling |
| D04 | Code simplicity *(sharded)* | one-implementor abstractions, indirection, dead surface, Rule 7 (two paths, one concept) |
| D05 | Repo organisation & legibility | the 5-minute bar, loose-file heaps, root clutter, naming, what to delete/merge/move; proposes the target top-level layout |
| D06 | Harness & process weight | `.claude/`, `project-harness/` ledgers and review folders, make gates, loop machinery, skills: proportionate to the product? |
| D07 | Test suite quality | tests that can't fail (Rule 5), redundancy, flakiness, live-Neo4j coupling, what the test volume buys |
| D08 | Eval system soundness | is `evals/` proportionate; does it measure remember/feel/gossip; how much is scaffolding |
| D09 | Product contract / API surface | HTTP/WS schemas, versioning, error envelopes, docs vs code: what a studio integrates against |
| D10 | Correctness & resilience | async/concurrency (tick vs player turns), Neo4j/Ollama down, graph data integrity |
| D11 | LLM dependence & prompt hygiene | model-call budget, deterministic alternatives (Rule 8), prompt sprawl, `prompts/` vs `src/.../prompts/` |
| D12 | Docs truthfulness | README, `docs/`, CLAUDE.md, skills vs reality; stale or duplicated facts |
| D13 | Ops & dev experience | clone-to-demo time, 4 compose files, Dockerfile, config/env sprawl, Makefile size |
| D14 | Dependencies & licensing | pinning, unused deps, vulnerable versions, licence compatibility for a licensed product |
| D15 | Performance & cost | per-turn latency, Neo4j query shape, token budgets |

Shard D03 and D04 by tree. Shard any other dimension only if Stage 1 shows its scope
exceeds roughly 150 non-test files, and record the shard ids in the manifest.

**Stage 4 — Challenge (2 agents, *not* blind).**
- **C1 Falsifier.** For every `delete | merge | move | rename` finding, look for live
  readers: dynamic imports, string paths, Makefile, CI, compose, Dockerfile, `.claude/`,
  docs, the Unreal contract. Verdict per finding: `confirmed | refuted | needs-care`, with
  evidence.
- **C2 Reconciler.** Check every finding against `DECISIONS.md`, `ISSUES.md`,
  `archive/ISSUES_RESOLVED.md`, past reviews and open `ROADMAP.md` tasks, and attach the tags
  from decision 7. Also flag findings that would weaken an open task.

**Stage 5 — Report (1 agent).** Write `REPORT.md`: an executive summary, then findings
deduplicated across dimensions and shards, ranked by severity, then by leverage, then by
LOC removed. Include the proposed target repo layout from D05 + D06, the challenged rules,
and what could not be checked. Then write **`OWNER_DECISIONS_2026-11.md`** in the format of
`OWNER_DECISIONS_2026-10-21.md`. One entry per `needs_decision`, per rule challenge, per
`needs-care` deletion, and per conflict with an open task (the amend/supersede question
from decision 6). Each entry gives context, options, a **recommended default** and what it
unblocks, plus an `**Answer:**` line. The answer convention: `default` accepts the
recommendation, free text overrides it, and a **blank answer means undecided**. Undecided
items produce no tasks.

**— Part 1 ends. The runner stops. —**

**Stage 6 — Roadmap (`--stage roadmap`, 1 agent).** Inputs: `REPORT.md`, the answered
decisions file, `ROADMAP.md` and `DECISIONS.md`.
- Record every answered decision in `DECISIONS.md` (next free ids, checked with
  `make check-ledger-ids`).
- Append new sprints to `ROADMAP.md` in its exact grammar. Order them so cleanup and
  deletion come before strengthening. Tasks must be **decision-free**: every choice is
  already resolved and cited by DEC id. Each task must be small enough for one loop
  session, carry the TDD and gate expectations the loop requires, and respect Rules 1 and 9
  (net-negative). Include tasks for deferred-backlog / owner-work items where an answered
  decision makes them loop-doable.
- Amend or supersede an existing open task **only** where an answered decision says so,
  and cite the DEC.
- List undecided items in a "Waiting on owner" note, not as tasks.
- `make roadmap-verify` and `make check-ledger-ids` must pass. Commit
  (`docs(roadmap): merge audit-2026-11 sprints`).

## Step D — Smoke test, then launch

1. Run `run_audit.sh --dry-run`. It should print the manifest, the dependency order and the
   resolved commands, and touch nothing.
2. Run a real smoke test of Stage 0 + Stage 1 + **one** small Stage 3 agent (D14 is
   cheapest) against the frozen tree. Validate its output, prove the write fence (deliberately
   let a dummy agent write outside the fence and confirm the restore), and prove resume (kill
   the run mid-agent and re-run). Then delete the smoke outputs, or keep them only if they
   are valid real outputs.
3. Run `make check`. Commit the runner (`chore(audit): add audit-2026-11 runner`).
4. Launch Part 1 **detached** so it survives this session ending: from PowerShell, use
   `Start-Process` with Git Bash by full path, logging to `logs/runner.log`. Confirm it's
   alive and that `STATUS.md` updates.
5. Tell the owner, in a few lines: that it's running, how to watch it (`STATUS.md`), how to
   resume after a reboot (re-run the same command), and what to do when Part 1 finishes
   (answer `OWNER_DECISIONS_2026-11.md`, then run `run_audit.sh --stage roadmap`).

Finish with the CLAUDE.md pre-merge checklist applied to what *you* changed (Steps B–D).
