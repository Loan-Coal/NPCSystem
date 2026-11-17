# D04-src-graph — Simplicity audit: graph / mutation / world

**Scope:** `src/npc_engine/graph/`, `src/npc_engine/mutation/`, `src/npc_engine/world/`

## Top findings

**D04-src-graph-001 (P2 / M)** — `mutation/` is an entire separate package with one non-test
caller. `relation_delta_writer.py` is the only production importer of both
`delta_log_manager.py` and `modifier_bounds_validator.py`. Rule 4 sets the bar at 2+
implementors or 3+ callers; this package meets neither. Merge both modules into
`graph/relations/` and delete the now-empty `mutation/` directory (net ~−15 LOC, removes
the package boundary that makes the architecture diagram misleading).

**D04-src-graph-004 + D04-src-graph-005 (P2 / S+L)** — The graph layer carries a
codebase-wide `_svc` forwarding pattern: service files re-export query functions under a
`_svc` suffix with no added logic. D04-004 is the specific instance in `rumor_service.py`
(four wrappers, callers confirmed); D04-005 is the systemic version across 15+ service
files (~30+ wrappers). D04-005 is filed as `decide` because the intent is ambiguous — if
this is a deliberate stability shim it needs documentation and actual added logic; if it
grew accidentally it should be deleted entirely. Rumor is the only file where caller
counts were fully confirmed in this audit.

**D04-src-graph-002 (P2 / S)** — `get_rumor_believers` and its `_svc` wrapper have zero
production callers. Only a unit test imports the wrapper. Delete both the query function
and the wrapper; update the test.

**D04-src-graph-003 (P3 / S)** — `create_rumor` accepts a `mutation_distance: int = 0`
parameter that is never read in the function body and never passed by any caller. Vulture
flags it at 100% confidence. The Cypher hardcodes `r.mutation_distance = 0` for root
rumors; child distance is derived by the graph, not from this parameter. Remove the
parameter and its docstring entry.

**D04-src-graph-006 (P3 / S)** — `migration_state_models.py` and
`migration_state_writer.py` live under `src/npc_engine/graph/infra/` but are exclusively
called from `scripts/migrations/_support.py` with no src/ runtime callers. They are
installed as part of the package but serve only the migration tool. Moving them to
`scripts/migrations/` would remove dead surface from the installed module; the trade-off
is a decision (see D04-006).

## What could not be checked

- **Integration-test coverage gap in graph/:** 1040 statements uncovered (75.8%
  measured). Integration tests were skipped during measurement because containers were not
  running. Whether the gap represents genuinely untested paths or just un-exercised
  integration fixtures cannot be determined without a live Neo4j run.
- **_svc intent (D04-005):** Whether the forwarding-wrapper pattern is a deliberate
  architectural choice is not visible from code alone. DECISIONS.md is a banned file for
  this blind audit. D04-005 is therefore filed as `decide` rather than `delete`.
