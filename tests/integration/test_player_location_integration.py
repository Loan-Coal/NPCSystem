"""
Layer: graph
Purpose: Integration test against the seeded eval-stack Neo4j: player_demo starts at loc_tavern, and the
         move action to loc_market_square leaves exactly one LOCATED_AT edge, there, stamped with the current tick.
Does NOT: test HTTP routing (the route is covered by tests/unit/api/test_action_route.py).

Dependencies injected: seeded eval-stack Neo4j via NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD.
"""

from __future__ import annotations

import os
from uuid import uuid4

import pytest
import pytest_asyncio
from neo4j import AsyncDriver, AsyncGraphDatabase

from npc_engine.config import Settings
from npc_engine.engines.action.models import MoveAction
from npc_engine.engines.action.move_handler import MoveHandler
from npc_engine.graph.infra.db import GraphDB
from npc_engine.graph.repositories.player_action_repository import Neo4jPlayerActionRepository

_PLAYER = "player_demo"
_START = "loc_tavern"
_DESTINATION = "loc_market_square"
_MOVE_TICK = 4242


class _FixedClock:
    """ClockPort stand-in holding one tick."""

    def __init__(self, tick: int) -> None:
        self._tick = tick

    @property
    def current_tick(self) -> int:
        return self._tick


def _creds() -> tuple[str, str, str]:
    uri = os.getenv("NEO4J_URI", "")
    user = os.getenv("NEO4J_USER", "")
    password = os.getenv("NEO4J_PASSWORD", "")
    if not uri or not user or not password:
        pytest.skip("NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD required for integration tests")
    return uri, user, password


async def _player_edges(drv: AsyncDriver) -> list[dict]:
    async with drv.session() as s:
        result = await s.run(
            "MATCH (:Character {id: $p})-[r:LOCATED_AT]->(l:Location)"
            " RETURN l.id AS location_id, r.arrived_at_tick AS arrived_at_tick",
            p=_PLAYER,
        )
        return [dict(r) async for r in result]


@pytest_asyncio.fixture
async def driver():
    """Yield a driver; afterwards put player_demo back at its seeded edge so the stack stays seeded."""
    uri, user, password = _creds()
    drv: AsyncDriver = AsyncGraphDatabase.driver(uri, auth=(user, password))
    before = await _player_edges(drv)
    yield drv
    async with drv.session() as s:
        await s.run("MATCH (:Character {id: $p})-[r:LOCATED_AT]->() DELETE r", p=_PLAYER)
        for edge in before:
            await s.run(
                "MATCH (c:Character {id: $p}), (l:Location {id: $l})"
                " CREATE (c)-[:LOCATED_AT {arrived_at_tick: $t}]->(l)",
                p=_PLAYER,
                l=edge["location_id"],
                t=edge["arrived_at_tick"],
            )
    await drv.close()


@pytest.mark.asyncio
@pytest.mark.integration
async def test_seeded_player_starts_at_the_tavern(driver) -> None:
    """The seeded player has exactly one LOCATED_AT edge, to loc_tavern, with an arrived_at_tick."""
    edges = await _player_edges(driver)

    assert [e["location_id"] for e in edges] == [_START]
    assert isinstance(edges[0]["arrived_at_tick"], int)


@pytest.mark.asyncio
@pytest.mark.integration
async def test_move_action_leaves_one_edge_at_the_destination_with_the_current_tick(driver) -> None:
    """move to loc_market_square replaces the start edge: one edge, there, arrived_at_tick = the clock's tick."""
    uri, user, password = _creds()
    settings = Settings(
        API_KEY_SECRET="local_dev_secret_change_this_2026",
        NEO4J_URI=uri,
        NEO4J_USER=user,
        NEO4J_PASSWORD=password,
    )
    handler = MoveHandler(
        repository=Neo4jPlayerActionRepository(graph_db=GraphDB(settings)),
        clock=_FixedClock(_MOVE_TICK),
    )

    result = await handler.handle(uuid4(), _PLAYER, MoveAction(location_id=_DESTINATION))

    assert result.type == "move"
    assert await _player_edges(driver) == [
        {"location_id": _DESTINATION, "arrived_at_tick": _MOVE_TICK}
    ]
