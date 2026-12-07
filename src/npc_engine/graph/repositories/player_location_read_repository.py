"""
Module: player_location_read_repository
Layer: graph
Purpose: Neo4j adapter for the shared player-location read domain. Opens a session per
         call from the injected GraphDB and delegates to PlayerLocationReader, so engines
         depend on the PlayerLocationReadPort abstraction and hold no session.
         Swap seam for cache/alternate DB/microservice backends (DEC-122 / SEV-24).
Does NOT: move NPCs, contain engine logic, call LLMs, or import engines.
Dependencies injected: GraphDB (Neo4j driver holder).
Used by: api composition root (engines reading player/NPC co-location state).
"""

from __future__ import annotations

from npc_engine.graph.infra.db import GraphDB
from npc_engine.graph.location.player_location_reader import PlayerLocationReader
from npc_engine.graph.repositories.repository_base import Neo4jRepositoryBase


class Neo4jPlayerLocationReadRepository(Neo4jRepositoryBase):
    """Session-per-call Neo4j adapter for player-location reads (PlayerLocationReadPort)."""

    def __init__(self, graph_db: GraphDB) -> None:
        """Store the injected driver holder and a stateless reader.

        Args:
            graph_db: Neo4j driver holder providing connect() + get_session().
        """
        super().__init__(graph_db)
        self._reader = PlayerLocationReader()

    async def get_collocated_pairs(self) -> list[tuple[str, str]]:
        """Open a session and return all (npc_id, player_id) co-located pairs."""
        async with self._session() as session:
            return await self._reader.get_collocated_pairs(session)

    async def get_player_idle_ticks(
        self, *, npc_id: str, player_id: str, tick_id: int
    ) -> int:
        """Open a session and return the player's idle-tick count at the NPC's location."""
        async with self._session() as session:
            return await self._reader.get_player_idle_ticks(
                session, npc_id=npc_id, player_id=player_id, tick_id=tick_id
            )
