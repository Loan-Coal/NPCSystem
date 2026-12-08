# S6b-backlog output — audit-2026-11

**Agent:** S6b-backlog · **Date:** 2026-11-17 · **Base:** `8b0ae565` · **Input:** `backlog_input.json`
(147 task candidates + 17 undecided rule challenges = 164 ids).

Seven new phases, T34-T40 (Sprints 25-31), sit inside the `LOOP:QUEUE` fence after T33. Each ends with its
LOC-ratchet task and is net-negative by estimate. No existing task, gate, Done-when or RED anchor was edited.
One problem was logged and not tasked: ISSUE-391 (four S6 tasks name files that do not exist).

## Tasks added

- **T34.1** → D06-006, D06-010: delete `planning/archive/old-stuff/`
- **T34.2** → D04-src-core-001, D04-src-core-002, D04-src-core-003, D04-src-core-004: delete six dead `schema/` modules (filed as rule challenges, but they enforce rule 3 rather than change it; dead-surface deletion is pre-approved by DEC-311)
- **T34.3** → D03-src-api-001, D04-src-api-001, D15-007, D03-src-api-005: dead retrieval surface
- **T34.4** → D04-tests-001, D04-tests-002, D07-a-002, D07-a-004, D07-a-005: vacuous or gate-duplicating tests
- **T34.5** → D04-src-api-003, D13-002, D13-003, D01-008, D13-007: one honest `.env.example`, Qdrant arm, ISSUE-297
- **T34.6** → —: LOC ratchet
- **T35.1** → D02-007: engine census scans directories
- **T35.2** → D05-008, D03-scripts-packaging-root-007: `packaging/` → `scripts/` (DEC-329)
- **T35.3** → D11-011: `prompts/canned/` → `demo_game/fixtures/canned/` (DEC-329 supersedes the proposed rename)
- **T35.4** → D04-tests-005: loose evals tests → `tests/unit/evals/`
- **T35.5** → D03-demo-dashboard-e2e-010: `demo_game/` root → `state/`, `net/`
- **T35.6** → D03-scripts-packaging-root-001, D05-005: `scripts/probes/`
- **T35.7** → (continues T35.6): `scripts/gates/`
- **T35.8** → —: LOC ratchet
- **T36.1** → D03-evals-009: one engine-client helper
- **T36.2** → D03-evals-002, D03-evals-003, D04-evals-003, D03-evals-004: runner and anti-hallucination splits (DEC-335)
- **T36.3** → D05-004, D08-003: `evals/stats/`
- **T36.4** → (continues T36.3): `evals/sequences/`, `evals/retrieval_eval/`
- **T36.5** → (continues T36.3): `evals/judging/`
- **T36.6** → (continues T36.3): `evals/labelling/`, `evals/arms/`
- **T36.7** → —: LOC ratchet
- **T37.1** → D03-src-core-001, D04-src-core-007, D03-src-core-003, D03-src-core-006: `type_registry/` dedup
- **T37.2** → D03-src-core-002, D03-src-core-005: one config-path resolver; contracts loaded once
- **T37.3** → D01-001, D01-003, D01-007: body-size cap, list and fact caps
- **T37.4** → D01-002: rate-limit production guard
- **T37.5** → D10-graph-001: atomic `write_session_turns`
- **T37.6** → D15-005: bounded context caches
- **T37.7** → D15-002, D03-src-engines-002: bounded concurrent goal fetch, depth 3
- **T37.8** → D10-tick-006, D10-tick-007, D10-tick-008: tick-lease and tick-loop fixes
- **T37.9** → —: LOC ratchet
- **T38.1** → D03-src-engines-010, D02-008: LLM adapter HTTP-error helper; factory credentials note
- **T38.2** → D03-src-graph-004, D03-src-graph-005: `NoReturn`; treaty check depth
- **T38.3** → D04-src-api-004, D03-src-api-003: split `lifespan` (rule challenge decided by DEC-335)
- **T38.4** → D03-src-api-002, D04-src-api-005: flatten `post_interaction`
- **T38.5** → D03-demo-dashboard-e2e-004, D03-scripts-packaging-root-006: split the seeders' `seed_all`
- **T38.6** → D03-scripts-packaging-root-004, D03-scripts-packaging-root-008: gate scripts at depth 3
- **T38.7** → D03-demo-dashboard-e2e-006: split the e2e story scenarios (rule challenge decided by DEC-335)
- **T38.8** → —: LOC ratchet
- **T39.1** → D03-src-graph-001: repository session base class
- **T39.2** → D07-a-001, D04-tests-004: test-quality gate detectors
- **T39.3** → D04-demo-dashboard-e2e-001, D03-demo-dashboard-e2e-005, D07-b-003: demo test-quality baseline to 0
- **T39.4** → D03-demo-dashboard-e2e-003: lower the demo mypy baseline
- **T39.5** → D03-tests-001, D03-tests-007, D03-tests-005, D03-tests-006: unit-test helpers (D03-tests-007's rule challenge decided by DEC-335)
- **T39.6** → D03-tests-004, D03-tests-003: integration-test helpers, registered mark
- **T39.7** → D03-tests-002, D04-tests-003, D07-b-005: singleton cleanup by discovery
- **T39.8** → D07-a-007, D07-a-003: auth rejection and `graph_reader` tests
- **T39.9** → D10-graph-005, D03-src-graph-002: quest repository coverage
- **T39.10** → —: LOC ratchet
- **T40.1** → D03-evals-008: delete the runner re-export aliases
- **T40.2** → D12-001, D13-001, D06-014, D13-004: `make help`; Compose v2
- **T40.3** → D09-001, D09-009, D09-008, D09-013: integration doc fixes
- **T40.4** → D12-002, D12-006, D02-009, D12-003, D05-012, D08-008: overview, skill layer list, compose headers, eval quickstart
- **T40.5** → D04-scripts-packaging-root-003, D13-010, D14-003, D14-005, D14-007: dependency manifest and models
- **T40.6** → —: LOC ratchet

## Dropped

- **D01-005** → T29.1 deletes the Redis service (`docker-compose.yml:59-68`), port stanza included.
- **D03-demo-dashboard-e2e-002** → T23.1 deletes `demo_game/ui/` (DEC-297).
- **D03-demo-dashboard-e2e-007** → T23.1 deletes `demo_game/ui/` (DEC-297).
- **D03-demo-dashboard-e2e-011** → T23.1 deletes `demo_game/ui/` (DEC-297).
- **D04-demo-dashboard-e2e-003** → T23.1 deletes `demo_game/ui/layout/game_window.py` (DEC-297).
- **D07-b-002** → T23.1 deletes `demo_game/tests/ui/`, which holds the 32 draw tests.
- **D04-demo-dashboard-e2e-004** → Rule challenge made moot: T23.1 deletes `demo_game/pollers/`.
- **D03-demo-dashboard-e2e-012** → T31.6 (DEC-353) gives `server_ui/` a README with purpose and entry points; T30.5 renames it.
- **D05-010** → Done by T30.5 (DEC-329): `dashboard/` → `server_ui/`.
- **D03-evals-007** → T30.2 (DEC-336) deletes the `label_order*`, `raw_labels*`, `coverage_gaps` and stratification artefacts.
- **D04-evals-006** → Same artefacts as D03-evals-007; T30.2 deletes them.
- **D04-evals-008** → Stale: `check-evals-rules` already fails on any violation missing from `evals_baseline.txt` (`Makefile:221-224`).
- **D03-evals-005** → `summarize` is 25 AST statements at depth 3: no violation under DEC-335 once T31.5 lands; complexity alone breaks no rule.
- **D04-evals-004** → Same function as D03-evals-005; no violation under DEC-335.
- **D03-src-engines-004** → `consolidate` is 27 AST statements at depth 3: no violation under DEC-335 (T31.5).
- **D03-src-engines-006** → The two quest handlers are 29 and 25 AST statements at depth 3: no violation under DEC-335 (T31.5).
- **D03-src-engines-008** → Both gossip methods are 24-25 AST statements at depth 2-3: no violation under DEC-335 (T31.5).
- **D03-scripts-packaging-root-002** → `_scan_fn` is 32 AST statements at depth 3: no violation under DEC-335 (T31.5).
- **D03-src-engines-005** → T26.1 deletes the adapters' `stream` methods.
- **D03-src-engines-009** → T31.2 (DEC-333) removes the per-engine `None` guards with `EngineRegistry`.
- **D04-src-engines-007** → Rule challenge already decided and tasked: T31.2 (DEC-333) brings `TickScheduler.__init__` under 40 statements.
- **D03-src-engines-003** → T29.1 deletes `cache/redis_runtime.py`.
- **D07-a-008** → T29.1 deletes `cache/redis_runtime.py`.
- **D10-tick-005** → T29.1 deletes `cache/redis_runtime.py` and its lifespan calls.
- **D04-src-engines-001** → T19.2's dead-public-symbol census covers `services/` and `api/`; `get_content_rating_resolver` has no caller.
- **D04-src-graph-004** → Rule challenge already decided and tasked: T30.3 (DEC-341) deletes the passthrough `_svc` wrappers.
- **D06-001** → T22.5 archives `CODEBASE_REVIEW.md` (DEC-310 C4 chose archiving over deletion).
- **D06-002** → T22.5 archives `review-fixes/` and `REVIEW_FINDINGS.md` (DEC-310 C4).
- **D06-004** → Stale: `REVIEW_2026-10-21.md` and `OWNER_DECISIONS_2026-10-21.md` are cited by ROADMAP.md (header, History) and T22.4.
- **D09-002** → T32.3 (DEC-337) replaces the response shape and writes the canonical shape into `docs/API.md`.
- **D09-005** → T32.3 (DEC-337) puts every response, the 429 included, through one envelope.
- **D09-007** → T26.3 (DEC-325) types the WS frames, `ErrorFrame` included.
- **D11-012** → T29.2 makes the quest cap a hard per-call ceiling, so the docstring's premise changes; D11-004 is rejected (DEC-340).
- **D12-005** → Stale: `CHANGELOG.md:11` already says the pre-2026-06 entries name the renamed `project/` directory.
- **D03-tests-008** → T22.1 deletes `test_real_roadmap_fence_state_tripwire` and its history docstring.

## Waiting on owner

- **D03-evals-001** → Weakens T17.1 (splits `calibration.py` while T17.1 edits it).
- **D04-evals-002** → Weakens T17.1 (the same `calibration.py` split).
- **D03-src-graph-003** → Splitting `quest_generation_repository.py` moves public classes, changing import paths for callers outside the module; no DEC approves it.
- **D04-src-engines-004** → Splitting `trade_handler_sync.py` moves public classes between modules; no DEC approves the interface change.
- **D03-src-graph-009** → Dispersing `graph_reader.py` changes the import path of public readers used outside `graph/`; no DEC.
- **D04-src-engines-010** → Merging the two moderation modules changes the import paths of public services; no DEC.
- **D04-src-engines-003** → Replacing `set_trade_handler` with a `DispatchService` changes a public interface called from `main.py` and `api/dependencies.py`; it also interacts with T32.5.
- **D10-graph-004** → `:TickLease` retention is ISSUE-335, parked until the owner picks one retention policy.
- **D15-001** → Batching nine cold-path readers into one Cypher query on a single session duplicates shared readers (rule 7); needs a design decision.
- **D15-009** → The same design question as D15-001, for the three base reads.
- **D15-006** → Pushing the need filter into Cypher changes the shared `get_needs_for_character` or adds a second reader (rule 7); part of the D15-001 design.
- **D08-007** → Merging `SCORER_TRUST_POLICY.md` breaks O7's citation of its `:22-24`; deleting `EVAL_NEXT_GENERATION_CASE_SET.md` is an eval-programme call.
- **D06-013** → Edits `.github/workflows/ci.yml`; CI changes are owner work.
- **D13-006** → Adds pip caching to the CI jobs; CI changes are owner work, and O11 moves CI to `uv`.
- **D13-009** → The Dockerfile `HEALTHCHECK` is pinned by `test_container_hardening.py:53` as a deliberate hardening; removing it is an owner call.
- **D14-004** → Which image versions to pin is a choice; the proposed `neo4j:5.28.2` is the Python driver's version, not a server tag.
- **D05-011** → Splitting `evals/cases/` is not among DEC-329's moves, and case paths feed the loader and content hashes.
- **D03-src-api-007** → Rule challenge (npc-documentation): exempt one-line delegating validators from docstrings. No DEC decides it.
- **D03-src-core-007** → Rule challenge (npc-documentation): shrink the six-field module docstring. No DEC decides it.
- **D03-src-core-008** → Rule challenge (npc-documentation): one-line docstrings for ≤5-line `check_`/`validate_` functions. No DEC decides it.
- **D04-src-graph-001** → Rule challenge (rule 4): fold `mutation/` into its one caller, which also changes CLAUDE.md's layer list. No DEC decides it.
- **D04-src-engines-006** → Rule challenge (rule 4): `TickLeaseRepositoryProtocol` has 1 implementor and 1 caller; deleting it changes a public interface in the file T31.2 rewrites. No DEC.
- **D07-b-001** → Rule challenge (rule 5): the demo test-quality baseline. T39.3 drives it to 0; whether the demo tree's gate or CLAUDE.md's rule-5 wording changes is the owner's call.
- **D11-003** → Rule challenge (rule 8): delete the chapter LLM call in favour of the rule-based labeler. DEC-346 demotes rule 8 to a heuristic and DEC-340 kept a comparable LLM call: a product call.

**Counts:** 54 tasks added (7 of them phase-last LOC-ratchet tasks); 105 findings covered, 35 dropped, 24 waiting on owner (164 of 164).
