"""
Package: dependencies_engines
Layer: api
Purpose: Per-engine-family singleton factory providers for core domain engines,
         split from the monolithic dependencies_engines.py into cohesive submodules
         (core, quest, tick_slots) by ISSUE-105. get_tick_scheduler is defined here
         because it assembles all submodule singletons.
Does NOT: define factories in this file other than get_tick_scheduler — delegates to submodules.
Dependencies injected: none (re-exporter); get_tick_scheduler assembles the full scheduler.
Public surface: all get_* names from core, quest, tick_slots, plus get_tick_scheduler.
Used by: api.dependency_singletons, api.routes.quest, api.routes.dialogue,
         api.routes.dialogue_ws, api.dependencies, api.dependencies_stores.
"""

from __future__ import annotations

import dataclasses
from functools import lru_cache
from typing import Any

from npc_engine.api.dependencies_engines.core import (
    get_event_handler,
    get_gossip_handler,
    get_memory_engine,
    get_pricing_engine,
    get_routine_engine,
    get_story_pacing_engine,
    get_trade_engine,
)
from npc_engine.api.dependencies_engines.quest import (
    get_event_quest_trigger,
    get_interaction_graph_repo,
    get_need_quest_trigger,
    get_quest_chain_resolver,
    get_quest_generation_engine,
    get_quest_lifecycle_engine,
    get_quest_offer_service,
    get_quest_reward_router,
    get_world_state_quest_trigger,
)
from npc_engine.api.dependencies_engines.tick_slots import (
    get_director_beat_log,
    get_director_tick,
    get_goal_formation_engine,
    get_intent_formation_engine,
    get_memory_decay_tick,
    get_player_location_reader,
    get_player_model_tick,
    get_proactive_dialogue_engine,
    get_proactive_queue,
    get_relation_reader,
    get_reputation_engine,
    get_scheme_advance_tick,
    get_scheme_detection_tick,
)
from npc_engine.api.dependencies_stores import get_engine_status_store, get_game_clock
from npc_engine.config import get_settings
from npc_engine.api.dependencies_engines.engine_slots import AdvancedEngineSlots, CoreEngineSlots
from npc_engine.scheduler.engine_registry import EngineRegistry
from npc_engine.scheduler.tick_budget_guard import TickBudgetGuard
from npc_engine.scheduler.tick_scheduler import TickScheduler
from npc_engine.utils.errors import EngineWiringError

__all__ = [
    "get_director_beat_log",
    "get_director_tick",
    "get_event_handler",
    "get_event_quest_trigger",
    "get_goal_formation_engine",
    "get_gossip_handler",
    "get_intent_formation_engine",
    "get_interaction_graph_repo",
    "get_memory_decay_tick",
    "get_memory_engine",
    "get_need_quest_trigger",
    "get_player_location_reader",
    "get_player_model_tick",
    "get_pricing_engine",
    "get_proactive_dialogue_engine",
    "get_proactive_queue",
    "get_quest_chain_resolver",
    "get_quest_generation_engine",
    "get_quest_lifecycle_engine",
    "get_quest_offer_service",
    "get_quest_reward_router",
    "get_relation_reader",
    "get_reputation_engine",
    "get_routine_engine",
    "get_scheme_advance_tick",
    "get_scheme_detection_tick",
    "get_story_pacing_engine",
    "get_tick_budget_guard",
    "get_tick_scheduler",
    "get_trade_engine",
    "get_world_state_quest_trigger",
]


def _advanced_engine_kwargs() -> AdvancedEngineSlots:
    """Return advanced-engine singletons as kwargs for TickScheduler assembly."""
    from npc_engine.api.dependencies_advanced import (
        get_agenda_engine,
        get_chapter_engine,
        get_memory_consolidation_engine,
        get_need_decay_engine,
    )

    return {
        "memory_consolidation_engine": get_memory_consolidation_engine(),
        "chapter_engine": get_chapter_engine(),
        "agenda_engine": get_agenda_engine(),
        "need_decay_engine": get_need_decay_engine(),
    }


def _scheduler_config_kwargs(settings: Any) -> dict[str, Any]:
    """Return scheduler interval/lease config as kwargs for TickScheduler assembly."""
    return {
        "gossip_interval": settings.GOSSIP_TICK_INTERVAL,
        "event_interval": settings.EVENT_TICK_INTERVAL,
        "chapter_interval": settings.CHAPTER_TICK_INTERVAL,
        "distributed_lease_enabled": settings.DISTRIBUTED_TICK_LEASE_ENABLED,
        "scheduler_id": settings.TICK_SCHEDULER_ID,
        "lease_owner_id": settings.TICK_LEASE_OWNER_ID,
        "lease_ttl_seconds": settings.TICK_LEASE_TTL_SECONDS,
    }


def _core_engine_kwargs() -> CoreEngineSlots:
    """Return core-engine singletons as kwargs for TickScheduler assembly."""
    return {
        "gossip_handler": get_gossip_handler(),
        "event_handler": get_event_handler(),
        "routine_engine": get_routine_engine(),
        "story_pacing_engine": get_story_pacing_engine(),
        "event_quest_trigger": get_event_quest_trigger(),
        "need_quest_trigger": get_need_quest_trigger(),
        "world_state_quest_trigger": get_world_state_quest_trigger(),
        "proactive_dialogue_engine": get_proactive_dialogue_engine(),
        "reputation_engine": get_reputation_engine(),
        "intent_formation_engine": get_intent_formation_engine(),
        "goal_formation_engine": get_goal_formation_engine(),
        "player_model_engine": get_player_model_tick(),
        "director_engine": get_director_tick(),
        "memory_decay_engine": get_memory_decay_tick(),
        "scheme_advance_engine": get_scheme_advance_tick(),
        "scheme_detection_engine": get_scheme_detection_tick(),
    }



def _tick_scheduler_engine_slots() -> frozenset[str]:
    """Return every field name on EngineRegistry.

    Derived from EngineRegistry fields rather than copied into a list, so an engine
    slot added to EngineRegistry and forgotten in the composition root reds the guard
    instead of silently no-opping on every tick (R3.4b). The count is pinned by
    test_tick_scheduler_wiring.py because a protocol rename empties this set without
    failing anything (R3.5).

    Returns:
        Frozenset of field names.
    """
    return frozenset(f.name for f in dataclasses.fields(EngineRegistry))


TICK_SCHEDULER_ENGINE_SLOTS: frozenset[str] = _tick_scheduler_engine_slots()


def _assert_every_engine_slot_wired(registry: EngineRegistry) -> None:
    """Fail fast when any engine slot on the registry is None.

    Args:
        registry: Fully assembled engine registry from the composition root.

    Raises:
        EngineWiringError: If any field is None.
    """
    unwired = tuple(sorted(
        f.name
        for f in dataclasses.fields(registry)
        if getattr(registry, f.name) is None
    ))
    if unwired:
        raise EngineWiringError(slots=unwired)


@lru_cache
def get_tick_budget_guard() -> TickBudgetGuard:
    """Return the singleton TickBudgetGuard shared by the scheduler and autopilot.

    Both clock modes (game_driven and autopilot) reference the same instance so
    LLM call counts accumulate in one sliding window regardless of which mode is active.
    """
    settings = get_settings()
    return TickBudgetGuard(max_per_minute=settings.TICK_LLM_CALLS_PER_MINUTE_MAX)


@lru_cache
def get_tick_scheduler() -> TickScheduler:
    """Return the singleton TickScheduler wired to all shared engine singletons.

    Raises:
        EngineWiringError: If any EngineRegistry slot is None.
    """
    settings = get_settings()
    registry = EngineRegistry(**_core_engine_kwargs(), **_advanced_engine_kwargs())
    _assert_every_engine_slot_wired(registry)
    return TickScheduler(
        engines=registry,
        clock=get_game_clock(),
        gossip_interval=settings.GOSSIP_TICK_INTERVAL,
        event_interval=settings.EVENT_TICK_INTERVAL,
        chapter_interval=settings.CHAPTER_TICK_INTERVAL,
        distributed_lease_enabled=settings.DISTRIBUTED_TICK_LEASE_ENABLED,
        scheduler_id=settings.TICK_SCHEDULER_ID,
        lease_owner_id=settings.TICK_LEASE_OWNER_ID,
        lease_ttl_seconds=settings.TICK_LEASE_TTL_SECONDS,
        engine_status_store=get_engine_status_store(),
        budget_guard=get_tick_budget_guard(),
    )
