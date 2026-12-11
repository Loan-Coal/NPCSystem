"""
Layer: graph
Purpose: Check that the participants of a player action exist as the right kind of Character.
Does NOT: write to the graph, or check locations or items.
"""

from __future__ import annotations

from collections.abc import Sequence

from neo4j import AsyncTransaction

from npc_engine.utils.errors import NodeNotFoundError

_CYPHER_ACTIVE_PLAYER = """
MATCH (c:Character {id: $id})
WHERE c.is_active = true AND c.is_player = true
RETURN c.id AS id
"""

_CYPHER_ACTIVE_NPCS = """
UNWIND $ids AS id
OPTIONAL MATCH (c:Character {id: id})
WHERE c.is_active = true AND coalesce(c.is_player, false) = false
RETURN id, c.id AS found
"""


async def require_participants(
    tx: AsyncTransaction, *, player_id: str, npc_ids: Sequence[str] = ()
) -> None:
    """Require an active player and active non-player NPCs.

    Raises:
        NodeNotFoundError: naming the first id that is missing or of the wrong kind.
    """
    result = await tx.run(_CYPHER_ACTIVE_PLAYER, id=player_id)
    if await result.single() is None:
        raise NodeNotFoundError(node_type="Character", node_id=player_id)
    if not npc_ids:
        return
    result = await tx.run(_CYPHER_ACTIVE_NPCS, ids=list(npc_ids))
    async for record in result:
        if record["found"] is None:
            raise NodeNotFoundError(node_type="Character", node_id=record["id"])
