"""
Layer: tests/integration
Purpose: T47.5 on the seeded eval stack: after an NPC retells an event to the player, the player has one
         HEARD_ACCOUNT edge per teller, carrying that NPC's own account and distortion_level, readable
         over GET /v1/graph/edges/HEARD_ACCOUNT?src_id=player_demo; a repeat telling updates the edge and
         a second NPC adds a second one.
Does NOT: call an LLM; the reply text is the NPC's seeded account, so the match is deterministic.
         The live-model check lives in planning/evidence/T47.5_live_check.txt.

Dependencies injected: seeded eval-stack Neo4j via NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD, and the eval
API at EVAL_BASE_URL (default http://localhost:8001) with EVAL_API_KEY.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
import pytest_asyncio
from neo4j import AsyncDriver, AsyncGraphDatabase

from npc_engine.config import Settings
from npc_engine.engines.dialogue.told_events import ToldEventRecorder
from npc_engine.graph.infra.db import GraphDB
from npc_engine.graph.repositories.dialogue_repository import Neo4jDialogueRepository

_PLAYER = "player_demo"
_EVENT = "northern_war_begins"
_BASE_URL = os.getenv("EVAL_BASE_URL", "http://localhost:8001")


def _creds() -> tuple[str, str, str]:
    uri = os.getenv("NEO4J_URI", "")
    user = os.getenv("NEO4J_USER", "")
    password = os.getenv("NEO4J_PASSWORD", "")
    if not uri or not user or not password:
        pytest.skip("NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD required for integration tests")
    return uri, user, password


async def _player_knows(drv: AsyncDriver) -> set[str]:
    async with drv.session() as s:
        result = await s.run(
            "MATCH (:Character {id: $p})-[:KNOWS_ABOUT]->(e:Event) RETURN e.id AS id", p=_PLAYER
        )
        return {r["id"] async for r in result}


async def _clear_player_hearsay(drv: AsyncDriver, keep_knows: set[str]) -> None:
    async with drv.session() as s:
        await s.run("MATCH (:Character {id: $p})-[h:HEARD_ACCOUNT]->() DELETE h", p=_PLAYER)
        await s.run(
            "MATCH (:Character {id: $p})-[k:KNOWS_ABOUT]->(e:Event) WHERE NOT e.id IN $keep DELETE k",
            p=_PLAYER, keep=sorted(keep_knows),
        )


@pytest_asyncio.fixture
async def stack() -> AsyncIterator[tuple[AsyncDriver, ToldEventRecorder]]:
    """Yield a driver and a recorder on the eval stack; leave the player's seeded edges as found."""
    uri, user, password = _creds()
    drv: AsyncDriver = AsyncGraphDatabase.driver(uri, auth=(user, password))
    graph_db = GraphDB(Settings(
        API_KEY_SECRET="local_dev_secret_change_this_2026",
        NEO4J_URI=uri, NEO4J_USER=user, NEO4J_PASSWORD=password,
    ))
    await graph_db.connect()
    knows_before = await _player_knows(drv)
    await _clear_player_hearsay(drv, knows_before)
    recorder = ToldEventRecorder(
        Neo4jDialogueRepository(graph_db), min_shared_words=3, min_share=0.25
    )
    try:
        yield drv, recorder
    finally:
        await _clear_player_hearsay(drv, knows_before)
        await graph_db.close()
        await drv.close()


async def _own_account(drv: AsyncDriver, npc_id: str) -> tuple[str, int]:
    async with drv.session() as s:
        result = await s.run(
            "MATCH (:Character {id: $n})-[k:KNOWS_ABOUT]->(e:Event {id: $e}) "
            "RETURN coalesce(k.distorted_summary, e.summary) AS account, "
            "coalesce(k.distortion_level, 0) AS level",
            n=npc_id, e=_EVENT,
        )
        record = await result.single()
    assert record is not None, f"{npc_id} has no KNOWS_ABOUT to {_EVENT}: is the eval stack seeded?"
    return str(record["account"]), int(record["level"])


async def _heard_edges() -> list[dict[str, Any]]:
    key = os.getenv("EVAL_API_KEY", "local_dev_secret_change_this_2026")
    async with httpx.AsyncClient(base_url=_BASE_URL, timeout=10.0) as client:
        response = await client.get(
            "/v1/graph/edges/HEARD_ACCOUNT",
            params={"src_id": _PLAYER},
            headers={"Authorization": f"Bearer {key}"},
        )
    response.raise_for_status()
    data: list[dict[str, Any]] = response.json()["data"]
    return data


@pytest.mark.asyncio
@pytest.mark.integration
async def test_telling_leaves_one_edge_with_the_npcs_own_account(stack) -> None:
    """After captain_sorn retells the war, the player has one HEARD_ACCOUNT edge from him with his account."""
    drv, recorder = stack
    account, level = await _own_account(drv, "captain_sorn")

    told = await recorder.record(
        npc_id="captain_sorn", player_id=_PLAYER, reply=f"Listen well, friend. {account}", tick_id=5000
    )

    edges = await _heard_edges()
    assert told == [_EVENT]
    assert len(edges) == 1, edges
    assert edges[0]["dst_id"] == _EVENT
    assert edges[0]["source_character_id"] == "captain_sorn"
    assert edges[0]["account"] == account
    assert edges[0]["distortion_level"] == level


@pytest.mark.asyncio
@pytest.mark.integration
async def test_small_talk_leaves_no_edge(stack) -> None:
    """A reply that retells nothing leaves the player with no HEARD_ACCOUNT edge."""
    _, recorder = stack

    told = await recorder.record(
        npc_id="captain_sorn", player_id=_PLAYER,
        reply="Welcome, traveler! Warm hearth, cold ale, and a soft bed for the night.", tick_id=5000,
    )

    assert told == []
    assert await _heard_edges() == []


@pytest.mark.asyncio
@pytest.mark.integration
async def test_second_telling_by_same_npc_updates_the_edge(stack) -> None:
    """The same NPC telling again leaves one edge, stamped with the later tick."""
    drv, recorder = stack
    account, _ = await _own_account(drv, "captain_sorn")

    await recorder.record(npc_id="captain_sorn", player_id=_PLAYER, reply=account, tick_id=5000)
    await recorder.record(npc_id="captain_sorn", player_id=_PLAYER, reply=f"As I said: {account}", tick_id=5009)

    edges = await _heard_edges()
    assert len(edges) == 1, edges
    assert edges[0]["told_at_tick"] == 5009


@pytest.mark.asyncio
@pytest.mark.integration
async def test_another_npc_adds_a_second_edge_with_its_own_account(stack) -> None:
    """When mira_innkeeper also retells the war, the player has a second edge carrying her account and level."""
    drv, recorder = stack
    sorn_account, _ = await _own_account(drv, "captain_sorn")
    mira_account, mira_level = await _own_account(drv, "mira_innkeeper")

    await recorder.record(npc_id="captain_sorn", player_id=_PLAYER, reply=sorn_account, tick_id=5000)
    await recorder.record(npc_id="mira_innkeeper", player_id=_PLAYER, reply=mira_account, tick_id=5001)

    by_teller = {e["source_character_id"]: e for e in await _heard_edges()}
    assert sorted(by_teller) == ["captain_sorn", "mira_innkeeper"]
    assert by_teller["mira_innkeeper"]["account"] == mira_account
    assert by_teller["mira_innkeeper"]["distortion_level"] == mira_level
    assert by_teller["captain_sorn"]["account"] == sorn_account
