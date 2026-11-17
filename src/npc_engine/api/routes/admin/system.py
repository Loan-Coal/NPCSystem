"""
Module: system
Layer: api
Purpose: System-level API routes â€” health check, engine-status observability,
         and admin tooling probes.
Does NOT: mutate state or call external services directly.
Dependencies injected: SchemaConfig, TypeRegistry, TickScheduler, AsyncSession.
Used by: main.py (router, admin_router, v1_router)
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from neo4j import AsyncSession
from pydantic import BaseModel, ConfigDict

from npc_engine.api.dashboard import DashboardConfigView
from npc_engine.api.dependencies import get_db_session, get_game_schema, get_tick_scheduler, get_type_registry
from npc_engine.api.dependency_singletons import _llm_adapters_to_close
from npc_engine.api.helpers import OkEnvelope, ok_response
from npc_engine.config import CONTRACT_VERSION, Settings, get_settings
from npc_engine.graph.event.event_feed_queries import get_recent_event_feed
from npc_engine.scheduler.engine_status_store import EngineStatusRecord
from npc_engine.scheduler.tick_scheduler import TickScheduler
from npc_engine.schema.schema_models import SchemaConfig
from npc_engine.type_registry.contracts import TypeRegistry
from npc_engine.type_registry.serializer import serialize_registry_snapshot
from npc_engine.utils.metrics import get_metrics_registry

_DEFAULT_EVENT_LIMIT = 20


class HealthData(BaseModel):
    """Body returned by GET /health."""

    status: str
    version: str
    contract_version: int

    model_config = ConfigDict(frozen=True)


class EventFeedRow(BaseModel):
    """Typed row for GET /system/events (SEV-16) — one recent Event node."""

    event_id: str
    event_type: str
    label: str
    severity: int | None
    tick_id: int
    location_id: str
    src_character_id: str

    model_config = ConfigDict(frozen=True)


router = APIRouter()
admin_router = APIRouter()
v1_router = APIRouter(prefix="/system")


@router.get("/health", response_model=OkEnvelope[HealthData])
async def health() -> dict[str, Any]:
    """Return process liveness and the running build identifier.

    Liveness only — intentionally dependency-free (no DB/LLM probe) so it stays
    fast and cannot be taken down by a backing service. Dependency readiness lives
    on GET /readiness. `version` is the baked build SHA (L9-05): if it does not
    match the source you expect, the container is stale (rebuild with --build).
    """
    return ok_response({"status": "ok", "version": get_settings().BUILD_SHA, "contract_version": CONTRACT_VERSION})


@router.get("/readiness", response_model=OkEnvelope[dict[str, Any]])
async def readiness() -> dict[str, Any]:
    """Return readiness including LLM backend reachability."""
    llm_ready = True
    for adapter in _llm_adapters_to_close:
        if hasattr(adapter, "health_check"):
            if not await adapter.health_check():
                llm_ready = False
                break
    status = "ready" if llm_ready else "degraded"
    return ok_response({"status": status, "llm": "ok" if llm_ready else "unreachable"})


@admin_router.get("/protected", response_model=OkEnvelope[dict[str, Any]])
async def protected_probe() -> dict[str, Any]:
    """Simple protected route for auth smoke testing."""
    return ok_response({"status": "authorized"})


@admin_router.get("/schema", response_model=OkEnvelope[dict[str, Any]])
async def schema_snapshot(schema: SchemaConfig = Depends(get_game_schema)) -> dict[str, Any]:
    """Expose loaded game schema for authenticated admin clients."""
    return ok_response(schema.model_dump(mode="json"))


@admin_router.get("/schema/registry", response_model=OkEnvelope[dict[str, Any]])
async def registry_schema_snapshot(registry: TypeRegistry = Depends(get_type_registry)) -> dict[str, Any]:
    """Expose type-registry snapshot for authenticated admin clients."""
    return ok_response(serialize_registry_snapshot(registry=registry))


@v1_router.get("/engines", response_model=OkEnvelope[list[EngineStatusRecord]])
async def engine_status(scheduler: TickScheduler = Depends(get_tick_scheduler)) -> dict[str, Any]:
    """Return per-engine last-run tick, last error, and error count.

    Buyer-facing observability surface. Each entry corresponds to one registered
    engine; engines that have never run are absent from the response.

    Returns:
        Dict with ``data`` list of EngineStatusRecord dicts.
    """
    # TickScheduler.engine_status already returns serialized dicts (see its
    # property docstring); pass them through. Re-dumping caused ISSUE-062 (500).
    records = list(scheduler.engine_status.values())
    return ok_response(records)


# SEV-16: kept as dict[str, Any] by decision (DEC-114) — dynamic config snapshot.
@v1_router.get("/config", response_model=OkEnvelope[dict[str, Any]])
async def runtime_config(settings: Settings = Depends(get_settings)) -> dict[str, Any]:
    """Return a curated, read-only view of cadence and cost settings.

    Powers the designer dashboard Engines tab (S12.4). Exposes only operational
    tuning knobs â€” no secrets, API keys, or connection strings.

    Returns:
        Dict with ``data`` holding the DashboardConfigView fields.
    """
    return ok_response(DashboardConfigView.from_settings(settings).model_dump())


# SEV-16: kept as dict[str, Any] by decision (DEC-114) — dynamic metrics snapshot.
@v1_router.get("/metrics", response_model=OkEnvelope[dict[str, Any]])
async def metrics_snapshot() -> dict[str, Any]:
    """Return an immutable snapshot of in-process request and engine metrics.

    Powers the designer dashboard Analytics tab (S12.5): request counts,
    latencies, validation failures, and any degradation counters recorded since
    server start. Also carries the per-engine ``engine_error_count``,
    ``engine_last_error_tick`` and ``engine_working_set_size`` gauges (T15.1),
    which make a permanently-starved engine visible instead of silently absent.

    Returns:
        Dict with ``data`` holding ``counters``, ``observations`` and ``gauges`` maps.
    """
    return ok_response(get_metrics_registry().snapshot())


@v1_router.get("/events", response_model=OkEnvelope[list[EventFeedRow]])
async def recent_events(
    limit: int = Query(default=_DEFAULT_EVENT_LIMIT, ge=1, le=100),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Return the most recent Event nodes ordered by tick descending.

    Used by the demo WORLD panel to display a live event feed.

    Args:
        limit: Maximum number of events to return (1â€“100, default 20).
    Returns:
        Dict with ``data`` list of event dicts.
    """
    events = await get_recent_event_feed(session, limit=limit)
    return ok_response(events)
