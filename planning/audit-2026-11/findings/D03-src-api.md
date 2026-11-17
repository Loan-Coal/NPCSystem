# D03-src-api — Maintainability findings: api, auth, data, retrieval, main, config

## Top findings

**001 — enforce_context_budget is dead production code (Rule 7).** `context_budget_enforcer.py` contains two independent budget-enforcement algorithms. `context_builder.py` (the sole production caller) uses only `fill_to_budget_with_report` (line 165). `enforce_context_budget` (lines 42–115) is called only by two unit-test files. This is a Rule 7 violation — one concept, two paths — and leaves ~74 lines of dead non-test code. Delete the function, remove its exports, and migrate the two test files to exercise `fill_to_budget_with_report`.

**002 — post_interaction duplicates response construction 7× and exceeds depth limit.** The `post_interaction` route handler (139 lines, depth 4, complexity 13) builds the same `{"status", "ui_directive", "narration_hint", "negotiation_state"}` dict inside every one of its seven branches. The project limit is 40 lines and depth 3; this function breaches all three metrics. The fix is two targeted extractions: a `_state_to_ok(state)` projector removing the dict repetition, and a `_write_debt_edge_if_deferred()` helper flattening the depth-4 `propose_trade` block.

**003 — lifespan() at 142 lines challenges the 40-line rule.** The `main.py` lifespan coroutine (lines 106–247) is a startup/teardown sequence with ten sequentially-dependent initialization steps that must share task handles across the `try`/`finally` boundary. It violates the 40-line rule and depth-3 rule. A split is possible (extract `_run_startup` returning a small dataclass, `_run_teardown` consuming it) but this finding also challenges the rule: a lifespan coroutine with coroutine-scoped shared state is a legitimate pattern where 60–80 lines is a more honest ceiling.

**004 — dependency_singletons.py is 109 lines of pure re-exports.** The module docstring describes it as "a thin re-exporter that preserves all existing import paths after the SEV-23 split." It has no logic. 18 source files and 2 test files import from it rather than from the actual `dependencies_infra`, `dependencies_stores`, `dependencies_engines`, or `dependencies_advanced` modules. Delete it and migrate callers to import directly.

**005 — retrieval/context/__init__.py re-exports private internals for backward compat.** The package `__init__.py` explicitly re-exports ~12 private symbols (`_compress_text`, `_build_candidate`, `_enforce_final_serialized_budget`, `_estimate_tokens`, and six score extractors) to preserve import paths after prior splits. Tests import these private symbols through the package rather than from their owning sub-module, which locks every sub-module's internal interface and prevents safe renaming.

**006 — retrieval/context/ has 21 files in one flat directory.** Measurements flag this as a heap. The files span three distinct concerns: assembly (tier builders, graph readers, cache state, merger), enforcement (budget, compression, receipt), and infrastructure (protocols, utils, serializer). A new engineer cannot say what the directory contains in five minutes.

## Lower priority

**007 — 14 @field_validator docstrings say only "Delegate to check_X".** Each is a single-sentence restatement of the method body. The documentation rule mandating docstrings on every public function causes these one-line delegation wrappers to expand to five lines with zero information added. Challenges the documentation rule for sub-five-line delegation methods.

**008 — config.py embeds 80+ lines of historical measurement commentary.** The OLLAMA_CONTEXT_LENGTH block alone is 32 lines of bench data and decision history referencing DEC-215. Per the project's own principle ("this file states no facts it does not own"), that history belongs in DECISIONS.md. Confidence is medium because the blind audit restriction prevents verifying whether the DEC-nnn entries are already complete.

## Could not check

- Integration tests were skipped (containers running for a corpus operation at measurement time).
- DECISIONS.md content (blind audit restriction): cannot confirm finding 008's claim that inline commentary duplicates existing DEC entries.
