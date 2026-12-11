"""
test_quest_objective_integration.py — Live-Neo4j tests for find_unmet_objectives (DEC-384).

Each objective type is checked met and unmet, plus the tick/time edge cases: a visit that
ended before accepting, a visit that ended after, a talk before accepting, and a
``last_updated_at`` stored as a string. Each test seeds uniquely-id'd rows; the
``neo4j_rollback`` fixture removes them.

Does NOT: test the engine that will call the query.

Dependencies injected: eval-stack Neo4j via the ``neo4j_rollback`` fixture.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from neo4j import AsyncDriver

from npc_engine.graph.quest.quest_objective_queries import ObjectiveCheck, find_unmet_objectives

_ACCEPTED_TICK = 100
_ACCEPTED_AT = 1_000


class _Ids:
    """Unique ids for one test's nodes."""

    def __init__(self) -> None:
        tag = uuid4().hex[:8]
        self.quest = f"q-{tag}"
        self.player = f"player-{tag}"
        self.npc = f"npc-{tag}"
        self.item = f"item-{tag}"
        self.loc = f"loc-{tag}"


async def _seed_base(driver: AsyncDriver, ids: _Ids, *, npc_active: bool = True) -> None:
    async with driver.session() as session:
        await session.run(
            """
            CREATE (:QuestState {id: $state_id, accepted_at_tick: $tick, accepted_at: $at})
            CREATE (:Character {id: $player})
            CREATE (:Character {id: $npc, is_active: $npc_active})
            CREATE (:Item {id: $item})
            CREATE (:Location {id: $loc})
            """,
            state_id=f"{ids.quest}:{ids.player}",
            tick=_ACCEPTED_TICK,
            at=_ACCEPTED_AT,
            player=ids.player,
            npc=ids.npc,
            npc_active=npc_active,
            item=ids.item,
            loc=ids.loc,
        )


async def _run(driver: AsyncDriver, query: str, **params: Any) -> None:
    async with driver.session() as session:
        await session.run(query, **params)


async def _unmet(driver: AsyncDriver, ids: _Ids, otype: str, target: str) -> list[str]:
    check = ObjectiveCheck(objective_id="obj", objective_type=otype, target_id=target)  # type: ignore[arg-type]
    async with driver.session() as session:
        return await session.execute_read(
            lambda tx: find_unmet_objectives(
                tx, quest_id=ids.quest, player_id=ids.player, objectives=[check]
            )
        )


async def test_deliver_met_and_unmet(neo4j_rollback: AsyncDriver) -> None:
    ids = _Ids()
    await _seed_base(neo4j_rollback, ids)
    assert await _unmet(neo4j_rollback, ids, "deliver", ids.item) == ["obj"]
    await _run(
        neo4j_rollback,
        "MATCH (p:Character {id: $p}), (i:Item {id: $i}) CREATE (p)-[:OWNS]->(i)",
        p=ids.player,
        i=ids.item,
    )
    assert await _unmet(neo4j_rollback, ids, "deliver", ids.item) == []


async def test_visit_met_and_unmet_by_current_location(neo4j_rollback: AsyncDriver) -> None:
    ids = _Ids()
    await _seed_base(neo4j_rollback, ids)
    assert await _unmet(neo4j_rollback, ids, "visit", ids.loc) == ["obj"]
    await _run(
        neo4j_rollback,
        "MATCH (p:Character {id: $p}), (l:Location {id: $l}) CREATE (p)-[:LOCATED_AT]->(l)",
        p=ids.player,
        l=ids.loc,
    )
    assert await _unmet(neo4j_rollback, ids, "visit", ids.loc) == []


async def test_visit_that_ended_before_accepting_is_unmet(neo4j_rollback: AsyncDriver) -> None:
    ids = _Ids()
    await _seed_base(neo4j_rollback, ids)
    await _run(
        neo4j_rollback,
        "MATCH (p:Character {id: $p}), (l:Location {id: $l}) "
        "CREATE (p)-[:WAS_AT {departed_at_tick: $t}]->(l)",
        p=ids.player,
        l=ids.loc,
        t=_ACCEPTED_TICK - 1,
    )
    assert await _unmet(neo4j_rollback, ids, "visit", ids.loc) == ["obj"]


async def test_visit_that_ended_after_accepting_is_met(neo4j_rollback: AsyncDriver) -> None:
    ids = _Ids()
    await _seed_base(neo4j_rollback, ids)
    await _run(
        neo4j_rollback,
        "MATCH (p:Character {id: $p}), (l:Location {id: $l}) "
        "CREATE (p)-[:WAS_AT {departed_at_tick: $t}]->(l)",
        p=ids.player,
        l=ids.loc,
        t=_ACCEPTED_TICK + 1,
    )
    assert await _unmet(neo4j_rollback, ids, "visit", ids.loc) == []


async def _relate(driver: AsyncDriver, ids: _Ids, updated: Any) -> None:
    await _run(
        driver,
        "MATCH (n:Character {id: $n}), (p:Character {id: $p}) "
        "CREATE (n)-[:RELATES_TO {last_updated_at: $u}]->(p)",
        n=ids.npc,
        p=ids.player,
        u=updated,
    )


async def test_talk_unmet_without_relationship(neo4j_rollback: AsyncDriver) -> None:
    ids = _Ids()
    await _seed_base(neo4j_rollback, ids)
    assert await _unmet(neo4j_rollback, ids, "talk", ids.npc) == ["obj"]


async def test_talk_after_accepting_is_met(neo4j_rollback: AsyncDriver) -> None:
    ids = _Ids()
    await _seed_base(neo4j_rollback, ids)
    await _relate(neo4j_rollback, ids, _ACCEPTED_AT + 1)
    assert await _unmet(neo4j_rollback, ids, "talk", ids.npc) == []


async def test_talk_before_accepting_is_unmet(neo4j_rollback: AsyncDriver) -> None:
    ids = _Ids()
    await _seed_base(neo4j_rollback, ids)
    await _relate(neo4j_rollback, ids, _ACCEPTED_AT - 1)
    assert await _unmet(neo4j_rollback, ids, "talk", ids.npc) == ["obj"]


async def test_talk_with_string_last_updated_at_is_unmet(neo4j_rollback: AsyncDriver) -> None:
    ids = _Ids()
    await _seed_base(neo4j_rollback, ids)
    await _relate(neo4j_rollback, ids, str(_ACCEPTED_AT + 1))
    assert await _unmet(neo4j_rollback, ids, "talk", ids.npc) == ["obj"]


async def test_kill_unmet_while_target_active(neo4j_rollback: AsyncDriver) -> None:
    ids = _Ids()
    await _seed_base(neo4j_rollback, ids, npc_active=True)
    assert await _unmet(neo4j_rollback, ids, "kill", ids.npc) == ["obj"]


async def test_kill_met_when_target_inactive(neo4j_rollback: AsyncDriver) -> None:
    ids = _Ids()
    await _seed_base(neo4j_rollback, ids, npc_active=False)
    assert await _unmet(neo4j_rollback, ids, "kill", ids.npc) == []


async def test_missing_quest_state_is_unmet(neo4j_rollback: AsyncDriver) -> None:
    ids = _Ids()
    assert await _unmet(neo4j_rollback, ids, "deliver", ids.item) == ["obj"]
