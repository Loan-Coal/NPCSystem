"""
Layer: tests/integration
Purpose: Pin the seeded amulet fork (DEC-385): the five quest definitions parse, the two choice
    UNLOCKS edges exist, and every target node a definition names is in the seeded world.
Does NOT: seed the world. It reads whatever graph the configured Neo4j holds, so it needs the eval
    stack and is run by the group's live check (DEC-412).
"""

from __future__ import annotations

import pytest
from neo4j import AsyncGraphDatabase

from npc_engine.engines.quest.quest_definition import QuestDefinition, parse_quest_definition

QUEST_IDS = [
    "aldric_deliver_quest",
    "demo_patrol_duty",
    "demo_captain_report",
    "demo_missing_goods",
    "demo_fence_confrontation",
]

CHOICE_EDGES = {
    "aldric": "demo_patrol_duty",
    "lira": "demo_missing_goods",
}

_CYPHER_DEFINITIONS = "MATCH (q:Quest) WHERE q.id IN $ids RETURN q.id AS id, q.definition AS definition"
_CYPHER_CHOICE_EDGES = """
MATCH (:Quest {id: 'aldric_deliver_quest'})-[r:UNLOCKS]->(d:Quest)
WHERE r.on_choice_id IS NOT NULL
RETURN r.on_choice_id AS choice_id, r.on_outcome AS on_outcome, d.id AS dst_id
"""
_CYPHER_EXISTING_IDS = "MATCH (n) WHERE n.id IN $ids RETURN DISTINCT n.id AS id"


async def _read(
    creds: tuple[str, str, str], cypher: str, **params: object
) -> list[dict]:
    uri, user, password = creds
    driver = AsyncGraphDatabase.driver(uri, auth=(user, password))
    try:
        async with driver.session() as session:
            result = await session.run(cypher, **params)
            return [dict(r) async for r in result]
    finally:
        await driver.close()


def _target_ids(definition: QuestDefinition) -> set[str]:
    ids = {o.target_id for o in definition.objectives if o.target_id}
    if definition.deliver_to_id:
        ids.add(definition.deliver_to_id)
    for choice in definition.choices:
        ids.update(x for x in (choice.deliver_to_id, choice.faction_id) if x)
        if choice.reward_source_id and choice.reward_source_id != "system":
            ids.add(choice.reward_source_id)
    if definition.reward_source_id != "system":
        ids.add(definition.reward_source_id)
    return ids


async def test_seeded_world_holds_the_five_quest_definitions(
    neo4j_credentials: tuple[str, str, str],
) -> None:
    rows = await _read(neo4j_credentials, _CYPHER_DEFINITIONS, ids=QUEST_IDS)

    assert {r["id"] for r in rows} == set(QUEST_IDS)
    for row in rows:
        assert parse_quest_definition(row["definition"]) is not None, row["id"]


async def test_seeded_world_has_both_choice_edges(
    neo4j_credentials: tuple[str, str, str],
) -> None:
    rows = await _read(neo4j_credentials, _CYPHER_CHOICE_EDGES)

    assert {r["choice_id"]: r["dst_id"] for r in rows} == CHOICE_EDGES
    assert {r["on_outcome"] for r in rows} == {"choice"}


async def test_every_definition_target_node_exists(
    neo4j_credentials: tuple[str, str, str],
) -> None:
    rows = await _read(neo4j_credentials, _CYPHER_DEFINITIONS, ids=QUEST_IDS)
    wanted: set[str] = set()
    for row in rows:
        definition = parse_quest_definition(row["definition"])
        assert definition is not None, row["id"]
        wanted |= _target_ids(definition)
    assert {"ancient_amulet", "aldric_merchant", "lira_fence", "captain_sorn",
            "loc_market_square", "loc_tavern", "city_guard", "thieves_guild"} <= wanted

    found = {r["id"] for r in await _read(neo4j_credentials, _CYPHER_EXISTING_IDS, ids=sorted(wanted))}

    assert wanted - found == set()
