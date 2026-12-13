"""
Layer: graph
Purpose: Neo4j adapter for the interaction graph domain. Opens a session per call from the
         injected GraphDB and delegates to quest_writer / quest_queries,
         holding no session between reads.
         Swap seam for cache/alternate DB/microservice backends (DEC-122 / SEV-24).
Does NOT: mutate quest state, contain handler/verifier logic, call LLMs, or import engines.
"""

from __future__ import annotations

from typing import Any
from npc_engine.graph.infra.db import GraphDB
from npc_engine.graph.repositories.repository_base import Neo4jRepositoryBase
from npc_engine.graph.quest.quest_queries import get_active_quest_for_player
from npc_engine.graph.quest.quest_writer import get_quest_state


class Neo4jInteractionRepository(Neo4jRepositoryBase):
    """Session-per-call Neo4j adapter for interaction reads."""

    def __init__(self, graph_db: GraphDB) -> None:
        """Store the injected driver holder.

        Args:
            graph_db: Neo4j driver holder providing connect() + get_session().
        """
        super().__init__(graph_db)

    async def get_quest_state(self, *, quest_id: str, player_id: str) -> dict[str, Any] | None:
        """Open a session and return the QuestState snapshot for (quest_id, player_id)."""
        async with self._session() as session:
            return await get_quest_state(session=session, quest_id=quest_id, player_id=player_id)

    async def get_active_quest_for_player(self, *, player_id: str) -> dict[str, Any] | None:
        """Open a session and return the player's most recent active quest state."""
        async with self._session() as session:
            return await get_active_quest_for_player(session, player_id)
