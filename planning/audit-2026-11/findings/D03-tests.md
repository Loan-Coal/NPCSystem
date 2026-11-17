# D03-tests — Maintainability audit: `tests/` and `conftest.py`

**Scope:** `tests/` (627 files, 71 463 test LOC) · `conftest.py` (3 files).
**What's healthy:** `make check-test-quality` reports 0 issues for `tests/`; overall coverage 87.45%; all 4 676 unit tests pass. The `tests/unit/conftest.py` socket-block fixture is well-designed. No swallowed exceptions found in test helpers.

---

## Top findings

### P1 — `_patch_graph_calls` duplicated 6 times (D03-tests-001)

Six test modules each define a near-identical ~110-line helper that monkeypatches every `context_graph_readers` function with async fakes. Files: `test_context_builder.py`, `test_player_relation_context.py`, and four others in `tests/unit/retrieval/`. When a new graph reader is added, all six copies need updating; miss one and the test diverges silently. Fix: one fixture in `tests/unit/retrieval/conftest.py`, five deletions.

### P1 — `conftest._clear_all()` manually enumerates 23 singletons (D03-tests-002)

`tests/conftest.py:64-88` lists every `lru_cache` singleton by name. No gate checks that this list stays in sync with `npc_engine.api.dependency_singletons`. A new singleton added to production code and not listed here causes silent state leakage between tests. Fix: a loop over the module's `.cache_clear` attributes, or a gate that diffs the two sets.

### P2 — `@pytest.mark.integration` not registered; runs inside the socket-blocked unit suite (D03-tests-003)

`tests/unit/scripts/test_check_dead_surface.py:303` applies `@pytest.mark.integration` to a class that does live filesystem I/O. The mark is not in `pytest.ini`, generating 32 `PytestUnknownMarkWarning` lines in `make check`. Worse, the class runs as a normal unit test under the socket-block fixture — if it ever makes a socket call, it will get an unexpected `NetworkAccessInUnitTestError` rather than a clean skip. Move the class to `tests/integration/` and register the mark.

### P2 — `_skip_if_no_neo4j()` duplicated in 13 integration test files (D03-tests-004)

Each integration test that needs Neo4j defines its own 5-line helper. A session-scoped `neo4j_credentials` fixture in `tests/integration/conftest.py` replaces all 13 copies.

### P2 — `test_context_builder_emits_tier_item_and_token_metrics` is 123 lines (D03-tests-005)

Single test function, violating the 40-line rule. Split into three focused tests (tier-item counters, token counters, aggregate assertion), each sharing setup via a conftest fixture.

### P2 — `_producer_keys()` nesting depth 5; rule limit is 3 (D03-tests-006)

The AST-walking function in `test_context_slot_contract.py:63-80` hits nesting level 5. Extracting `_extract_key_from_keyword(kw)` as a helper drops it to 3.

### P2 — `_patch_graph_calls` can be halved with `AsyncMock` (D03-tests-007)

About 15 of the 20 async fakes return empty lists or `None`. Replacing them with `AsyncMock(return_value=[])` inline cuts the function from 113 lines to under 40 without changing semantics, and makes it compliant. This should precede or accompany D03-tests-001's consolidation.

### P3 — 95-line historical-narrative docstring in `test_real_roadmap_fence_state_tripwire` (D03-tests-008)

The function (148 lines total) carries seven dated paragraphs tracing fence changes from 2026-08-02 to 2026-09-02 with references to DEC-nnn entries. That history belongs in DECISIONS.md. Trimming the docstring to current intent leaves a 50-line function well inside limits.

---

## Could not check

- Integration tests were skipped (eval containers running during measurement; `integration_allowed: false`).
- `radon`/`xenon` not installed: cyclomatic complexity figures are from `measurements/largest.json` (AST-based), not independently recomputed.
