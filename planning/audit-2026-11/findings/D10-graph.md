# D10-graph — Correctness & Resilience Audit

**Scope:** graph, mutation, world, retrieval, api layers  
**SHA:** 8aca2d23  
**Findings:** 7 (2 × P1, 4 × P2, 1 × P3)

---

## Top findings

### P1 — Non-atomic dialogue history replace (`D10-graph-001`)

`write_session_turns` (`session_persistence.py:87-98`) issues `_CYPHER_DELETE_PAIR_TURNS` in
one auto-commit transaction and `_CYPHER_CREATE_TURNS` in a second.  Any crash, restart, or
transient Neo4j drop between the two leaves the NPC with **zero dialogue history** — the
delete committed but the create did not.  This path is called at shutdown (`main.py:238-246`)
where failures are swallowed.  Fix: wrap both `session.run` calls inside a single
`run_in_tx(session, _work)` call.  `run_in_tx` already exists in `transaction_coordinator.py`.

### P1 — Unbounded SchedulerState arrays (`D10-graph-002`)

`_CYPHER_MARK_TICK_DONE` (`tick_scheduler_queries.py:19-27`) appends each completed tick id
to `gossip_ticks` / `event_ticks` arrays on the `SchedulerState` node and uses a Cypher
`IN` test to check duplicates.  Both the array and the check are O(N) in total tick
count.  After a few thousand ticks the check degrades visibly; at scale it becomes a
blocking scan per advance.  Fix: replace the array with a single
`last_gossip_tick` / `last_event_tick` scalar; `>= $tick_id` replaces `IN completed`.

### P2 — Dead `graph_reader.py` (`D10-graph-003`)

`src/npc_engine/graph/graph_reader.py` exports seven read functions
(`get_character_with_relations`, `get_events_for_npc`, `get_location_context`, etc.).
A full-codebase grep finds **zero callers** in `src/`, `tests/`, `scripts/`, `evals/`,
or `demo_game/`.  Coverage is 30.77% — only import and constant lines execute.
Rule 3 and Rule 1 both flag it.  Delete the file; `make check` will confirm no
dependents break.

### P2 — TickLease nodes never deleted (`D10-graph-004`)

When `distributed_lease_enabled=True`, `tick_lease_queries.py` creates one TickLease
node per `(engine, tick_id)` via MERGE.  No DELETE query exists and no cleanup
scheduler fires.  After long uptime the graph accumulates unbounded TickLease nodes.
Fix: add `cleanup_old_leases(session, retain_above_tick_id)` to `tick_lease_queries.py`
and wire it into the lifespan or the finalize path of `advance()`.

### P2 — Quest repos at 30-42% coverage (`D10-graph-005`)

`quest_reward_repository.py` (30.49%), `quest_repository.py` (41.56%), and
`quest_generation_repository.py` (42.42%) have the lowest coverage in the graph layer.
These are the write paths for player-visible reward distribution and quest persistence.
Silent failures here would not be caught until demo day.  Add unit tests using the
existing `AsyncMock` session pattern.

### P2 — Scheduler lock held across LLM calls (`D10-graph-006`)

`TickScheduler._lock` (`tick_scheduler.py:623`) is a plain `asyncio.Lock` with no
acquisition timeout.  It is held for the full `advance()` body including all
engine runs (LLM-heavy, potentially 10–30 seconds each).  Concurrent HTTP
`/v1/clock/advance` calls will block silently for the duration.  Low risk for
the demo, but `advance()` should document this behaviour and optionally expose a
`lock_timeout_seconds` parameter so the HTTP route can return 409 instead of hanging.

### P3 — Unused variable in `rumor_service.py` (`D10-graph-007`)

`mutation_distance` at `rumor_service.py:41` is assigned but never read.  Vulture
confirms it at 100% confidence.  Remove the assignment.

---

## Could not check

- **Integration tests** — skipped (`integration_allowed=false`; eval containers running).
  Graph constraint enforcement under concurrent writes could not be verified live.
- **SchedulerState array size in a live deployment** — no live Neo4j available to query.
