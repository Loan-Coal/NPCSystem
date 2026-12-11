"""
Layer: graph
Purpose: Integration tests for Neo4jPlayerActionRepository.move_player against
         a real Neo4j instance. Covers first move, second move, same-location no-op,
         and rejection for unknown player, NPC-as-player and unknown location.
Does NOT: test HTTP routing or ActionService idempotency.

Dependencies injected: eval-stack Neo4j via NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD.
"""

from __future__ import annotations

import os
from uuid import uuid4

import pytest
import pytest_asyncio
from neo4j import AsyncDriver, AsyncGraphDatabase

from npc_engine.config import Settings
from npc_engine.graph.infra.db import GraphDB
from npc_engine.graph.repositories.player_action_repository import Neo4jPlayerActionRepository
from npc_engine.utils.errors import NodeNotFoundError


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_repo() -> Neo4jPlayerActionRepository:
    uri = os.getenv("NEO4J_URI")
    user = os.getenv("NEO4J_USER")
    password = os.getenv("NEO4J_PASSWORD")
    if not uri or not user or not password:
        pytest.skip("NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD required for integration tests")
    settings = Settings(
        API_KEY_SECRET="local_dev_secret_change_this_2026",
        NEO4J_URI=uri,
        NEO4J_USER=user,
        NEO4J_PASSWORD=password,
    )
    return Neo4jPlayerActionRepository(graph_db=GraphDB(settings))


def _creds() -> tuple[str, str, str] | None:
    uri = os.getenv("NEO4J_URI", "")
    user = os.getenv("NEO4J_USER", "")
    password = os.getenv("NEO4J_PASSWORD", "")
    return (uri, user, password) if uri and user and password else None


@pytest_asyncio.fixture
async def driver_and_cleanup():
    """Yield a Neo4j driver; teardown removes test nodes by id prefix."""
    creds = _creds()
    if creds is None:
        pytest.skip("NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD required for integration tests")
    uri, user, password = creds
    drv = AsyncGraphDatabase.driver(uri, auth=(user, password))
    created_ids: list[str] = []
    yield drv, created_ids
    async with drv.session() as s:
        await s.run(
            "MATCH (n) WHERE n.id IN $ids DETACH DELETE n",
            ids=created_ids,
        )
    await drv.close()


async def _seed_player(session, player_id: str) -> None:
    await session.run(
        "CREATE (:Character {id: $id, is_active: true, is_player: true})",
        id=player_id,
    )


async def _seed_npc(session, npc_id: str) -> None:
    await session.run(
        "CREATE (:Character {id: $id, is_active: true, is_player: false})",
        id=npc_id,
    )


async def _seed_location(session, loc_id: str) -> None:
    await session.run(
        "CREATE (:Location {id: $id})",
        id=loc_id,
    )


async def _get_located_at(session, player_id: str) -> str | None:
    result = await session.run(
        "MATCH (:Character {id: $pid})-[:LOCATED_AT]->(loc) RETURN loc.id AS lid",
        pid=player_id,
    )
    record = await result.single()
    return record["lid"] if record else None


async def _count_was_at(session, player_id: str) -> int:
    result = await session.run(
        "MATCH (:Character {id: $pid})-[e:WAS_AT]->() RETURN count(e) AS cnt",
        pid=player_id,
    )
    record = await result.single()
    return int(record["cnt"]) if record else 0


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.integration
async def test_first_move_creates_located_at(driver_and_cleanup) -> None:
    """First move: creates a LOCATED_AT edge; no WAS_AT edge."""
    drv, ids = driver_and_cleanup
    pid = f"mv-player-{uuid4().hex[:8]}"
    lid = f"mv-loc-{uuid4().hex[:8]}"
    ids.extend([pid, lid])

    async with drv.session() as s:
        await _seed_player(s, pid)
        await _seed_location(s, lid)

    repo = _make_repo()
    await repo.move_player(player_id=pid, location_id=lid, tick_id=1)

    async with drv.session() as s:
        assert await _get_located_at(s, pid) == lid
        assert await _count_was_at(s, pid) == 0


@pytest.mark.asyncio
@pytest.mark.integration
async def test_second_move_archives_first_stay(driver_and_cleanup) -> None:
    """Second move: archives old stay as WAS_AT; updates LOCATED_AT."""
    drv, ids = driver_and_cleanup
    pid = f"mv-player-{uuid4().hex[:8]}"
    lid1 = f"mv-loc-{uuid4().hex[:8]}"
    lid2 = f"mv-loc-{uuid4().hex[:8]}"
    ids.extend([pid, lid1, lid2])

    async with drv.session() as s:
        await _seed_player(s, pid)
        await _seed_location(s, lid1)
        await _seed_location(s, lid2)

    repo = _make_repo()
    await repo.move_player(player_id=pid, location_id=lid1, tick_id=5)
    await repo.move_player(player_id=pid, location_id=lid2, tick_id=10)

    async with drv.session() as s:
        assert await _get_located_at(s, pid) == lid2
        assert await _count_was_at(s, pid) == 1
        result = await s.run(
            "MATCH (:Character {id: $pid})-[e:LOCATED_AT]->() RETURN count(e) AS cnt",
            pid=pid,
        )
        assert (await result.single())["cnt"] == 1


@pytest.mark.asyncio
@pytest.mark.integration
async def test_move_to_same_location_is_no_op(driver_and_cleanup) -> None:
    """Moving to the current location writes nothing extra."""
    drv, ids = driver_and_cleanup
    pid = f"mv-player-{uuid4().hex[:8]}"
    lid = f"mv-loc-{uuid4().hex[:8]}"
    ids.extend([pid, lid])

    async with drv.session() as s:
        await _seed_player(s, pid)
        await _seed_location(s, lid)

    repo = _make_repo()
    await repo.move_player(player_id=pid, location_id=lid, tick_id=1)
    await repo.move_player(player_id=pid, location_id=lid, tick_id=2)

    async with drv.session() as s:
        assert await _get_located_at(s, pid) == lid
        assert await _count_was_at(s, pid) == 0


@pytest.mark.asyncio
@pytest.mark.integration
async def test_unknown_player_raises(driver_and_cleanup) -> None:
    """Unknown player_id raises NodeNotFoundError."""
    drv, ids = driver_and_cleanup
    lid = f"mv-loc-{uuid4().hex[:8]}"
    ids.append(lid)

    async with drv.session() as s:
        await _seed_location(s, lid)

    repo = _make_repo()
    with pytest.raises(NodeNotFoundError) as exc_info:
        await repo.move_player(player_id="no-such-player", location_id=lid, tick_id=1)
    assert exc_info.value.node_id == "no-such-player"


@pytest.mark.asyncio
@pytest.mark.integration
async def test_npc_as_player_raises(driver_and_cleanup) -> None:
    """An NPC used as player_id raises NodeNotFoundError (is_player=false)."""
    drv, ids = driver_and_cleanup
    npc_id = f"mv-npc-{uuid4().hex[:8]}"
    lid = f"mv-loc-{uuid4().hex[:8]}"
    ids.extend([npc_id, lid])

    async with drv.session() as s:
        await _seed_npc(s, npc_id)
        await _seed_location(s, lid)

    repo = _make_repo()
    with pytest.raises(NodeNotFoundError) as exc_info:
        await repo.move_player(player_id=npc_id, location_id=lid, tick_id=1)
    assert exc_info.value.node_id == npc_id


@pytest.mark.asyncio
@pytest.mark.integration
async def test_unknown_location_raises(driver_and_cleanup) -> None:
    """Unknown location_id raises NodeNotFoundError."""
    drv, ids = driver_and_cleanup
    pid = f"mv-player-{uuid4().hex[:8]}"
    ids.append(pid)

    async with drv.session() as s:
        await _seed_player(s, pid)

    repo = _make_repo()
    with pytest.raises(NodeNotFoundError) as exc_info:
        await repo.move_player(player_id=pid, location_id="no-such-loc", tick_id=1)
    assert exc_info.value.node_id == "no-such-loc"
