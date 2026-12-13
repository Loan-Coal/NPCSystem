"""
Layer: graph
Purpose: Neo4j writes for player actions; move_player relocates a player in one transaction.
Does NOT: call LLMs, or decide whether an action is allowed beyond the graph checks.
"""

from __future__ import annotations

from neo4j import AsyncTransaction

from npc_engine.config import Settings, get_settings
from npc_engine.graph.graph_writer import ensure_relation_edge
from npc_engine.graph.infra.db import GraphDB
from npc_engine.graph.relations.relation_delta_writer import apply_relation_delta
from npc_engine.graph.reputation.reputation_writer import adjust_reputation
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

    def __init__(self, graph_db: GraphDB, settings: Settings | None = None) -> None:
        """Store the driver holder and the settings the relation delta bounds come from."""
        super().__init__(graph_db)
        self._settings = settings or get_settings()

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

    async def change_relationship(
        self,
        *,
        player_id: str,
        npc_id: str,
        deltas: dict[str, int],
        cause_id: str,
        tick_id: int,
    ) -> dict[str, int]:
        """Change the NPC-to-player edge (created on first contact); return clamped values.

        Raises:
            NodeNotFoundError: the player or the NPC does not exist.
            RelationDeltaExceededError: a delta exceeds the per-turn or window bound.
        """
        async with self._session() as session:
            tx = await session.begin_transaction()
            try:
                await require_participants(tx, player_id=player_id, npc_ids=[npc_id])
                await tx.commit()
            finally:
                await tx.close()
            await ensure_relation_edge(session, src_id=npc_id, dst_id=player_id)
            return await apply_relation_delta(
                session=session,
                settings=self._settings,
                src_id=npc_id,
                dst_id=player_id,
                deltas=deltas,
                cause_id=cause_id,
                tick_id=tick_id,
            )

    async def check_player(self, *, player_id: str) -> None:
        """Require an active player.

        Raises:
            NodeNotFoundError: the player does not exist.
        """
        async with self._session() as session:
            tx = await session.begin_transaction()
            try:
                await require_participants(tx, player_id=player_id)
            finally:
                await tx.close()

    async def change_reputation(self, *, player_id: str, faction_id: str, delta: int) -> int:
        """Adjust the player's faction standing within +-100 and return the new value.

        Raises:
            NodeNotFoundError: the player does not exist.
            ReputationNotFoundError: the faction does not exist.
        """
        async with self._session() as session:
            tx = await session.begin_transaction()
            try:
                await require_participants(tx, player_id=player_id)
                standing = await adjust_reputation(
                    tx, character_id=player_id, faction_id=faction_id, delta=delta
                )
                await tx.commit()
                return standing
            finally:
                await tx.close()
