# D10-tick audit findings — correctness & resilience (tick scope)

**Scope:** `engines/`, `scheduler/`, `services/`, `cache/`, `main.py`
**Could not check:** integration tests (integration_allowed=false); gossip/event engine write idempotency (would confirm severity of D10-tick-002).

---

## Top findings

**D10-tick-001 (P1)** — `SchedulerState.gossip_ticks` and `event_ticks` lists grow unboundedly.
`_CYPHER_MARK_TICK_DONE` appends every completed tick ID to a Neo4j array property with no pruning
(`tick_scheduler_queries.py:19-26`). Every `is_tick_done` call does `$tick_id IN completed` —
a linear scan. A production game running for weeks accumulates thousands of entries; every gossip
and event tick gets slower. Fix: cap the list at `completed[-N..]` where N ≥ 2× gossip_interval.

**D10-tick-002 (P1, medium confidence)** — Distributed path silent result loss + double-run.
In `_run_distributed_engine_tick` (line 304–311), after a successful engine run, `mark_done`
can fail (transient Neo4j error). The exception propagates to `_run_distributed_interval` (line
374–391), which catches it and returns `(False, None)`. The row from the successful run is
discarded. The lease TTL then expires and another worker re-claims and re-runs the same tick.
Fix: emit the row before calling `mark_done`; treat `mark_done` failure as a warn-only event
rather than raising `RuntimeError`.

**D10-tick-003 (P1)** — 14 non-gossip/event engines have no replay dedup.
The comment at `tick_scheduler.py:496-502` explicitly acknowledges that on `_persist_clock`
failure, all engines re-run. Only gossip and event have tick-done dedup; the 14 engines in
`_ordered_tick_engines()` (need_decay, reputation, intent_formation, routine, etc.) do not.
Engines like `need_decay` apply cumulative stat changes — double-applying them corrupts NPC
state. This is ISSUE-165 open. Decision needed: classify each engine as idempotent or not,
then add dedup for the non-idempotent ones.

**D10-tick-004 (P2)** — Failed gossip/event ticks permanently suppressed.
`_run_local_interval` (line 406–407) calls `mark_tick_done` unconditionally even when
`_run_engine_safe` returned `None` (engine error). The tick is permanently marked done with no
retry. For transient Neo4j failures, this silently drops a gossip tick forever. No circuit
breaker, no structured warning. Either document this as intentional or gate `mark_tick_done` on
a successful result.

**D10-tick-005 (P2)** — `RedisRuntime` is a dead connection: connected at startup, never read.
`redis_runtime.is_available` has no callers outside the class itself. `main.py` calls
`connect()`/`close()` but nothing reads `_client`. Cache module coverage is 40%
(`measurements/coverage_by_tree.json`), consistent with only lifecycle paths being tested.
Delete `cache/redis_runtime.py` and its lifecycle from `main.py`. Saves ~100 LOC and removes
startup overhead for a non-existent feature.

**D10-tick-006 (P2)** — `mark_lease_failed` leaves TickLease.status as `'claimed'`.
`_CYPHER_MARK_FAILED` (tick_lease_queries.py:51–57) sets `lease_until_ms=0` for re-claim
eligibility but never changes `l.status`. A failed lease is indistinguishable from a live
claimed lease in diagnostics. Add `l.status = 'failed'` to the query; two-line change.

**D10-tick-007 (P3)** — Redundant pre-loop `get_world_state` in `_advance_ticks`.
Lines 593–596 read `world_state` once before the loop and again on the first loop iteration,
immediately overwriting the first result. One wasted Neo4j round-trip per `advance()` call.
Delete line 593.

**D10-tick-008 (P3)** — Private attribute `_max_per_minute` accessed from two callers.
`tick_autopilot.py:91` and `tick_scheduler.py:558` both access `_budget_guard._max_per_minute`
directly. Add a `max_per_minute` property to `TickBudgetGuard`; three-line fix.
