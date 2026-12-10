"""
Layer: graph
Purpose: Neo4j writes for player actions; move_player relocates a player in one transaction.
Does NOT: call LLMs, or decide whether an action is allowed beyond the graph checks.
"""

from __future__ import annotations

from neo4j import AsyncTransaction

from npc_engine.graph.character.action_participants import require_participants
from npc_engine.graph.location.location_history_service import record_departure
from npc_engine.graph.repositories.repository_base import Neo4jRepositoryBase
from npc_engine.graph.scheduling.routine_queries import CYPHER_UPDATE_LOCATED_AT
from npc_engine.utils.errors import NodeNotFoundError

_CYPHER_LOCATION_EXISTS = "MATCH (l:Location {id: $id}) RETURN l.id AS id"

_CYPHER_LOCK_AND_READ_LOCATION = """
MATCH (c:Character {id: $player_id})
SET c.last_graph_updated_at = datetime()
WITH c
OPTIONAL MATCH (c)-[r:LOCATED_AT]->(old:Location)
RETURN old.id AS location_id, r.arrived_at_tick AS arrived_at_tick
"""


class Neo4jPlayerActionRepository(Neo4jRepositoryBase):
    """Player action writes."""

    async def move_player(self, *, player_id: str, location_id: str, tick_id: int) -> None:
        """Move an active player to a location, archiving the old stay as WAS_AT.

        Raises:
            NodeNotFoundError: the player or the location does not exist.
        """
        async with self._session() as session:
            tx = await session.begin_transaction()
            try:
                await self._move(tx, player_id, location_id, tick_id)
                await tx.commit()
            finally:
                await tx.close()

    @staticmethod
    async def _move(
        tx: AsyncTransaction, player_id: str, location_id: str, tick_id: int
    ) -> None:
        await require_participants(tx, player_id=player_id)
        result = await tx.run(_CYPHER_LOCATION_EXISTS, id=location_id)
        if await result.single() is None:
            raise NodeNotFoundError(node_type="Location", node_id=location_id)
        result = await tx.run(_CYPHER_LOCK_AND_READ_LOCATION, player_id=player_id)
        current = await result.single()
        if current is None or current["location_id"] == location_id:
            return
        old_id = current["location_id"]
        if old_id is not None:
            arrived = current["arrived_at_tick"]
            await record_departure(
                tx,
                character_id=player_id,
                location_id=old_id,
                arrived_at_tick=tick_id if arrived is None else arrived,
                departed_at_tick=tick_id,
                reason="player_move",
            )
        await tx.run(
            CYPHER_UPDATE_LOCATED_AT,
            character_id=player_id,
            location_id=location_id,
            arrived_at_tick=tick_id,
        )
