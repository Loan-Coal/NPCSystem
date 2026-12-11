"""
Layer: graph
Purpose: Integration tests for the report_event action against a real Neo4j: the three witness_ids
         cases, the player knowing the event, get_events_for_npc returning it as firsthand, and an
         unknown witness, location or player writing nothing.
Does NOT: test HTTP routing or ActionService idempotency storage.

Dependencies injected: eval-stack Neo4j via NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD.
"""

from __future__ import annotations

import os
from types import SimpleNamespace
from uuid import uuid4

import pytest
import pytest_asyncio
from neo4j import AsyncDriver, AsyncGraphDatabase

from npc_engine.api.dependencies import get_type_registry
from npc_engine.config import Settings
from npc_engine.engines.action.models import ReportEventAction
from npc_engine.engines.action.report_event_handler import ReportEventHandler
from npc_engine.graph.graph_reader import get_events_for_npc
from npc_engine.graph.infra.db import GraphDB
from npc_engine.graph.repositories.reported_event_repository import Neo4jReportedEventRepository
from npc_engine.services.moderation import build_input_check
from npc_engine.utils.errors import NodeNotFoundError

_TICK = 33


def _creds() -> tuple[str, str, str] | None:
    uri = os.getenv("NEO4J_URI", "")
    user = os.getenv("NEO4J_USER", "")
    password = os.getenv("NEO4J_PASSWORD", "")
    return (uri, user, password) if uri and user and password else None


def _handler() -> ReportEventHandler:
    creds = _creds()
    if creds is None:
        pytest.skip("NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD required for integration tests")
    uri, user, password = creds
    settings = Settings(
        API_KEY_SECRET="local_dev_secret_change_this_2026",
        NEO4J_URI=uri,
        NEO4J_USER=user,
        NEO4J_PASSWORD=password,
    )
    return ReportEventHandler(
        repository=Neo4jReportedEventRepository(graph_db=GraphDB(settings)),
        clock=SimpleNamespace(current_tick=_TICK),
        registry=get_type_registry(),
        moderation=build_input_check("everyone"),
    )


@pytest_asyncio.fixture
async def world():
    """Seed a location, a player, two NPCs there, one NPC elsewhere and one inactive NPC there."""
    creds = _creds()
    if creds is None:
        pytest.skip("NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD required for integration tests")
    uri, user, password = creds
    drv: AsyncDriver = AsyncGraphDatabase.driver(uri, auth=(user, password))
    s = uuid4().hex[:8]
    ids = {
        "loc": f"re-loc-{s}",
        "far_loc": f"re-farloc-{s}",
        "player": f"re-player-{s}",
        "here1": f"re-here1-{s}",
        "here2": f"re-here2-{s}",
        "far": f"re-far-{s}",
        "inactive": f"re-inactive-{s}",
    }
    async with drv.session() as session:
        await session.run(
            "CREATE (l:Location {id: $loc}), (f:Location {id: $far_loc}),"
            " (p:Character {id: $player, is_active: true, is_player: true}),"
            " (h1:Character {id: $here1, is_active: true, is_player: false}),"
            " (h2:Character {id: $here2, is_active: true, is_player: false}),"
            " (fa:Character {id: $far, is_active: true, is_player: false}),"
            " (x:Character {id: $inactive, is_active: false, is_player: false}),"
            " (h1)-[:LOCATED_AT]->(l), (h2)-[:LOCATED_AT]->(l), (x)-[:LOCATED_AT]->(l),"
            " (fa)-[:LOCATED_AT]->(f)",
            **ids,
        )
    yield drv, ids
    async with drv.session() as session:
        await session.run(
            "MATCH (n) WHERE n.id IN $ids DETACH DELETE n",
            ids=list(ids.values()),
        )
        await session.run(
            "MATCH (e:Event) WHERE e.location_id IN [$loc, $far_loc] DETACH DELETE e",
            loc=ids["loc"],
            far_loc=ids["far_loc"],
        )
    await drv.close()


def _action(ids: dict[str, str], **overrides: object) -> ReportEventAction:
    fields: dict[str, object] = {
        "location_id": ids["loc"],
        "summary": "A fire broke out\nin the granary.",
        "event_type": "fire",
        "severity": 60,
    }
    fields.update(overrides)
    return ReportEventAction(**fields)


async def _knowers(drv: AsyncDriver, event_id: str) -> dict[str, dict]:
    async with drv.session() as session:
        result = await session.run(
            "MATCH (c:Character)-[k:KNOWS_ABOUT]->(:Event {id: $e}) "
            "RETURN c.id AS id, k.knowledge_state AS state, k.learned_at_tick AS tick",
            e=event_id,
        )
        return {r["id"]: {"state": r["state"], "tick": r["tick"]} async for r in result}


async def _event_count(drv: AsyncDriver, event_id: str) -> int:
    async with drv.session() as session:
        result = await session.run("MATCH (e:Event {id: $e}) RETURN count(e) AS n", e=event_id)
        return int((await result.single())["n"])


@pytest.mark.asyncio
@pytest.mark.integration
async def test_omitted_witness_ids_means_every_active_npc_there_and_the_player(world) -> None:
    """None: the active NPCs at the location and the player know it; others and inactive NPCs do not."""
    drv, ids = world
    action_id = uuid4()

    result = await _handler().handle(action_id, ids["player"], _action(ids))

    assert result.type == "report_event"
    assert result.event_id == f"action:{action_id}"
    knowers = await _knowers(drv, result.event_id)
    assert set(knowers) == {ids["here1"], ids["here2"], ids["player"]}
    assert all(k["state"] == "knows" and k["tick"] == _TICK for k in knowers.values())


@pytest.mark.asyncio
@pytest.mark.integration
async def test_event_node_is_stored_public_non_canonical_with_folded_summary(world) -> None:
    """The stored Event carries the spec fields and a single-line summary."""
    drv, ids = world
    action_id = uuid4()

    await _handler().handle(action_id, ids["player"], _action(ids))

    async with drv.session() as session:
        result = await session.run(
            "MATCH (e:Event {id: $e}) RETURN properties(e) AS p", e=f"action:{action_id}"
        )
        props = (await result.single())["p"]
    assert props["summary"] == "A fire broke out in the granary."
    assert props["src_character_id"] == ids["player"]
    assert props["location_id"] == ids["loc"]
    assert props["event_type"] == "fire"
    assert props["severity"] == 60
    assert props["tick_id"] == _TICK
    assert props["is_public"] is True
    assert props["is_canonical"] is False
    assert props["producer"] == "action"
    assert props["origin_engine"] == "action"


@pytest.mark.asyncio
@pytest.mark.integration
async def test_listed_witnesses_are_exactly_those_wherever_they_are(world) -> None:
    """A list: only the listed NPCs (even one elsewhere) and the player know it."""
    drv, ids = world

    result = await _handler().handle(
        uuid4(), ids["player"], _action(ids, witness_ids=[ids["far"], ids["here1"]])
    )

    knowers = await _knowers(drv, result.event_id)
    assert set(knowers) == {ids["far"], ids["here1"], ids["player"]}
    assert all(k["state"] == "knows" and k["tick"] == _TICK for k in knowers.values())


@pytest.mark.asyncio
@pytest.mark.integration
async def test_empty_witness_list_means_nobody_but_the_player(world) -> None:
    """An empty list: no NPC knows it; the player still does."""
    drv, ids = world

    result = await _handler().handle(uuid4(), ids["player"], _action(ids, witness_ids=[]))

    assert set(await _knowers(drv, result.event_id)) == {ids["player"]}


@pytest.mark.asyncio
@pytest.mark.integration
async def test_witness_hears_it_firsthand_through_get_events_for_npc(world) -> None:
    """get_events_for_npc returns the event for a witness with firsthand true."""
    drv, ids = world

    result = await _handler().handle(
        uuid4(), ids["player"], _action(ids, witness_ids=[ids["here1"]])
    )

    async with drv.session() as session:
        rows = await get_events_for_npc(session, ids["here1"])
    mine = [r for r in rows if r["event"]["id"] == result.event_id]
    assert len(mine) == 1
    assert mine[0]["firsthand"] is True
    assert mine[0]["knowledge_state"] == "knows"


@pytest.mark.asyncio
@pytest.mark.integration
async def test_unknown_witness_writes_nothing(world) -> None:
    """An unknown witness id raises NodeNotFoundError; no Event and no KNOWS_ABOUT edge remain."""
    drv, ids = world
    action_id = uuid4()
    ghost = f"re-ghost-{uuid4().hex[:8]}"

    with pytest.raises(NodeNotFoundError):
        await _handler().handle(
            action_id, ids["player"], _action(ids, witness_ids=[ids["here1"], ghost])
        )

    assert await _event_count(drv, f"action:{action_id}") == 0
    assert await _knowers(drv, f"action:{action_id}") == {}


@pytest.mark.asyncio
@pytest.mark.integration
async def test_unknown_location_writes_nothing(world) -> None:
    """An unknown location raises NodeNotFoundError and stores no Event."""
    drv, ids = world
    action_id = uuid4()

    with pytest.raises(NodeNotFoundError):
        await _handler().handle(
            action_id, ids["player"], _action(ids, location_id=f"re-nowhere-{uuid4().hex[:8]}")
        )

    assert await _event_count(drv, f"action:{action_id}") == 0


@pytest.mark.asyncio
@pytest.mark.integration
async def test_unknown_player_writes_nothing(world) -> None:
    """An unknown player raises NodeNotFoundError and stores no Event."""
    drv, ids = world
    action_id = uuid4()

    with pytest.raises(NodeNotFoundError):
        await _handler().handle(action_id, f"re-noplayer-{uuid4().hex[:8]}", _action(ids))

    assert await _event_count(drv, f"action:{action_id}") == 0
