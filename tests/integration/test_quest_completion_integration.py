"""
test_quest_completion_integration.py - Live-Neo4j tests for Neo4jQuestCompletionRepository (DEC-384).

One transaction completes a quest: delivery works when ``system`` pays, a payer short of money
raises CurrencyInsufficientFundsError and changes nothing, unmet objectives change nothing, a
second call pays nothing, and two calls at once (asyncio.gather) pay once. Each test seeds
uniquely-id'd rows; the ``neo4j_rollback`` fixture removes every node it created.

Does NOT: test the engine or HTTP route that will call the repository.

Dependencies injected: eval-stack Neo4j via NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD env vars.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from typing import Any
from uuid import uuid4

import pytest
import pytest_asyncio
from neo4j import AsyncDriver
from pydantic import BaseModel

from npc_engine.config import Settings
from npc_engine.graph.infra.db import GraphDB
from npc_engine.graph.quest.quest_completion_writer import QuestCompletionWrite, QuestItemGrant
from npc_engine.graph.quest.quest_objective_queries import ObjectiveCheck
from npc_engine.graph.repositories.quest_completion_repository import Neo4jQuestCompletionRepository
from npc_engine.utils.errors import CurrencyInsufficientFundsError, QuestTransitionError

_CURRENCY = 25


class _Event(BaseModel):
    """Minimal Pydantic model satisfying the quest lifecycle event protocol."""

    id: str
    producer: str = "test"
    origin_engine: str = "test"
    schema_version: str = "v1"
    provenance: dict[str, Any] = {}
    event_type: str = "quest_completed"
    summary: str = "test"
    severity: int = 10
    location_id: str = "test"
    occurred_at: str = "2026-01-01T00:00:00+00:00"
    tick_id: int = 1
    is_public: bool = True
    last_graph_updated_at: str = "2026-01-01T00:00:00+00:00"


class _Ids:
    """Unique ids for one test's nodes."""

    def __init__(self) -> None:
        tag = uuid4().hex[:8]
        self.quest = f"q-{tag}"
        self.player = f"player-{tag}"
        self.giver = f"giver-{tag}"
        self.payer = f"payer-{tag}"
        self.ledger = f"ledger-{tag}"
        self.reward_item = f"sword-{tag}"
        self.loc = f"loc-{tag}"
        self.event = f"{self.quest}:{self.player}:completed"


def _event(ids: _Ids) -> _Event:
    return _Event(
        id=ids.event,
        provenance={
            "request_id": "req-1",
            "idempotency_key": "idem-1",
            "idempotency_request_hash": "hash-1",
            "actor_id": ids.player,
            "reason": "integration test",
        },
    )


def _write(ids: _Ids, *, source: str = "system", with_visit: bool = False, items: bool = True) -> QuestCompletionWrite:
    objectives = [ObjectiveCheck(objective_id="o-del", objective_type="deliver", target_id=ids.ledger)]
    if with_visit:
        objectives.append(ObjectiveCheck(objective_id="o-visit", objective_type="visit", target_id=ids.loc))
    return QuestCompletionWrite(
        quest_id=ids.quest,
        player_id=ids.player,
        objectives=tuple(objectives),
        deliver_to_id=ids.giver,
        item_rewards=(QuestItemGrant(item_id=ids.reward_item, quantity=1),) if items else (),
        currency_amount=_CURRENCY,
        reward_source_id=source,
        faction_id=None,
        reputation_delta=0,
        chosen_choice_id="choice-a",
    )


@pytest_asyncio.fixture
async def repo(neo4j_rollback: AsyncDriver) -> AsyncIterator[Neo4jQuestCompletionRepository]:
    settings = Settings(
        API_KEY_SECRET="local_dev_secret_change_this_2026",
        NEO4J_URI=os.environ["NEO4J_URI"],
        NEO4J_USER=os.environ["NEO4J_USER"],
        NEO4J_PASSWORD=os.environ["NEO4J_PASSWORD"],
    )
    graph_db = GraphDB(settings)
    try:
        yield Neo4jQuestCompletionRepository(graph_db, settings)
    finally:
        await graph_db.close()


async def _run(driver: AsyncDriver, query: str, **params: Any) -> list[dict[str, Any]]:
    async with driver.session() as session:
        result = await session.run(query, **params)
        return [dict(r) async for r in result]


async def _seed(driver: AsyncDriver, ids: _Ids, *, payer_balance: int = 100) -> None:
    await _run(
        driver,
        """
        CREATE (:Quest {id: $quest, status: 'accepted'})
        CREATE (:QuestState {id: $state_id, quest_id: $quest, player_id: $player, status: 'accepted',
                             rewards_applied: false, accepted_at_tick: 0, accepted_at: datetime()})
        CREATE (p:Character {id: $player, currency_balance: 0, is_active: true})
        CREATE (:Character {id: $giver, currency_balance: 0, is_active: true})
        CREATE (:Character {id: $payer, currency_balance: $payer_balance, is_active: true})
        CREATE (l:Item {id: $ledger, name: $ledger})
        CREATE (p)-[:OWNS]->(l)
        CREATE (:Location {id: $loc})
        """,
        quest=ids.quest,
        state_id=f"{ids.quest}:{ids.player}",
        player=ids.player,
        giver=ids.giver,
        payer=ids.payer,
        payer_balance=payer_balance,
        ledger=ids.ledger,
        loc=ids.loc,
    )


async def _snapshot(driver: AsyncDriver, ids: _Ids) -> dict[str, Any]:
    rows = await _run(
        driver,
        """
        MATCH (s:QuestState {id: $state_id})
        MATCH (q:Quest {id: $quest})
        MATCH (p:Character {id: $player})
        MATCH (g:Character {id: $giver})
        MATCH (y:Character {id: $payer})
        RETURN s.status AS state_status, coalesce(s.rewards_applied, false) AS rewards_applied,
               s.chosen_choice_id AS choice, q.status AS quest_status,
               coalesce(p.currency_balance, 0) AS player_balance,
               coalesce(y.currency_balance, 0) AS payer_balance,
               EXISTS { (p)-[:OWNS]->(:Item {id: $ledger}) } AS player_has_ledger,
               EXISTS { (g)-[:OWNS]->(:Item {id: $ledger}) } AS giver_has_ledger,
               COUNT { (p)-[:OWNS]->(:Item {name: $reward_item}) } AS player_rewards,
               COUNT { (:Character)-[:TRANSFERRED_TO]->(p) } AS currency_edges,
               COUNT { (:Event {id: $event}) } AS events
        """,
        state_id=f"{ids.quest}:{ids.player}",
        quest=ids.quest,
        player=ids.player,
        giver=ids.giver,
        payer=ids.payer,
        ledger=ids.ledger,
        reward_item=ids.reward_item,
        event=ids.event,
    )
    return rows[0]


async def test_system_pays_and_delivery_still_happens(
    neo4j_rollback: AsyncDriver, repo: Neo4jQuestCompletionRepository
) -> None:
    ids = _Ids()
    await _seed(neo4j_rollback, ids)
    outcome = await repo.complete(_write(ids), _event(ids))
    assert outcome.already_completed is False
    assert outcome.chosen_choice_id == "choice-a"
    snap = await _snapshot(neo4j_rollback, ids)
    assert snap["state_status"] == "completed"
    assert snap["rewards_applied"] is True
    assert snap["choice"] == "choice-a"
    assert snap["quest_status"] == "completed"
    assert snap["player_has_ledger"] is False
    assert snap["giver_has_ledger"] is True
    assert snap["player_rewards"] == 1
    assert snap["player_balance"] == _CURRENCY
    assert snap["events"] == 1


async def test_payer_short_of_money_changes_nothing(
    neo4j_rollback: AsyncDriver, repo: Neo4jQuestCompletionRepository
) -> None:
    ids = _Ids()
    await _seed(neo4j_rollback, ids, payer_balance=_CURRENCY - 1)
    before = await _snapshot(neo4j_rollback, ids)
    with pytest.raises(CurrencyInsufficientFundsError):
        await repo.complete(_write(ids, source=ids.payer, items=False), _event(ids))
    after = await _snapshot(neo4j_rollback, ids)
    assert after == before
    assert after["state_status"] == "accepted"
    assert after["player_has_ledger"] is True
    assert after["events"] == 0


async def test_unmet_objectives_change_nothing(
    neo4j_rollback: AsyncDriver, repo: Neo4jQuestCompletionRepository
) -> None:
    ids = _Ids()
    await _seed(neo4j_rollback, ids)
    before = await _snapshot(neo4j_rollback, ids)
    with pytest.raises(QuestTransitionError) as exc:
        await repo.complete(_write(ids, with_visit=True), _event(ids))
    assert exc.value.code == "QUEST_OBJECTIVES_UNMET"
    assert exc.value.unmet_objective_ids == ("o-visit",)
    assert await _snapshot(neo4j_rollback, ids) == before


async def test_second_call_pays_nothing(
    neo4j_rollback: AsyncDriver, repo: Neo4jQuestCompletionRepository
) -> None:
    ids = _Ids()
    await _seed(neo4j_rollback, ids)
    first = await repo.complete(_write(ids), _event(ids))
    after_first = await _snapshot(neo4j_rollback, ids)
    second = await repo.complete(_write(ids), _event(ids))
    assert first.already_completed is False
    assert second.already_completed is True
    assert second.chosen_choice_id == "choice-a"
    after_second = await _snapshot(neo4j_rollback, ids)
    assert after_second == after_first
    assert after_second["player_balance"] == _CURRENCY
    assert after_second["currency_edges"] == 1
    assert after_second["player_rewards"] == 1


async def test_two_calls_at_once_pay_once(
    neo4j_rollback: AsyncDriver, repo: Neo4jQuestCompletionRepository
) -> None:
    ids = _Ids()
    await _seed(neo4j_rollback, ids)
    outcomes = await asyncio.gather(
        repo.complete(_write(ids), _event(ids)),
        repo.complete(_write(ids), _event(ids)),
    )
    assert sorted(o.already_completed for o in outcomes) == [False, True]
    snap = await _snapshot(neo4j_rollback, ids)
    assert snap["state_status"] == "completed"
    assert snap["player_balance"] == _CURRENCY
    assert snap["currency_edges"] == 1
    assert snap["player_rewards"] == 1
    assert snap["giver_has_ledger"] is True


# --- QuestCompletionService end to end (T45.6b) --------------------------------------------------

import json  # noqa: E402

from npc_engine.api.dependencies import get_type_registry  # noqa: E402
from npc_engine.engines.quest.models import (  # noqa: E402
    QuestChoice,
    QuestObjectiveInput,
    QuestStateRecord,
    QuestStatus,
    QuestTransitionMeta,
)
from npc_engine.engines.quest.quest_chain_offer_adapter import QuestChainOfferAdapter  # noqa: E402
from npc_engine.engines.quest.quest_chain_resolver import QuestChainResolver  # noqa: E402
from npc_engine.engines.quest.quest_completion_service import QuestCompletionService  # noqa: E402
from npc_engine.engines.quest.quest_engine_helpers import build_lifecycle_event  # noqa: E402
from npc_engine.engines.quest.quest_offer_service import QuestOfferService  # noqa: E402
from npc_engine.graph.repositories.quest_repository import (  # noqa: E402
    Neo4jQuestChainRepository,
    Neo4jQuestLifecycleRepository,
    Neo4jQuestOfferRepository,
)
from npc_engine.scheduler.game_clock import GameClock  # noqa: E402


def _meta(tag: str) -> QuestTransitionMeta:
    return QuestTransitionMeta(
        request_id=f"req-{tag}",
        actor_id="player",
        reason="integration test",
        idempotency_key=f"idem-{tag}",
        idempotency_request_hash=f"hash-{tag}",
    )


def _branch_definition(title: str) -> str:
    return json.dumps(
        {
            "title": title,
            "objectives": [{"objective_id": "o1", "target_count": 1, "objective_type": "visit", "target_id": "somewhere"}],
        }
    )


async def _seed_two_choice_quest(driver: AsyncDriver, ids: _Ids) -> tuple[str, str]:
    left, right = f"{ids.quest}-left", f"{ids.quest}-right"
    await _run(
        driver,
        """
        CREATE (a:Quest {id: $quest, status: 'accepted'})
        CREATE (l:Quest {id: $left, status: 'draft', definition: $left_def})
        CREATE (r:Quest {id: $right, status: 'draft', definition: $right_def})
        CREATE (a)-[:UNLOCKS {on_choice_id: 'left'}]->(l)
        CREATE (a)-[:UNLOCKS {on_choice_id: 'right'}]->(r)
        CREATE (p:Character {id: $player, currency_balance: 0, is_active: true})
        CREATE (:Character {id: $giver, currency_balance: 0, is_active: true})
        CREATE (i:Item {id: $ledger, name: $ledger})
        CREATE (p)-[:OWNS]->(i)
        """,
        quest=ids.quest,
        left=left,
        right=right,
        left_def=_branch_definition("Left branch"),
        right_def=_branch_definition("Right branch"),
        player=ids.player,
        giver=ids.giver,
        ledger=ids.ledger,
    )
    return left, right


async def _offered_quest_ids(driver: AsyncDriver, ids: _Ids) -> set[str]:
    rows = await _run(
        driver,
        "MATCH (s:QuestState {player_id: $player}) WHERE s.quest_id <> $quest RETURN s.quest_id AS quest_id",
        player=ids.player,
        quest=ids.quest,
    )
    return {r["quest_id"] for r in rows}


@pytest_asyncio.fixture
async def completion_service(
    neo4j_rollback: AsyncDriver,
) -> AsyncIterator[tuple[QuestCompletionService, Neo4jQuestLifecycleRepository]]:
    settings = Settings(
        API_KEY_SECRET="local_dev_secret_change_this_2026",
        NEO4J_URI=os.environ["NEO4J_URI"],
        NEO4J_USER=os.environ["NEO4J_USER"],
        NEO4J_PASSWORD=os.environ["NEO4J_PASSWORD"],
    )
    graph_db = GraphDB(settings)
    try:
        registry = get_type_registry()
        clock = GameClock("manual")
        chain_repo = Neo4jQuestChainRepository(graph_db)
        offer_service = QuestOfferService(
            settings=settings,
            registry=registry,
            quest_offer_repo=Neo4jQuestOfferRepository(graph_db),
            clock=clock,
        )
        resolver = QuestChainResolver(
            offer_service=QuestChainOfferAdapter(offer_service=offer_service, chain_repo=chain_repo),
            chain_repo=chain_repo,
        )
        lifecycle_repo = Neo4jQuestLifecycleRepository(graph_db)
        service = QuestCompletionService(
            quest_repo=lifecycle_repo,
            completion_repo=Neo4jQuestCompletionRepository(graph_db, settings),
            chain_resolver=resolver,
            registry=registry,
            clock=clock,
        )
        yield service, lifecycle_repo
    finally:
        await graph_db.close()


async def _accept_two_choice_quest(
    driver: AsyncDriver, lifecycle_repo: Neo4jQuestLifecycleRepository, ids: _Ids
) -> None:
    await _seed_two_choice_quest(driver, ids)
    state = QuestStateRecord(
        quest_id=ids.quest,
        player_id=ids.player,
        title="Fork in the road",
        status=QuestStatus.ACCEPTED,
        objectives=[
            QuestObjectiveInput(objective_id="o-del", target_count=1, objective_type="deliver", target_id=ids.ledger)
        ],
        objective_progress={"o-del": 1},
        item_rewards=[],
        choices=[QuestChoice(choice_id="left"), QuestChoice(choice_id="right")],
        deliver_to_id=ids.giver,
        accepted_at_tick=0,
    )
    event = build_lifecycle_event(
        registry=get_type_registry(),
        quest_id=ids.quest,
        player_id=ids.player,
        event_type="quest_accepted",
        summary="accepted",
        meta=_meta(f"accept-{ids.quest}"),
        tick_id=0,
    )
    await lifecycle_repo.persist_state_and_event(
        quest_id=ids.quest,
        player_id=ids.player,
        state_payload=state.model_dump(mode="python"),
        event_node=event,
    )


async def test_two_choice_quest_offers_only_the_chosen_branch(
    neo4j_rollback: AsyncDriver,
    completion_service: tuple[QuestCompletionService, Neo4jQuestLifecycleRepository],
) -> None:
    service, lifecycle_repo = completion_service
    ids = _Ids()
    await _accept_two_choice_quest(neo4j_rollback, lifecycle_repo, ids)

    result = await service.complete(
        quest_id=ids.quest, player_id=ids.player, choice_id="left", meta=_meta(f"complete-{ids.quest}")
    )

    assert result.state.status == QuestStatus.COMPLETED
    assert result.state.chosen_choice_id == "left"
    assert result.next_quest_ids == [f"{ids.quest}-left"]
    assert await _offered_quest_ids(neo4j_rollback, ids) == {f"{ids.quest}-left"}


async def test_repeat_complete_offers_again_without_paying_or_switching_branch(
    neo4j_rollback: AsyncDriver,
    completion_service: tuple[QuestCompletionService, Neo4jQuestLifecycleRepository],
) -> None:
    service, lifecycle_repo = completion_service
    ids = _Ids()
    await _accept_two_choice_quest(neo4j_rollback, lifecycle_repo, ids)
    await service.complete(quest_id=ids.quest, player_id=ids.player, choice_id="left", meta=_meta(f"c1-{ids.quest}"))
    await _run(neo4j_rollback, "MATCH (s:QuestState {id: $id}) DETACH DELETE s", id=f"{ids.quest}-left:{ids.player}")

    again = await service.complete(
        quest_id=ids.quest, player_id=ids.player, choice_id="left", meta=_meta(f"c2-{ids.quest}")
    )
    assert again.next_quest_ids == [f"{ids.quest}-left"]
    assert await _offered_quest_ids(neo4j_rollback, ids) == {f"{ids.quest}-left"}

    with pytest.raises(QuestTransitionError) as exc:
        await service.complete(
            quest_id=ids.quest, player_id=ids.player, choice_id="right", meta=_meta(f"c3-{ids.quest}")
        )
    assert exc.value.code == "QUEST_CHOICE_FINAL"
    assert await _offered_quest_ids(neo4j_rollback, ids) == {f"{ids.quest}-left"}
