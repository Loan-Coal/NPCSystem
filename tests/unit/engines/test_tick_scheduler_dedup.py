"""
test_tick_scheduler_dedup.py - Unit tests for (tick, engine) dedup via IdempotencyService.

Verifies:
1. Retrying a tick body for the same tick_id skips engines already recorded (RED anchor).
2. IdempotencyService supports racing-worker claim semantics required by DEC-362 without
   modification; if this test fails, halt blocked-prerequisite idempotency-claim.

Does NOT: exercise real Neo4j or LLM calls.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from npc_engine.config import Settings
from npc_engine.engines.idempotency.service import IdempotencyService
from npc_engine.graph.idempotency.idempotency_models import IdempotencyRecord
from npc_engine.scheduler.engine_registry import EngineRegistry
from npc_engine.scheduler.game_clock import GameClock
from npc_engine.scheduler.tick_scheduler import TickScheduler
from npc_engine.world.world_state import WorldState


# ---------------------------------------------------------------------------
# In-memory IdempotencyStore stub (sessionless, no Neo4j)
# ---------------------------------------------------------------------------

class _StoreStub:
    """Minimal in-memory implementation of IdempotencyStoreProtocol for unit tests."""

    def __init__(self) -> None:
        self.records: dict[tuple[str, str], IdempotencyRecord] = {}

    async def ensure_constraints(self) -> None:
        return None

    async def get_record(
        self, *, idempotency_key: str, resource_scope: str
    ) -> IdempotencyRecord | None:
        return self.records.get((idempotency_key, resource_scope))

    async def create_pending_if_absent(
        self,
        *,
        idempotency_key: str,
        resource_scope: str,
        request_hash: str,
        created_at: str,
        expires_at: str,
        pending_timeout_seconds: int,
    ) -> bool:
        key = (idempotency_key, resource_scope)
        if key in self.records:
            return False
        await self.upsert_pending(
            idempotency_key=idempotency_key,
            resource_scope=resource_scope,
            request_hash=request_hash,
            created_at=created_at,
            expires_at=expires_at,
            pending_timeout_seconds=pending_timeout_seconds,
        )
        return True

    async def upsert_pending(
        self,
        *,
        idempotency_key: str,
        resource_scope: str,
        request_hash: str,
        created_at: str,
        expires_at: str,
        pending_timeout_seconds: int,
    ) -> IdempotencyRecord:
        record = IdempotencyRecord(
            idempotency_key=idempotency_key,
            resource_scope=resource_scope,
            request_hash=request_hash,
            status="pending",
            created_at=created_at,
            expires_at=expires_at,
            pending_timeout_seconds=pending_timeout_seconds,
            updated_at=created_at,
        )
        self.records[(idempotency_key, resource_scope)] = record
        return record

    async def mark_completed(
        self,
        *,
        idempotency_key: str,
        resource_scope: str,
        request_hash: str,
        status_code: int,
        response_body: str,
        response_hash: str,
        updated_at: str,
    ) -> None:
        key = (idempotency_key, resource_scope)
        self.records[key] = self.records[key].model_copy(
            update={
                "status": "completed",
                "response_status_code": status_code,
                "response_body": response_body,
                "response_hash": response_hash,
                "updated_at": updated_at,
            }
        )

    async def release_pending(
        self,
        *,
        idempotency_key: str,
        resource_scope: str,
        request_hash: str,
    ) -> None:
        key = (idempotency_key, resource_scope)
        record = self.records.get(key)
        if record is not None and record.request_hash == request_hash and record.status == "pending":
            del self.records[key]

    async def delete_expired(self, *, now_iso: str) -> int:
        now = datetime.fromisoformat(now_iso)
        original = len(self.records)
        self.records = {
            k: v
            for k, v in self.records.items()
            if datetime.fromisoformat(v.expires_at) >= now
        }
        return original - len(self.records)


def _build_settings() -> Settings:
    return Settings(
        API_KEY_SECRET="local_dev_secret_change_this_2026",
        IDEMPOTENCY_ENFORCE_HEADER=True,
        IDEMPOTENCY_PENDING_TIMEOUT_SECONDS=30,
        IDEMPOTENCY_RETENTION_HOURS=24,
    )


def _build_service(store: _StoreStub) -> IdempotencyService:
    return IdempotencyService(settings=_build_settings(), store=store)


# ---------------------------------------------------------------------------
# Fake engine + session stubs for TickScheduler tests
# ---------------------------------------------------------------------------

class _FakeResult:
    def __init__(self, row: dict[str, Any] | None) -> None:
        self._row = row

    async def single(self) -> dict[str, Any] | None:
        return self._row

    async def consume(self) -> None:
        pass


class _FakeSession:
    async def run(self, query: str, **kwargs: Any) -> _FakeResult:
        if "WorldState" in query:
            return _FakeResult(None)
        return _FakeResult({"done": False})


class _TrackingEngine:
    """Records tick_ids for each run_tick call."""

    def __init__(self) -> None:
        self.tick_ids: list[int] = []

    async def run_tick(self, *, tick_id: int, **kwargs: Any) -> dict[str, Any]:
        self.tick_ids.append(tick_id)
        return {"tick_id": tick_id}


def _make_scheduler(
    *,
    agenda_engine: _TrackingEngine,
    idempotency_service: IdempotencyService | None = None,
) -> TickScheduler:
    return TickScheduler(
        EngineRegistry(
            gossip_handler=_TrackingEngine(),
            event_handler=_TrackingEngine(),
            agenda_engine=agenda_engine,
        ),
        GameClock(mode="game_driven"),
        gossip_interval=1,
        event_interval=1,
        idempotency_service=idempotency_service,
    )


# ---------------------------------------------------------------------------
# Test 1 (RED anchor): retry tick body skips already-recorded engines
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_retry_tick_range_skips_recorded_engines() -> None:
    """Running _run_tick_body for the same tick_id twice must call the engine once."""
    store = _StoreStub()
    service = _build_service(store)
    agenda = _TrackingEngine()
    scheduler = _make_scheduler(agenda_engine=agenda, idempotency_service=service)
    session = _FakeSession()
    world_state = WorldState()

    # First run: engine processes tick 5 and IdempotencyService records it.
    response1 = scheduler._build_empty_response()
    await scheduler._run_tick_body(
        session=session, tick_id=5, skip_llm_engines=False,
        response=response1, world_state=world_state,
    )
    assert 5 in agenda.tick_ids

    # Retry with same tick_id: dedup must skip the engine.
    response2 = scheduler._build_empty_response()
    await scheduler._run_tick_body(
        session=session, tick_id=5, skip_llm_engines=False,
        response=response2, world_state=world_state,
    )
    assert agenda.tick_ids.count(5) == 1


# ---------------------------------------------------------------------------
# Test 2: IdempotencyService racing-worker claim semantics (DEC-362 prerequisite)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_idempotency_service_racing_workers_claim_and_timeout() -> None:
    """Exactly one of two racing workers claims a (tick, engine) pair.

    A claim that remains pending past its TTL becomes claimable again.
    Uses IdempotencyService unchanged — if this fails, halt per DEC-362.
    """
    store = _StoreStub()
    service = _build_service(store)

    preflight_kwargs: dict[str, Any] = dict(
        idempotency_key="tick:7:agenda",
        method="TICK",
        path="/tick/agenda",
        query_string="",
        body_bytes=b"",
    )

    # Worker 1 claims: should proceed.
    result_w1 = await service.preflight(**preflight_kwargs)
    assert result_w1.decision == "proceed"

    # Worker 2 arrives while worker 1's pending claim is within TTL: in_flight.
    result_w2 = await service.preflight(**preflight_kwargs)
    assert result_w2.decision == "in_flight"

    # Simulate the pending record ageing past the TTL.
    scope_key = ("tick:7:agenda", "TICK:/tick/agenda")
    stale = store.records[scope_key]
    past = (datetime.now(timezone.utc) - timedelta(seconds=120)).isoformat()
    store.records[scope_key] = stale.model_copy(update={"created_at": past})

    # Worker 2 retries after TTL expiry: claim becomes available again.
    result_w2_retry = await service.preflight(**preflight_kwargs)
    assert result_w2_retry.decision == "proceed"


# ---------------------------------------------------------------------------
# Test 3: interval engines are claimed too, now that TickLease is gone (T41.3)
# ---------------------------------------------------------------------------

def _interval_scheduler(
    service: IdempotencyService, scheduler_id: str
) -> tuple[TickScheduler, _TrackingEngine, _TrackingEngine]:
    gossip, event = _TrackingEngine(), _TrackingEngine()
    scheduler = TickScheduler(
        EngineRegistry(gossip_handler=gossip, event_handler=event),
        GameClock(mode="game_driven"),
        gossip_interval=1,
        event_interval=1,
        scheduler_id=scheduler_id,
        idempotency_service=service,
    )
    return scheduler, gossip, event


async def _run_tick(scheduler: TickScheduler, tick_id: int) -> None:
    await scheduler._run_tick_body(
        session=_FakeSession(), tick_id=tick_id, skip_llm_engines=False,
        response=scheduler._build_empty_response(), world_state=WorldState(),
    )


@pytest.mark.asyncio
async def test_two_workers_run_gossip_and_event_once_per_tick() -> None:
    """Both workers see the tick as not done (the SchedulerState race); one claims it."""
    service = _build_service(_StoreStub())
    worker_a, gossip_a, event_a = _interval_scheduler(service, "main")
    worker_b, gossip_b, event_b = _interval_scheduler(service, "main")

    await _run_tick(worker_a, 3)
    await _run_tick(worker_b, 3)

    assert (gossip_a.tick_ids, event_a.tick_ids) == ([3], [3])
    assert (gossip_b.tick_ids, event_b.tick_ids) == ([], [])


@pytest.mark.asyncio
async def test_schedulers_with_different_ids_do_not_block_each_other() -> None:
    """Claims are per scheduler_id, as the lease's were."""
    service = _build_service(_StoreStub())
    world_a, gossip_a, _ = _interval_scheduler(service, "world_a")
    world_b, gossip_b, _ = _interval_scheduler(service, "world_b")

    await _run_tick(world_a, 3)
    await _run_tick(world_b, 3)

    assert gossip_a.tick_ids == gossip_b.tick_ids == [3]


# ---------------------------------------------------------------------------
# Test 4 (RED anchor): a crashing interval engine leaves tick unmarked, key released
# ---------------------------------------------------------------------------

class _CrashingEngine:
    """Engine that always raises to simulate a mid-tick crash."""

    async def run_tick(self, *, tick_id: int, **kwargs: Any) -> dict[str, Any]:
        raise RuntimeError("engine exploded")


class _TrackingSession:
    """Session stub that records mark_tick_done calls separately from is_tick_done."""

    def __init__(self) -> None:
        self.mark_calls: list[str] = []

    async def run(self, query: str, **kwargs: Any) -> _FakeResult:
        if "WorldState" in query:
            return _FakeResult(None)
        if "SET s[$key]" in query:
            self.mark_calls.append(str(kwargs.get("key", "")))
            return _FakeResult(None)
        return _FakeResult({"done": False})


@pytest.mark.asyncio
async def test_crashed_interval_engine_leaves_tick_unmarked_and_key_released() -> None:
    """Crashing interval engine must not mark the tick done and must release the idempotency key."""
    store = _StoreStub()
    service = _build_service(store)
    crashing = _CrashingEngine()
    scheduler = TickScheduler(
        EngineRegistry(gossip_handler=crashing, event_handler=_TrackingEngine()),
        GameClock(mode="game_driven"),
        gossip_interval=1,
        event_interval=1,
        scheduler_id="main",
        idempotency_service=service,
    )
    tracking_session = _TrackingSession()
    response = scheduler._build_empty_response()

    await scheduler._run_local_interval(
        session=tracking_session,
        name="gossip",
        cypher_key="gossip_ticks",
        tick_id=7,
        engine=crashing,
        response=response,
    )

    assert tracking_session.mark_calls == [], "mark_tick_done must not be called after a crash"
    idem_key = "tick:main:7:gossip"
    scope = "TICK:/tick/gossip"
    assert store.records.get((idem_key, scope)) is None, "idempotency key must be released after crash"
