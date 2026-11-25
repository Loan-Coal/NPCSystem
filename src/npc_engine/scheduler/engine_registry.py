"""
engine_registry.py - EngineRegistry dataclass holding all tick engines for TickScheduler.
Layer: engines
Purpose: Groups all engine slots into one object so TickScheduler.__init__ takes a single
         structured argument instead of 24+ Optional kwargs (DEC-333, D02-001).
Does NOT: register engines at import time (that is T31.2b) or perform I/O.
Dependencies injected: None — dataclass only; callers inject concrete engine instances.
Used by: npc_engine.scheduler.tick_scheduler; npc_engine.api.dependencies_engines
"""
from __future__ import annotations

from dataclasses import dataclass

from npc_engine.engines.base_engine import ConsolidationTickEngine, RoutineTickEngine, TickEngine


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
