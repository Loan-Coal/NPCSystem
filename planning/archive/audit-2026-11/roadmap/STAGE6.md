# S6-roadmap output — audit-2026-11

**Agent:** S6-roadmap · **Date:** 2026-11-17 · **Frozen at:** `8aca2d23`

## Decisions recorded

Each `D-nnn` entry maps to the `DECISIONS.md` entry it produced.

| Owner decision | DEC | Summary |
|---|---|---|
| D-001, D-002 | DEC-329 | 11-folder layout approved; management-docs folder is `planning/`; O10 for rename |
| D-003 | DEC-330 | Admin routes bind to separate internal port (8081) |
| D-004 | DEC-331 | CORS disabled; API is server-to-server only |
| D-005 | DEC-332 | LLM factory + distortion registry use import-time self-registration |
| D-006 | DEC-333 | `EngineRegistry` dataclass collapses `TickScheduler.__init__` |
| D-007 | DEC-334 | Per-engine prompt hashes replace monolithic `npc_engine_hash` |
| D-008 | DEC-335 | 40-line rule counts AST statements; no orchestrator exemption |
| D-009 | DEC-336 | Judged eval layer repaired; ground truth is existing `labels_v1.jsonl`; T17.3 amended |
| D-010 | DEC-337 | `OkEnvelope` enforced universally |
| D-011 | DEC-338 | `contracts/openapi.json` committed; `make generate-openapi`; CI drift check is O12 |
| D-012 | DEC-339 | Scheduler-level `(tick, engine)` dedup; ISSUE-390 logged for partial-write gap |
| D-013 | DEC-340 | Quest slot-fill keeps LLM calls; D11-004 rejected — no task |
| D-014 | DEC-341 | Pure-passthrough `_svc` wrappers deleted; transforming ones kept |
| D-015 | DEC-342 | `NodePayloadValidator` raises `UnknownNodeTypeError` |
| D-016 | DEC-343 | Root `seeds/` merged into `demo_game/seeds/worlds/` |
| D-017 | DEC-344 | `LICENSE` file added — proprietary |
| D-018 | DEC-345 | Adopt `uv`; commit `uv.lock`; CI change is O11 |
| D-019 | DEC-346 | Programme Rules 8 and 9 dropped from CLAUDE.md; Rule 8 → PATTERNS.md heuristic |
| D-020 | DEC-347 | Integration tests use transaction-rollback fixture |
| D-021 | DEC-348 | Unused API routes deleted; dual dialogue transports survive as transport adapters |
| D-022 | DEC-349 | Per-case `judge_prompt` YAML is fixture data; exempt from prompt-placement rule — no task |
| D-023 | DEC-350 | `dependency_singletons.py` dissolved; callers inline `Depends()` |
| D-024 | DEC-351 | Eval report deletion sequence: T22.5 → T22.2 → T30.1 |
| D-025 | DEC-352 | Distortion YAML and quest template paths are `Settings`-driven |
| D-026 | DEC-353 | One README per top-level folder; `check-folder-readmes` gate |

**Total:** 25 DECs recorded (DEC-329 through DEC-353).

## Tasks added

25 new loop tasks across 4 new phases (T30-T33). Existing phases T21-T29 (45 tasks) are untouched
except T17.3 amended per DEC-336 (see below).

| Task | One-line summary | Decision(s) | Finding(s) |
|---|---|---|---|
| T30.1 | Delete committed eval report JSON + `.bak` artefacts | DEC-351 | D08-002 |
| T30.2 | Delete eval calibration import/prelabel/adjudication/stratification machinery | DEC-336 | D08-004 |
| T30.3 | Delete pure-passthrough `_svc` forwarding wrappers | DEC-341 | D04-src-graph-005 |
| T30.4 | Delete unused API routes; update quickstart/e2e | DEC-348 | D09-011 |
| T30.5 | Rename `dashboard/` → `server_ui/`; merge root `seeds/` → `demo_game/seeds/worlds/` | DEC-329, DEC-343 | D05-002, D05-006 |
| T30.6 | Drop CLAUDE.md Rules 8 and 9; add PATTERNS.md heuristic; LOC ratchet [phase last] | DEC-346 | D06-012 |
| T31.1 | LLM factory + distortion registry import-time self-registration | DEC-332 | D02-002, D02-003 |
| T31.2 | `EngineRegistry` dataclass collapses `TickScheduler.__init__` | DEC-333 | D02-001, D02-005, D02-006 |
| T31.3 | Per-engine prompt hashes | DEC-334 | D02-004 |
| T31.4 | Rebuild judged eval ground-truth layer: single file per judge + `make check-judge-agreement` | DEC-336 | D08-004 |
| T31.5 | 40-line gate counts AST statements; `NodePayloadValidator` raises; CLAUDE.md wording | DEC-335, DEC-342 | D03-src-engines-007, D04-src-core-006 |
| T31.6 | Per-folder `README.md` for every top-level folder; `check-folder-readmes` gate | DEC-353 | D-026 |
| T31.7 | LOC ratchet update [phase last] | — | — |
| T32.1 | Bind admin routes to separate internal port | DEC-330 | D01-004 |
| T32.2 | `CORS_ENABLED=false` to Settings; document server-to-server constraint | DEC-331 | D01-006 |
| T32.3 | Enforce `OkEnvelope` on all routes; delete inconsistent response code | DEC-337 | D09-003 |
| T32.4 | Generate and commit `contracts/openapi.json`; `make generate-openapi` | DEC-338 | D09-004 |
| T32.5 | Dissolve `dependency_singletons.py`; inline `FastAPI Depends()` | DEC-350 | D04-src-api-002 |
| T32.6 | Settings-driven paths for distortion YAML + quest template dir | DEC-352 | D11-006, D11-007 |
| T32.7 | LOC ratchet update [phase last] | — | — |
| T33.1 | Scheduler-level `(tick, engine)` dedup via `IdempotencyService`; resolve ISSUE-165 | DEC-339 | D10-tick-002, D10-tick-003 |
| T33.2 | Transaction-rollback fixture for integration test isolation | DEC-347 | D07-b-006 |
| T33.3 | Adopt `uv`; commit `uv.lock`; delete old setup scripts | DEC-345 | D14-002 |
| T33.4 | Add `LICENSE` file; SPDX identifier in `pyproject.toml` | DEC-344 | D14-001 |
| T33.5 | LOC ratchet update [phase last] | — | — |

**Existing tasks amended:**

| Task | Amendment | DEC |
|---|---|---|
| T17.3 | No new labelling batch needed; task becomes phase-last LOC ratchet update only | DEC-336 |
| O6 | Updated to point at `evals/calibration/labels_v1.jsonl` review (DEC-336); no longer expects a T17.3-exported batch | DEC-336 |

**New owner work items added:**

| Item | Summary | DEC |
|---|---|---|
| O10 | Rename `project-harness/` → `planning/` while loop stopped (edits frozen paths) | DEC-329 |
| O11 | CI: `uv sync --frozen` | DEC-345 |
| O12 | CI: `contracts/openapi.json` drift check | DEC-338 |
| O13 | Dashboard route audit after T30.4 | DEC-348 |

**ISSUE-390 logged** in `project-harness/ISSUES.md` (scheduler dedup partial-write gap, per DEC-339).

## Waiting on owner

All 26 D-nnn entries in `OWNER_DECISIONS_2026-11.md` have non-blank answers. No undecided items remain.

Items that produced no loop task (explained here):

| Entry | Why no loop task |
|---|---|
| D-002 (rename project-harness/) | Requires editing frozen-path files (`expand_loop.sh`, `loop.config.sh`) while the loop is stopped. Assigned to O10. |
| D-011 (CI drift check) | CI configuration change. Assigned to O12 (owner work). Loop task T32.4 commits the initial `openapi.json`. |
| D-013 (quest slot-fill LLM) | Owner explicitly rejected D11-004. No task. See DEC-340. |
| D-018 (uv CI) | CI configuration change. Assigned to O11 (owner work). Loop task T33.3 commits `uv.lock`. |
| D-022 (judge_prompt exemption) | Documentation only. DEC-349 is the authoritative exemption. No code change required. |

No refuted findings require a second look (C1 confirmed all findings used for tasks above).
