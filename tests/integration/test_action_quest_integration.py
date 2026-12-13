"""
Layer: engines
Purpose: Integration tests for the accept_quest and complete_quest actions against a real Neo4j,
         through the wired ActionService: accept, complete with an unmet objective (409 envelope, ids
         in details), complete, and complete again with a new action id (nothing is paid twice).
Does NOT: test HTTP routing or idempotency replay of one action id.

Dependencies injected: eval-stack Neo4j via NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from neo4j import AsyncDriver

from npc_engine.api.dependencies_engines.action import get_action_service
from npc_engine.api.errors.exception_handlers import _action_rejected_handler
from npc_engine.engines.action.action_service import ActionService
from npc_engine.engines.action.models import (
    AcceptQuestAction,
    ActionRequest,
    CompleteQuestAction,
)
from npc_engine.engines.quest.models import (
    QuestObjectiveInput,
    QuestRewardCurrency,
    QuestStateRecord,
    QuestStatus,
)
from npc_engine.graph.quest.quest_writer import upsert_quest_state
from npc_engine.utils.errors import ActionRejectedError

_REWARD = 10


class _Ids:
    """Unique ids for one test's nodes."""

    def __init__(self) -> None:
        tag = uuid4().hex[:8]
        self.quest = f"aq-quest-{tag}"
        self.player = f"aq-player-{tag}"
        self.loc = f"aq-loc-{tag}"


async def _run(driver: AsyncDriver, query: str, **params: Any) -> list[dict[str, Any]]:
    async with driver.session() as session:
        result = await session.run(query, **params)
        return [dict(r) async for r in result]


async def _seed_offered_quest(driver: AsyncDriver, ids: _Ids) -> None:
    """Seed an active player, a location and an offered quest with one unmet visit objective."""
    await _run(
        driver,
        "CREATE (:Character {id: $p, is_active: true, is_player: true, currency_balance: 0}),"
        " (:Location {id: $l}), (:Quest {id: $q, status: 'offered'})",
        p=ids.player,
        l=ids.loc,
        q=ids.quest,
    )
    state = QuestStateRecord(
        quest_id=ids.quest,
        player_id=ids.player,
        title="Visit the harbour",
        status=QuestStatus.OFFERED,
        objectives=[
            QuestObjectiveInput(
                objective_id="o-visit", target_count=1, objective_type="visit", target_id=ids.loc
            )
        ],
        objective_progress={"o-visit": 0},
        item_rewards=[],
        currency_reward=QuestRewardCurrency(amount=_REWARD),
    )
    async with driver.session() as session:
        await upsert_quest_state(
            session=session,
            quest_id=ids.quest,
            player_id=ids.player,
            state_payload=state.model_dump(mode="python"),
        )


async def _visit(driver: AsyncDriver, ids: _Ids) -> None:
    await _run(
        driver,
        "MATCH (c:Character {id: $p}), (l:Location {id: $l}) CREATE (c)-[:LOCATED_AT {arrived_at_tick: 1}]->(l)",
        p=ids.player,
        l=ids.loc,
    )


async def _balance(driver: AsyncDriver, ids: _Ids) -> int:
    rows = await _run(
        driver, "MATCH (c:Character {id: $p}) RETURN c.currency_balance AS b", p=ids.player
    )
    return int(rows[0]["b"])


@pytest_asyncio.fixture
async def service() -> AsyncIterator[ActionService]:
    get_action_service.cache_clear()
    try:
        yield get_action_service()
    finally:
        get_action_service.cache_clear()


def _request(ids: _Ids, action: AcceptQuestAction | CompleteQuestAction) -> ActionRequest:
    return ActionRequest(action_id=uuid4(), player_id=ids.player, action=action)


@pytest.mark.asyncio
@pytest.mark.integration
async def test_accept_quest_returns_accepted_quest(
    neo4j_rollback: AsyncDriver, service: ActionService
) -> None:
    """Accepting an offered quest returns it accepted, with its objective and no next quests."""
    ids = _Ids()
    await _seed_offered_quest(neo4j_rollback, ids)

    result = await service.execute(_request(ids, AcceptQuestAction(quest_id=ids.quest)))

    assert result.type == "accept_quest"
    assert result.quest is not None
    assert result.quest.quest_id == ids.quest
    assert result.quest.status == QuestStatus.ACCEPTED
    assert [o.objective_id for o in result.quest.objectives] == ["o-visit"]
    assert result.next_quest_ids == []


@pytest.mark.asyncio
@pytest.mark.integration
async def test_accept_quest_unknown_player_is_rejected(
    neo4j_rollback: AsyncDriver, service: ActionService
) -> None:
    """A player that does not exist is rejected as NOT_FOUND."""
    ids = _Ids()
    await _seed_offered_quest(neo4j_rollback, ids)
    request = ActionRequest(
        action_id=uuid4(), player_id=f"no-such-player-{ids.player}", action=AcceptQuestAction(quest_id=ids.quest)
    )

    with pytest.raises(ActionRejectedError) as exc:
        await service.execute(request)
    assert exc.value.code == "NOT_FOUND"


@pytest.mark.asyncio
@pytest.mark.integration
async def test_complete_quest_with_unmet_objective_is_409_with_ids(
    neo4j_rollback: AsyncDriver, service: ActionService
) -> None:
    """An unmet objective rejects with its id in `details`, maps to 409, and pays nothing."""
    ids = _Ids()
    await _seed_offered_quest(neo4j_rollback, ids)
    await service.execute(_request(ids, AcceptQuestAction(quest_id=ids.quest)))

    with pytest.raises(ActionRejectedError) as exc:
        await service.execute(_request(ids, CompleteQuestAction(quest_id=ids.quest)))

    assert exc.value.code == "QUEST_OBJECTIVES_UNMET"
    assert tuple(exc.value.details) == ("o-visit",)
    response = await _action_rejected_handler(None, exc.value)  # type: ignore[arg-type]
    assert response.status_code == 409
    body = json.loads(response.body)
    assert [d["reason"] for d in body["error"]["details"]] == ["o-visit"]
    assert await _balance(neo4j_rollback, ids) == 0


@pytest.mark.asyncio
@pytest.mark.integration
async def test_complete_quest_pays_and_returns_completed_quest(
    neo4j_rollback: AsyncDriver, service: ActionService
) -> None:
    """With the objective met the quest completes, the reward is paid, next_quest_ids is a list."""
    ids = _Ids()
    await _seed_offered_quest(neo4j_rollback, ids)
    await service.execute(_request(ids, AcceptQuestAction(quest_id=ids.quest)))
    await _visit(neo4j_rollback, ids)

    result = await service.execute(_request(ids, CompleteQuestAction(quest_id=ids.quest)))

    assert result.type == "complete_quest"
    assert result.quest is not None
    assert result.quest.status == QuestStatus.COMPLETED
    assert result.next_quest_ids == []
    assert await _balance(neo4j_rollback, ids) == _REWARD


@pytest.mark.asyncio
@pytest.mark.integration
async def test_complete_quest_again_returns_completed_and_pays_once(
    neo4j_rollback: AsyncDriver, service: ActionService
) -> None:
    """A second complete_quest with a new action id returns the completed quest and pays nothing more."""
    ids = _Ids()
    await _seed_offered_quest(neo4j_rollback, ids)
    await service.execute(_request(ids, AcceptQuestAction(quest_id=ids.quest)))
    await _visit(neo4j_rollback, ids)
    first = await service.execute(_request(ids, CompleteQuestAction(quest_id=ids.quest)))

    second = await service.execute(_request(ids, CompleteQuestAction(quest_id=ids.quest)))

    assert first.action_id != second.action_id
    assert isinstance(second.action_id, UUID)
    assert second.quest is not None
    assert second.quest.status == QuestStatus.COMPLETED
    assert await _balance(neo4j_rollback, ids) == _REWARD
