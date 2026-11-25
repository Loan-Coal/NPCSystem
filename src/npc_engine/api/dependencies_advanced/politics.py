"""
Module: dependencies_advanced.politics
Layer: api
Purpose: Singleton factory providers for political/faction engines — agenda.
Does NOT: create session-scoped or per-request dependencies, or call LLM clients.
Dependencies injected: per-engine Neo4j graph repositories (political).
Dependencies: engines.agenda.
Used by: api.dependencies_advanced (package re-exporter).
"""

from __future__ import annotations

from functools import lru_cache
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from npc_engine.engines.agenda.agenda_engine import AgendaEngine


@lru_cache
def get_agenda_engine() -> AgendaEngine:
    """Create singleton agenda engine for political vote resolution.

    Shares the Neo4j political adapter (Neo4jPoliticalRepository) as the engine's
    injected PoliticalGraphPort (DEC-122 / SEV-24) so the engine holds no session.

    Returns:
        AgendaEngine instance.
    """
    from npc_engine.api.dependencies_infra import get_graph_db
    from npc_engine.engines.agenda.agenda_engine import AgendaEngine
    from npc_engine.graph.repositories.political_repository import Neo4jPoliticalRepository

    return AgendaEngine(political_repo=Neo4jPoliticalRepository(get_graph_db()))


# --- Import-time self-registration (T31.2b, DEC-333) -------------------------

from npc_engine.scheduler.engine_registry import register_engine_slot as _register_slot  # noqa: E402

_register_slot("agenda_engine", get_agenda_engine)
