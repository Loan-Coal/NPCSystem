"""
Layer: graph
Purpose: Read what changes an item's value: where the seller is, the state of the world, and a shared faction.
Does NOT: compute prices, execute write operations or open transactions.
"""

from __future__ import annotations

from neo4j import AsyncSession
from pydantic import BaseModel, ConfigDict

from npc_engine.graph.world_state.world_state_reader import get_world_state

CYPHER_GET_PLACES_AND_SHARED_FACTION = """
OPTIONAL MATCH (:Character {id: $seller_id})-[:LOCATED_AT]->(:Location)-[:PART_OF*0..]->(place:Location)
WITH collect(DISTINCT place.location_tag) AS location_tags
RETURN location_tags,
       EXISTS {
           MATCH (:Character {id: $seller_id})-[:MEMBER_OF]->(:Faction)<-[:MEMBER_OF]-(:Character {id: $buyer_id})
       } AS shares_faction
"""


class PriceContext(BaseModel):
    """The circumstances of one sale.

    Attributes:
        location_tags: Tags of the seller's location and of every location around it.
        world_conditions: The world's epoch and its active conditions.
        shares_faction: True when buyer and seller are in the same faction.
    """

    model_config = ConfigDict(frozen=True)

    location_tags: frozenset[str] = frozenset()
    world_conditions: frozenset[str] = frozenset()
    shares_faction: bool = False


async def get_price_context(
    session: AsyncSession, *, seller_id: str, buyer_id: str | None, world_id: str
) -> PriceContext:
    """Read the circumstances of a sale.

    Args:
        session: Active Neo4j async session.
        seller_id: ID of the character who sells.
        buyer_id: ID of the character who buys, or None when unknown.
        world_id: ID of the WorldState node.

    Returns:
        The context; without a location it has no tags.
    """
    result = await session.run(CYPHER_GET_PLACES_AND_SHARED_FACTION, seller_id=seller_id, buyer_id=buyer_id)
    record = await result.single(strict=True)
    world = await get_world_state(session, world_id)
    return PriceContext(
        location_tags=frozenset(record["location_tags"]),
        world_conditions=frozenset({world.epoch, *world.active_conditions}),
        shares_faction=record["shares_faction"],
    )
