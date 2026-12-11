"""
Layer: graph
Purpose: Neo4j write for the report_event player action: the event and who knows it.
Does NOT: call LLMs, moderate text or build the event node.
"""

from __future__ import annotations

from typing import Any

from npc_engine.graph.character.action_participants import require_participants
from npc_engine.graph.event.event_queries import mark_characters_know_event_tx, seed_awareness_tx
from npc_engine.graph.event.event_writer import upsert_event
from npc_engine.graph.infra.db import GraphDB
from npc_engine.graph.repositories.repository_base import Neo4jRepositoryBase
from npc_engine.utils.errors import NodeNotFoundError

_CYPHER_LOCATION_EXISTS = "MATCH (l:Location {id: $id}) RETURN l.id AS id"


class Neo4jReportedEventRepository(Neo4jRepositoryBase):
    """Reported event writes."""

    def __init__(self, graph_db: GraphDB) -> None:
        """Store the driver holder."""
        super().__init__(graph_db)

    async def report_event(
        self,
        *,
        event: Any,
        player_id: str,
        witness_ids: list[str] | None,
        tick_id: int,
    ) -> str:
        """Store the event, its witnesses and the player in one transaction; return its id."""
        async with self._session() as session:
            tx = await session.begin_transaction()
            try:
                await require_participants(tx, player_id=player_id, npc_ids=witness_ids or [])
                result = await tx.run(_CYPHER_LOCATION_EXISTS, id=event.location_id)
                if await result.single() is None:
                    raise NodeNotFoundError(node_type="Location", node_id=event.location_id)
                await upsert_event(tx, event)
                if witness_ids is None:
                    await seed_awareness_tx(tx, event.id, event.location_id, tick_id)
                else:
                    await mark_characters_know_event_tx(tx, event.id, witness_ids, tick_id)
                await mark_characters_know_event_tx(tx, event.id, [player_id], tick_id)
                await tx.commit()
            finally:
                await tx.close()
        return str(event.id)
