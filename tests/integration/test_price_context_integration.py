"""
Layer: tests
Purpose: The price context query against a real Neo4j: nested places, world state and shared factions.
Does NOT: compute prices (tests/unit/engines/test_economy_engine.py).
"""

from __future__ import annotations

import pytest
from neo4j import AsyncDriver

from npc_engine.graph.economy.pricing_queries import PriceContext, get_price_context

pytestmark = pytest.mark.integration

_WORLD = """
CREATE (stall:Location {id: 'pc_stall', location_tag: 'stall'})-[:PART_OF]->
       (:Location {id: 'pc_market', location_tag: 'market'})-[:PART_OF]->
       (:Location {id: 'pc_district', location_tag: 'district'})-[:PART_OF]->
       (:Location {id: 'pc_city', location_tag: 'city'})
CREATE (seller:Character {id: 'pc_seller'})-[:LOCATED_AT]->(stall)
CREATE (guild:Faction {id: 'pc_guild'})
CREATE (seller)-[:MEMBER_OF]->(guild)<-[:MEMBER_OF]-(:Character {id: 'pc_member'})
CREATE (:Character {id: 'pc_stranger'})
CREATE (:WorldState {id: 'pc_world', epoch: 'war', active_conditions: '["plague"]'})
"""


async def test_a_stall_belongs_to_every_place_around_it(neo4j_rollback: AsyncDriver) -> None:
    async with neo4j_rollback.session() as session:
        await (await session.run(_WORLD)).consume()
        member = await get_price_context(session, seller_id="pc_seller", buyer_id="pc_member", world_id="pc_world")
        stranger = await get_price_context(session, seller_id="pc_seller", buyer_id="pc_stranger", world_id="pc_world")
    assert member == PriceContext(
        location_tags=frozenset({"stall", "market", "district", "city"}),
        world_conditions=frozenset({"war", "plague"}),
        shares_faction=True,
    )
    assert stranger == member.model_copy(update={"shares_faction": False})


async def test_places_that_contain_each_other_do_not_hang(neo4j_rollback: AsyncDriver) -> None:
    async with neo4j_rollback.session() as session:
        await (await session.run(
            "CREATE (a:Location {id: 'pc_a', location_tag: 'a'})-[:PART_OF]->(b:Location {id: 'pc_b', location_tag: 'b'}) "
            "CREATE (b)-[:PART_OF]->(a) CREATE (:Character {id: 'pc_lost'})-[:LOCATED_AT]->(a)"
        )).consume()
        context = await get_price_context(session, seller_id="pc_lost", buyer_id=None, world_id="pc_none")
    assert (context.location_tags, context.shares_faction) == (frozenset({"a", "b"}), False)


async def test_a_seller_without_a_place_still_gets_a_context(neo4j_rollback: AsyncDriver) -> None:
    async with neo4j_rollback.session() as session:
        context = await get_price_context(session, seller_id="pc_nobody", buyer_id=None, world_id="pc_none")
    assert context == PriceContext(world_conditions=frozenset({"age_of_peace"}))
