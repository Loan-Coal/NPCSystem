"""
engine_registry.py - EngineRegistry dataclass and import-time self-registration.
Layer: engines
Purpose: Groups all engine slots into one object so TickScheduler.__init__ takes a single
         structured argument instead of 24+ Optional kwargs (DEC-333, D02-001, D02-006).
         Also exposes register_engine_slot() so dependency modules self-register at import
         time and build_engine_registry() so the composition root shrinks to imports (T31.2b).
Does NOT: perform I/O or construct engine instances.
Dependencies: engines.base_engine, utils.errors.
Dependencies injected: None — dataclass only; callers inject concrete engine instances.
Used by: npc_engine.scheduler.tick_scheduler; npc_engine.api.dependencies_engines
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, fields
from typing import Any

from npc_engine.engines.base_engine import ConsolidationTickEngine, RoutineTickEngine, TickEngine
from npc_engine.utils.errors import EngineWiringError

_UNKNOWN_SLOT_FIX = "an EngineRegistry field for each slot, plus TickScheduler wiring to run it"

_SLOT_REGISTRY: dict[str, Callable[[], Any]] = {}


def register_engine_slot(slot_name: str, factory: Callable[[], Any]) -> None:
    """Register a factory callable under its EngineRegistry field name.

    Called at module level by each dependency module so the slot appears in
    registered_slots() without editing the composition root.

    Args:
        slot_name: Must match a field name on EngineRegistry.
        factory: Zero-argument callable returning the engine instance.
    """
    _SLOT_REGISTRY[slot_name] = factory


def registered_slots() -> frozenset[str]:
    """Return the set of currently-registered slot names."""
    return frozenset(_SLOT_REGISTRY)


def build_engine_registry() -> EngineRegistry:
    """Build an EngineRegistry by calling every registered slot factory.

    Slot names are checked before any factory runs. A name with no EngineRegistry
    field is a wiring bug, not a stub to ignore: a new engine needs a field here plus
    TickScheduler wiring, and self-registration alone does not supply either.

    Returns:
        EngineRegistry with every registered field populated.

    Raises:
        EngineWiringError: If a registered slot name is not an EngineRegistry field.
        TypeError: If a required field (gossip_handler, event_handler) was not
            registered before this call.
    """
    valid = frozenset(f.name for f in fields(EngineRegistry))
    unknown = tuple(sorted(frozenset(_SLOT_REGISTRY) - valid))
    if unknown:
        raise EngineWiringError(slots=unknown, missing=_UNKNOWN_SLOT_FIX)
    kwargs: dict[str, Any] = {slot: factory() for slot, factory in _SLOT_REGISTRY.items()}
    return EngineRegistry(**kwargs)


@dataclass
class EngineRegistry:
    """Groups all tick engine slots for injection into TickScheduler.

    Required fields (no default):
        gossip_handler, event_handler — always present; called every interval.

    Optional fields — None means the engine is absent; TickScheduler skips it silently.
    The composition root (npc_engine.api.dependencies_engines) must fill every slot.
    """

    gossip_handler: TickEngine
    event_handler: TickEngine
    routine_engine: RoutineTickEngine | None = None
    story_pacing_engine: TickEngine | None = None
    memory_consolidation_engine: ConsolidationTickEngine | None = None
    chapter_engine: TickEngine | None = None
    agenda_engine: TickEngine | None = None
    need_decay_engine: TickEngine | None = None
    event_quest_trigger: TickEngine | None = None
    need_quest_trigger: TickEngine | None = None
    world_state_quest_trigger: TickEngine | None = None
    proactive_dialogue_engine: TickEngine | None = None
    reputation_engine: TickEngine | None = None
    intent_formation_engine: TickEngine | None = None
    goal_formation_engine: TickEngine | None = None
    player_model_engine: TickEngine | None = None
    director_engine: TickEngine | None = None
    memory_decay_engine: TickEngine | None = None
    scheme_advance_engine: TickEngine | None = None
    scheme_detection_engine: TickEngine | None = None
