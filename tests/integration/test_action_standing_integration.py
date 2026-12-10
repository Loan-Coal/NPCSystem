"""
Layer: graph
Purpose: Integration tests for Neo4jPlayerActionRepository.change_relationship and
         change_reputation against a real Neo4j instance: first contact, existing edge,
         RELATION_LIMIT_REACHED, 0-100 and plus/minus 100 bounds, unknown NPC and faction.
Does NOT: test HTTP routing or ActionService idempotency.

Dependencies injected: eval-stack Neo4j via NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD.
"""

from __future__ import annotations

import os
from uuid import uuid4

import pytest
import pytest_asyncio
from neo4j import AsyncGraphDatabase

from npc_engine.config import Settings
from npc_engine.graph.infra.db import GraphDB
from npc_engine.graph.repositories.player_action_repository import Neo4jPlayerActionRepository
from npc_engine.utils.errors import NodeNotFoundError, RelationDeltaExceededError, ReputationNotFoundError


def _creds() -> tuple[str, str, str] | None:
    uri = os.getenv("NEO4J_URI", "")
    user = os.getenv("NEO4J_USER", "")
    password = os.getenv("NEO4J_PASSWORD", "")
    return (uri, user, password) if uri and user and password else None


def _make_repo() -> Neo4jPlayerActionRepository:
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
    return Neo4jPlayerActionRepository(graph_db=GraphDB(settings), settings=settings)


@pytest_asyncio.fixture
async def driver_and_cleanup():
    """Yield a Neo4j driver and an id list; teardown deletes those nodes."""
    creds = _creds()
    if creds is None:
        pytest.skip("NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD required for integration tests")
    uri, user, password = creds
    drv = AsyncGraphDatabase.driver(uri, auth=(user, password))
    created_ids: list[str] = []
    yield drv, created_ids
    async with drv.session() as s:
        await s.run("MATCH (n) WHERE n.id IN $ids DETACH DELETE n", ids=created_ids)
    await drv.close()


async def _seed_pair(drv, ids: list[str]) -> tuple[str, str]:
    pid = f"st-player-{uuid4().hex[:8]}"
    nid = f"st-npc-{uuid4().hex[:8]}"
    ids.extend([pid, nid])
    async with drv.session() as s:
        await s.run("CREATE (:Character {id: $id, is_active: true, is_player: true})", id=pid)
        await s.run("CREATE (:Character {id: $id, is_active: true, is_player: false})", id=nid)
    return pid, nid


async def _seed_faction(drv, ids: list[str]) -> str:
    fid = f"st-fac-{uuid4().hex[:8]}"
    ids.append(fid)
    async with drv.session() as s:
        await s.run("CREATE (:Faction {id: $id, name: $id, is_active: true})", id=fid)
    return fid


async def _seed_edge(drv, npc_id: str, player_id: str, trust: int, fear: int, affection: int) -> None:
    async with drv.session() as s:
        await s.run(
            "MATCH (a:Character {id: $n}), (b:Character {id: $p}) "
            "CREATE (a)-[:RELATES_TO {trust: $t, fear: $f, affection: $a, "
            "interaction_count: 0, relevance_score: 0.0, delta_log: '[]'}]->(b)",
            n=npc_id, p=player_id, t=trust, f=fear, a=affection,
        )


async def _edge_count(drv, npc_id: str, player_id: str) -> int:
    async with drv.session() as s:
        result = await s.run(
            "MATCH (:Character {id: $n})-[r:RELATES_TO]->(:Character {id: $p}) RETURN count(r) AS c",
            n=npc_id, p=player_id,
        )
        return int((await result.single())["c"])


async def _seed_standing(drv, player_id: str, faction_id: str, standing: int) -> None:
    async with drv.session() as s:
        await s.run(
            "MATCH (c:Character {id: $c}), (f:Faction {id: $f}) "
            "CREATE (c)-[:HAS_REPUTATION_WITH {standing: $s}]->(f)",
            c=player_id, f=faction_id, s=standing,
        )


@pytest.mark.asyncio
@pytest.mark.integration
async def test_first_contact_creates_edge(driver_and_cleanup) -> None:
    """No NPC-to-player edge yet: it is created and carries the deltas."""
    drv, ids = driver_and_cleanup
    pid, nid = await _seed_pair(drv, ids)
    assert await _edge_count(drv, nid, pid) == 0

    values = await _make_repo().change_relationship(
        player_id=pid, npc_id=nid, deltas={"trust": 10, "fear": 0, "affection": 5},
        cause_id="action:first", tick_id=1,
    )

    assert values["trust"] == 10 and values["affection"] == 5 and values["fear"] == 0
    assert await _edge_count(drv, nid, pid) == 1


@pytest.mark.asyncio
@pytest.mark.integration
async def test_existing_edge_is_updated_not_duplicated(driver_and_cleanup) -> None:
    """An existing edge is adjusted from its current values; no second edge appears."""
    drv, ids = driver_and_cleanup
    pid, nid = await _seed_pair(drv, ids)
    await _seed_edge(drv, nid, pid, trust=20, fear=30, affection=40)

    values = await _make_repo().change_relationship(
        player_id=pid, npc_id=nid, deltas={"trust": 5, "fear": -10, "affection": 0},
        cause_id="action:existing", tick_id=2,
    )

    assert (values["trust"], values["fear"], values["affection"]) == (25, 20, 40)
    assert await _edge_count(drv, nid, pid) == 1


@pytest.mark.asyncio
@pytest.mark.integration
async def test_repeated_changes_hit_window_limit(driver_and_cleanup) -> None:
    """Repeated +15 trust changes exceed the window cap and raise RelationDeltaExceededError."""
    drv, ids = driver_and_cleanup
    pid, nid = await _seed_pair(drv, ids)
    repo = _make_repo()
    deltas = {"trust": 15, "fear": 0, "affection": 0}

    await repo.change_relationship(
        player_id=pid, npc_id=nid, deltas=deltas, cause_id="action:a", tick_id=1
    )
    await repo.change_relationship(
        player_id=pid, npc_id=nid, deltas=deltas, cause_id="action:b", tick_id=2
    )
    with pytest.raises(RelationDeltaExceededError):
        await repo.change_relationship(
            player_id=pid, npc_id=nid, deltas=deltas, cause_id="action:c", tick_id=3
        )


@pytest.mark.asyncio
@pytest.mark.integration
async def test_relationship_values_held_within_0_and_100(driver_and_cleanup) -> None:
    """Values clamp at 100 from above and at 0 from below."""
    drv, ids = driver_and_cleanup
    pid, nid = await _seed_pair(drv, ids)
    await _seed_edge(drv, nid, pid, trust=95, fear=3, affection=50)

    values = await _make_repo().change_relationship(
        player_id=pid, npc_id=nid, deltas={"trust": 10, "fear": -10, "affection": 0},
        cause_id="action:clamp", tick_id=1,
    )

    assert (values["trust"], values["fear"], values["affection"]) == (100, 0, 50)


@pytest.mark.asyncio
@pytest.mark.integration
async def test_relationship_unknown_npc_raises(driver_and_cleanup) -> None:
    """An unknown NPC raises NodeNotFoundError and creates no edge."""
    drv, ids = driver_and_cleanup
    pid, _ = await _seed_pair(drv, ids)

    with pytest.raises(NodeNotFoundError):
        await _make_repo().change_relationship(
            player_id=pid, npc_id="no-such-npc", deltas={"trust": 1, "fear": 0, "affection": 0},
            cause_id="action:ghost", tick_id=1,
        )
    assert await _edge_count(drv, "no-such-npc", pid) == 0


@pytest.mark.asyncio
@pytest.mark.integration
async def test_reputation_first_change_creates_standing(driver_and_cleanup) -> None:
    """With no edge the standing starts at 0 and the delta is applied."""
    drv, ids = driver_and_cleanup
    pid, _ = await _seed_pair(drv, ids)
    fid = await _seed_faction(drv, ids)

    standing = await _make_repo().change_reputation(player_id=pid, faction_id=fid, delta=25)

    assert standing == 25


@pytest.mark.asyncio
@pytest.mark.integration
async def test_reputation_held_within_plus_minus_100(driver_and_cleanup) -> None:
    """Standing clamps at +100 and at -100."""
    drv, ids = driver_and_cleanup
    pid, _ = await _seed_pair(drv, ids)
    fid = await _seed_faction(drv, ids)
    await _seed_standing(drv, pid, fid, 95)
    repo = _make_repo()

    assert await repo.change_reputation(player_id=pid, faction_id=fid, delta=100) == 100
    assert await repo.change_reputation(player_id=pid, faction_id=fid, delta=-100) == 0
    assert await repo.change_reputation(player_id=pid, faction_id=fid, delta=-100) == -100
    assert await repo.change_reputation(player_id=pid, faction_id=fid, delta=-5) == -100


@pytest.mark.asyncio
@pytest.mark.integration
async def test_reputation_unknown_faction_raises(driver_and_cleanup) -> None:
    """An unknown faction raises ReputationNotFoundError."""
    drv, ids = driver_and_cleanup
    pid, _ = await _seed_pair(drv, ids)

    with pytest.raises(ReputationNotFoundError):
        await _make_repo().change_reputation(player_id=pid, faction_id="no-such-faction", delta=5)


@pytest.mark.asyncio
@pytest.mark.integration
async def test_reputation_unknown_player_raises(driver_and_cleanup) -> None:
    """An unknown player raises NodeNotFoundError."""
    drv, ids = driver_and_cleanup
    fid = await _seed_faction(drv, ids)

    with pytest.raises(NodeNotFoundError):
        await _make_repo().change_reputation(player_id="no-such-player", faction_id=fid, delta=5)
