"""
Module: test_quest_reward_repository
Layer: tests/unit
Purpose: Unit tests for graph/repositories/quest_reward_repository.py — verifies
         Neo4jQuestRewardRepository delegates to quest_writer, currency_writer,
         item_writer, and event_writer correctly. Uses a fake GraphDB with mock session.
Dependencies: pytest, unittest.mock
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from npc_engine.graph.repositories.quest_reward_repository import (
    Neo4jQuestRewardRepository,
    _normalize_item_rewards,
)
from npc_engine.utils.errors import QuestTransitionError

_MOD = "npc_engine.graph.repositories.quest_reward_repository"


class _FakeGraphDB:
    def __init__(self) -> None:
        self.session = AsyncMock()

    async def connect(self) -> None:
        return None

    @asynccontextmanager
    async def get_session(self):
        yield self.session


def _fake_run_in_tx():
    async def _impl(session: Any, fn: Any) -> Any:
        fake_tx = MagicMock()
        return await fn(fake_tx)
    return _impl


# ---------------------------------------------------------------------------
# get_quest_state
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_quest_state_returns_state() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestRewardRepository(graph_db=db)  # type: ignore[arg-type]
    state = {"quest_id": "q1", "player_id": "p1", "status": "offered"}

    with patch(f"{_MOD}.get_quest_state", new=AsyncMock(return_value=state)) as mock_fn:
        result = await repo.get_quest_state(quest_id="q1", player_id="p1")

    assert result == state
    mock_fn.assert_awaited_once_with(session=db.session, quest_id="q1", player_id="p1")


@pytest.mark.asyncio
async def test_get_quest_state_returns_none_when_absent() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestRewardRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.get_quest_state", new=AsyncMock(return_value=None)):
        result = await repo.get_quest_state(quest_id="q_missing", player_id="p1")

    assert result is None


# ---------------------------------------------------------------------------
# get_character_balance
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_character_balance_returns_int() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestRewardRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.get_character_balance", new=AsyncMock(return_value=100)) as mock_fn:
        result = await repo.get_character_balance(character_id="npc1")

    assert result == 100
    mock_fn.assert_awaited_once_with(db.session, character_id="npc1")


@pytest.mark.asyncio
async def test_get_character_balance_returns_none_when_absent() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestRewardRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.get_character_balance", new=AsyncMock(return_value=None)):
        result = await repo.get_character_balance(character_id="unknown")

    assert result is None


# ---------------------------------------------------------------------------
# emit_lifecycle_event
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_emit_lifecycle_event_runs_in_tx() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestRewardRepository(graph_db=db)  # type: ignore[arg-type]
    event_node = {"id": "evt1", "type": "quest_started"}
    tx_calls: list[int] = [0]

    async def _fake_tx(session: Any, fn: Any) -> None:
        tx_calls[0] += 1
        await fn(MagicMock())

    with (
        patch(f"{_MOD}.run_in_tx", side_effect=_fake_tx),
        patch(f"{_MOD}.upsert_quest_lifecycle_event", new=AsyncMock()) as mock_upsert,
    ):
        await repo.emit_lifecycle_event(event_node=event_node)

    assert tx_calls[0] == 1


@pytest.mark.asyncio
async def test_emit_lifecycle_event_propagates_error() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestRewardRepository(graph_db=db)  # type: ignore[arg-type]

    async def _exploding_tx(session: Any, fn: Any) -> None:
        raise RuntimeError("tx_failed")

    with patch(f"{_MOD}.run_in_tx", side_effect=_exploding_tx):
        with pytest.raises(RuntimeError, match="tx_failed"):
            await repo.emit_lifecycle_event(event_node={})


# ---------------------------------------------------------------------------
# apply_rewards_atomic
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_apply_rewards_atomic_returns_stored_state() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestRewardRepository(graph_db=db)  # type: ignore[arg-type]
    stored = {"quest_id": "q1", "status": "completed"}
    settings = MagicMock()

    async def _fake_tx(session: Any, fn: Any) -> Any:
        fake_tx = MagicMock()
        return await fn(fake_tx)

    with (
        patch(f"{_MOD}.run_in_tx", side_effect=_fake_tx),
        patch.object(repo, "_do_reward_work", new=AsyncMock(return_value=stored)),
    ):
        result = await repo.apply_rewards_atomic(
            quest_id="q1",
            player_id="p1",
            request_id="req1",
            state_dict={"reward_source_id": "system"},
            next_state_payload={"status": "completed"},
            event_node={"id": "evt1"},
            settings=settings,
        )

    assert result == stored


@pytest.mark.asyncio
async def test_apply_rewards_atomic_propagates_quest_transition_error() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestRewardRepository(graph_db=db)  # type: ignore[arg-type]
    settings = MagicMock()

    async def _fake_tx(session: Any, fn: Any) -> Any:
        fake_tx = MagicMock()
        return await fn(fake_tx)

    async def _raise_error(*args: Any, **kwargs: Any) -> None:
        raise QuestTransitionError(code="QUEST_ITEM_NOT_POSSESSED", detail="missing item")

    with (
        patch(f"{_MOD}.run_in_tx", side_effect=_fake_tx),
        patch.object(repo, "_do_reward_work", side_effect=_raise_error),
    ):
        with pytest.raises(QuestTransitionError, match="QUEST_ITEM_NOT_POSSESSED"):
            await repo.apply_rewards_atomic(
                quest_id="q1",
                player_id="p1",
                request_id="req1",
                state_dict={"reward_source_id": "npc1"},
                next_state_payload={},
                event_node={},
                settings=settings,
            )


# ---------------------------------------------------------------------------
# _do_reward_work (via apply_rewards_atomic, full integration within test)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_do_reward_work_calls_upsert_state_and_event() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestRewardRepository(graph_db=db)  # type: ignore[arg-type]
    stored = {"quest_id": "q1", "status": "completed"}
    settings = MagicMock()
    fake_tx = MagicMock()

    with (
        patch.object(repo, "_apply_in_tx", new=AsyncMock()),
        patch(f"{_MOD}.upsert_quest_state", new=AsyncMock(return_value=stored)) as mock_upsert,
        patch(f"{_MOD}.upsert_quest_lifecycle_event", new=AsyncMock()) as mock_event,
    ):
        result = await repo._do_reward_work(
            fake_tx,
            quest_id="q1",
            player_id="p1",
            request_id="req1",
            state_dict={"reward_source_id": "system"},
            next_state_payload={"status": "completed"},
            event_node={"id": "evt1"},
            settings=settings,
        )

    assert result == stored
    mock_upsert.assert_awaited_once()
    mock_event.assert_awaited_once()


# ---------------------------------------------------------------------------
# _grant_currency_reward_in_tx (skips when currency_reward is None)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_grant_currency_reward_skips_when_none() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestRewardRepository(graph_db=db)  # type: ignore[arg-type]
    settings = MagicMock()

    with patch(f"{_MOD}.execute_currency_transfer_in_tx", new=AsyncMock()) as mock_fn:
        await repo._grant_currency_reward_in_tx(
            MagicMock(),
            settings=settings,
            reward_source_id="system",
            player_id="p1",
            currency_reward=None,
            quest_id="q1",
            request_id="req1",
        )

    mock_fn.assert_not_awaited()


@pytest.mark.asyncio
async def test_grant_currency_reward_calls_transfer_when_present() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestRewardRepository(graph_db=db)  # type: ignore[arg-type]
    settings = MagicMock()

    with patch(f"{_MOD}.execute_currency_transfer_in_tx", new=AsyncMock()) as mock_fn:
        await repo._grant_currency_reward_in_tx(
            MagicMock(),
            settings=settings,
            reward_source_id="npc1",
            player_id="p1",
            currency_reward={"amount": 50},
            quest_id="q1",
            request_id="req1",
        )

    mock_fn.assert_awaited_once()


# ---------------------------------------------------------------------------
# _collect_delivery_in_tx (skips non-deliver objectives)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_collect_delivery_skips_non_deliver_objectives() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestRewardRepository(graph_db=db)  # type: ignore[arg-type]
    objectives = [{"objective_type": "kill", "target_id": "goblin"}]

    with patch(f"{_MOD}.check_item_possession_in_tx", new=AsyncMock()) as mock_check:
        await repo._collect_delivery_in_tx(
            tx=MagicMock(),
            quest_id="q1",
            player_id="p1",
            reward_source_id="npc1",
            objectives=objectives,
            request_id="req1",
        )

    mock_check.assert_not_awaited()


@pytest.mark.asyncio
async def test_collect_delivery_raises_when_item_not_possessed() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestRewardRepository(graph_db=db)  # type: ignore[arg-type]
    objectives = [{"objective_type": "deliver", "target_id": "amulet", "target_count": 1}]

    with patch(f"{_MOD}.check_item_possession_in_tx", new=AsyncMock(return_value=False)):
        with pytest.raises(QuestTransitionError, match="QUEST_ITEM_NOT_POSSESSED"):
            await repo._collect_delivery_in_tx(
                tx=MagicMock(),
                quest_id="q1",
                player_id="p1",
                reward_source_id="npc1",
                objectives=objectives,
                request_id="req1",
            )


# ---------------------------------------------------------------------------
# _normalize_item_rewards
# ---------------------------------------------------------------------------

def test_normalize_item_rewards_merges_duplicates() -> None:
    rewards = [
        {"item_id": "sword", "quantity": 1},
        {"item_id": "sword", "quantity": 2},
        {"item_id": "shield", "quantity": 1},
    ]
    result = _normalize_item_rewards(rewards)
    result_map = {r["item_id"]: r["quantity"] for r in result}
    assert result_map["sword"] == 3
    assert result_map["shield"] == 1


def test_normalize_item_rewards_empty_input() -> None:
    assert _normalize_item_rewards([]) == []


# ---------------------------------------------------------------------------
# _apply_in_tx (non-system source triggers collect_delivery)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_apply_in_tx_with_non_system_source_calls_collect_delivery() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestRewardRepository(graph_db=db)  # type: ignore[arg-type]
    settings = MagicMock()
    state_dict = {
        "reward_source_id": "npc1",
        "objectives": [{"objective_type": "deliver", "target_id": "sword", "target_count": 1}],
        "item_rewards": [],
        "currency_reward": None,
    }

    with (
        patch.object(repo, "_collect_delivery_in_tx", new=AsyncMock()) as mock_collect,
        patch.object(repo, "_grant_item_rewards_in_tx", new=AsyncMock()),
        patch.object(repo, "_grant_currency_reward_in_tx", new=AsyncMock()),
    ):
        await repo._apply_in_tx(
            tx=MagicMock(),
            quest_id="q1",
            player_id="p1",
            request_id="req1",
            state_dict=state_dict,
            settings=settings,
        )

    mock_collect.assert_awaited_once()


@pytest.mark.asyncio
async def test_apply_in_tx_with_system_source_skips_collect_delivery() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestRewardRepository(graph_db=db)  # type: ignore[arg-type]
    settings = MagicMock()
    state_dict = {
        "reward_source_id": "system",
        "item_rewards": [],
        "currency_reward": None,
    }

    with (
        patch.object(repo, "_collect_delivery_in_tx", new=AsyncMock()) as mock_collect,
        patch.object(repo, "_grant_item_rewards_in_tx", new=AsyncMock()),
        patch.object(repo, "_grant_currency_reward_in_tx", new=AsyncMock()),
    ):
        await repo._apply_in_tx(
            tx=MagicMock(),
            quest_id="q1",
            player_id="p1",
            request_id="req1",
            state_dict=state_dict,
            settings=settings,
        )

    mock_collect.assert_not_awaited()


# ---------------------------------------------------------------------------
# _grant_item_rewards_in_tx with actual item rewards
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_grant_item_rewards_calls_transfer_for_each_item() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestRewardRepository(graph_db=db)  # type: ignore[arg-type]
    item_rewards = [
        {"item_id": "sword", "quantity": 1},
        {"item_id": "shield", "quantity": 2},
    ]

    with patch(f"{_MOD}.execute_item_transfer_in_tx", new=AsyncMock()) as mock_fn:
        await repo._grant_item_rewards_in_tx(
            MagicMock(),
            reward_source_id="npc1",
            player_id="p1",
            item_rewards=item_rewards,
            quest_id="q1",
            request_id="req1",
        )

    assert mock_fn.await_count == 2


@pytest.mark.asyncio
async def test_grant_item_rewards_skips_when_empty() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestRewardRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.execute_item_transfer_in_tx", new=AsyncMock()) as mock_fn:
        await repo._grant_item_rewards_in_tx(
            MagicMock(),
            reward_source_id="npc1",
            player_id="p1",
            item_rewards=[],
            quest_id="q1",
            request_id="req1",
        )

    mock_fn.assert_not_awaited()


# ---------------------------------------------------------------------------
# _collect_delivery_in_tx with item possessed (triggers _execute_delivery_transfer_in_tx)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_collect_delivery_transfers_when_item_possessed() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestRewardRepository(graph_db=db)  # type: ignore[arg-type]
    objectives = [
        {"objective_type": "deliver", "target_id": "amulet", "target_count": 1, "objective_id": "obj1"},
    ]

    with (
        patch(f"{_MOD}.check_item_possession_in_tx", new=AsyncMock(return_value=True)),
        patch(f"{_MOD}.execute_item_transfer_in_tx", new=AsyncMock()) as mock_transfer,
    ):
        await repo._collect_delivery_in_tx(
            tx=MagicMock(),
            quest_id="q1",
            player_id="p1",
            reward_source_id="npc1",
            objectives=objectives,
            request_id="req1",
        )

    mock_transfer.assert_awaited_once()


# ---------------------------------------------------------------------------
# _execute_delivery_transfer_in_tx happy path and error wrapping
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_execute_delivery_transfer_calls_item_transfer() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestRewardRepository(graph_db=db)  # type: ignore[arg-type]
    obj = {"target_id": "amulet", "target_count": 2, "objective_id": "obj1"}

    with patch(f"{_MOD}.execute_item_transfer_in_tx", new=AsyncMock()) as mock_fn:
        await repo._execute_delivery_transfer_in_tx(
            MagicMock(),
            player_id="p1",
            reward_source_id="npc1",
            obj=obj,
            quest_id="q1",
            request_id="req1",
        )

    mock_fn.assert_awaited_once()


@pytest.mark.asyncio
async def test_execute_delivery_transfer_wraps_generic_exception() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestRewardRepository(graph_db=db)  # type: ignore[arg-type]
    obj = {"target_id": "amulet", "target_count": 1}

    with patch(f"{_MOD}.execute_item_transfer_in_tx", new=AsyncMock(side_effect=RuntimeError("generic"))):
        with pytest.raises(QuestTransitionError, match="QUEST_DELIVER_FAILED"):
            await repo._execute_delivery_transfer_in_tx(
                MagicMock(),
                player_id="p1",
                reward_source_id="npc1",
                obj=obj,
                quest_id="q1",
                request_id="req1",
            )


@pytest.mark.asyncio
async def test_execute_delivery_transfer_reraises_quest_transition_error() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestRewardRepository(graph_db=db)  # type: ignore[arg-type]
    obj = {"target_id": "amulet", "target_count": 1}
    original = QuestTransitionError(code="QUEST_ITEM_NOT_POSSESSED", detail="missing")

    with patch(f"{_MOD}.execute_item_transfer_in_tx", new=AsyncMock(side_effect=original)):
        with pytest.raises(QuestTransitionError, match="QUEST_ITEM_NOT_POSSESSED"):
            await repo._execute_delivery_transfer_in_tx(
                MagicMock(),
                player_id="p1",
                reward_source_id="npc1",
                obj=obj,
                quest_id="q1",
                request_id="req1",
            )
