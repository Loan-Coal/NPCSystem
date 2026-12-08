# D04-tests: Test Simplicity Audit

**Agent:** D04-tests | **Dimension:** D04 | **Shard:** tests  
**Commit:** 8aca2d23 | **Findings:** 7 | **P2:** 4 | **P3:** 3

---

## High Signal (P2)

### D04-tests-001 — Delete permanently-green tripwire test files (Rule 5) `delete · S · high`

`test_ports_collapse_t9b.py` and `test_ports_collapse_t9c.py` each guard that 8 T9 port files are absent. Those 16 files were deleted in T9; the tests pass unconditionally and cannot fail. pytest confirmed both pass with 0 effort. These files should be deleted. The deletion is recorded in git history; there is no value in a test that can never redden.

### D04-tests-002 — Three more permanently-green absence assertions (Rule 5) `simplify · S · high`

Three test functions across two other files are in the same state: `test_quest_generation_god_port_removed()` in `test_ports_t9_2.py:29` asserts `QuestGenerationGraphPort` is absent; two tests in `test_sev04_events_faction_quest_graph_queries.py:57,64` assert `awareness_seeder.py` and `location_scoper.py` are absent. All three guarded files are gone. The surrounding tests in those files are live and must stay; only these three functions are permanently green.

### D04-tests-003 — conftest._clear_all() is missing 7 lru_cached singletons `simplify · S · high`

The root conftest clears 22 singletons explicitly. At least 7 lru_cached singletons added since the split of `dependency_singletons.py` into sub-modules are not cleared:

- `get_knowledge_extraction_engine`, `get_engine_status_store` (dependencies_stores)
- `get_agenda_engine` (politics), `get_chapter_engine`, `get_investigation_engine` (progression)
- `get_need_decay_engine`, `get_negotiation_store` (social)

`test_investigations_route.py` overrides `get_investigation_engine` via `app.dependency_overrides`; that override does not clear the lru_cache, so a test that calls the function directly after could get a stale singleton. Add all 7 to the import list and to `_clear_all()`.

### D04-tests-004 — Gate gap: check_test_quality.py misses file-absence permanence `add-gate · S · high`

`check_test_quality.py` detects `hasattr()` and `iscoroutinefunction()` existence checks but not `Path.exists()`-as-absence patterns on committed source paths. All 5 findings above (D04-tests-001, -002) slipped through the gate. Add a `DEAD_ABSENCE_GUARD` violation type that flags `assert not <src_path>.exists()` patterns in test files. This extends the gate rather than creating a new one; estimated +30 LOC to `scripts/check_test_quality.py` (non-test).

---

## Low Signal (P3)

### D04-tests-005 — Six evals test files loose at tests/unit/ root `move · S · high`

`tests/unit/` has 6 evals-related files (`test_eval_records.py`, `test_generate_runner.py`, `test_judge_runner.py`, `test_preconditions.py`, `test_runner_player_node.py`, `test_verdicts.py`) that test the `evals/` subsystem. `tests/unit/evals/` already has 115 files for the same subsystem. No import changes needed; move all 6.

### D04-tests-006 — test_no_wildcard_imports() duplicates ruff F403 `simplify · S · medium`

`test_architecture_conformance.py:44-51` does regex scanning for `from X import *` on `src/npc_engine/**/*.py`. Ruff's default F-category rules enforce F403 on `src/` as part of `make check`, which runs before the test suite. Verify F403 is not suppressed in `pyproject.toml` before deleting; if active, the test is redundant.

### D04-tests-007 — Two conformance tests pin implementation text rather than behaviour `simplify · S · high`

`test_architecture_conformance.py:96-104` asserts the string literal `emotion_state={"current_mood": current_emotion.label}` appears in `dialogue_handler.py` source. `test_architecture_conformance.py:106-123` asserts function-name strings `invalidate_embedding_safely` / `refresh_embedding_safely` appear in source files. Both tests are fragile to refactoring. The dialogue test should be replaced with a behavioural call-args assertion; the helper-name test may be acceptable if import-based verification requires complex fixtures (decide before changing).

---

## Could Not Check

- Integration tests: `measurements/integration.json` reports `integration_allowed=false` (eval containers running); integration test behaviour against live Neo4j not verified.
- `dependencies_engines/` lru_cache completeness: spot-checked stores and advanced; engine singletons (`get_event_quest_trigger`, `get_interaction_graph_repo`, `get_memory_engine`, `get_need_quest_trigger`, `get_tick_budget_guard`) not fully verified.
