# D03-src-graph — Maintainability: graph, mutation, world

Scope: `src/npc_engine/graph`, `src/npc_engine/mutation`, `src/npc_engine/world`.
Mutation and world are clean and small. All findings are in graph/.

## Top findings

**P1 — Repository session boilerplate (001).** 31 adapter classes in `graph/repositories/` each
repeat `await self._graph_db.connect(); async with self._graph_db.get_session() as session:` on
every method — no base class. I confirmed 31 files via grep; `quest_generation_repository.py` has
16 occurrences alone. A `Neo4jRepositoryBase._in_session(coro)` helper removes ~190 lines and
eliminates the error mode where a new method forgets `connect()`.

**P2 — graph/ coverage 75.8% (002).** Measurements show 4301 statements, 3261 covered — 1040 gap,
below the 80% project threshold. Integration tests were skipped (eval containers active), so the
real gap may be larger. The political/, intrigue/, and narrative/ subdirectories appear
under-tested.

**P2 — Three classes in one file (003).** `quest_generation_repository.py` holds
`Neo4jQuestGenerationRepository`, `Neo4jEventTriggerRepository`, and `Neo4jNeedTriggerRepository`.
Three distinct domain adapters in one file violates SRP. The split is mechanical: three files,
no logic change.

**P2 — assert used as type narrower (004).** Three writer files use `assert record is not None`
to satisfy the type checker after a call to a helper that always raises. Under `python -O` the
assert is stripped, leaving an unreachable use of `record`. Annotating those helpers
`-> NoReturn` fixes this correctly with no assert needed.

**P2 — check_treaty_conditions_mechanical complexity=12, nesting=4 (005).** One function
queries the DB, decodes JSON, loops, and writes — four concerns in 47 lines. It is the
highest-complexity function in scope and the hardest to test in isolation. Extracting a
`_decode_conditions` helper and a single-condition checker reduces the orchestrator to ~15
lines; each piece is then independently testable.

**P2 — 40-line limit collides with mandatory docstrings (006, challenges rule).**
`apply_currency_transfer` (77 lines) and `build_currency_transfer_command` (68 lines) exceed the
limit, but each carries ~20 lines of mandatory docstring for a function with 8 parameters and
three exception paths. The logic in both is 45–50 lines — just over the limit if docstrings are
excluded. Splitting creates hollow pass-through wrappers. The 40-line rule should either exclude
docstring lines from its count, or the doc format should allow abbreviated Args/Returns for
fully-annotated signatures.

**P2 — Silent unused `tick` on expire_treaty and break_treaty (007).** Both functions accept
`tick: int`, document it as "unused in write but kept for auditability", and do nothing with it.
Either remove the parameter or write the audit log. Callers are silently passing a value into a
hole.

## Minor findings

**P3 — mutation_distance unused in create_rumor (008).** Vulture flagged `rumor_service.py:41`
at 100% confidence. The parameter is not forwarded to the Cypher query and is never stored.
Delete the parameter and update callers.

**P3 — graph_reader.py flat catch-all (009).** A 269-line file at the graph/ root holds
mixed read-only queries across several domains. Each function belongs in an existing domain
subdirectory (`get_npc_location_id` → `graph/location/`, etc.). Moving them is mechanical;
callers change only their import path.

**P3 — Module docstring format disproportionate in small utility files (010, challenges rule).**
The mandatory 6-line Module/Layer/Purpose/Does NOT/Dependencies/Used by block is 18% of
`world_state.py` (a 44-line file). A 2-line abbreviated header for files under 60 lines would
reduce noise without losing the orientation the rule provides.

## Could not check

- Per-subdirectory coverage within graph/: `coverage_by_tree.json` gives only a single
  graph/ total; I cannot pinpoint which subdirectories own the 1040 uncovered statements.
- Integration tests were skipped; paths exercised only under live Neo4j are uncharted.
