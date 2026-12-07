"""
Module: test_quest_repository
Layer: tests/unit
Purpose: Unit tests for graph/repositories/quest_repository.py — verifies
         Neo4jQuestLifecycleRepository, Neo4jQuestOfferRepository, and
         Neo4jQuestChainRepository delegate correctly to quest_writer,
         event_writer, and quest_chain_queries. Uses a fake GraphDB with mock session.
Dependencies: pytest, unittest.mock
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from npc_engine.graph.repositories.quest_repository import (
    Neo4jQuestChainRepository,
    Neo4jQuestLifecycleRepository,
    Neo4jQuestOfferRepository,
)
from npc_engine.utils.errors import QuestTransitionError

_MOD = "npc_engine.graph.repositories.quest_repository"


class _FakeGraphDB:
    def __init__(self) -> None:
        self.session = AsyncMock()

    async def connect(self) -> None:
        return None

    @asynccontextmanager
    async def get_session(self):
        yield self.session


def _fake_run_in_tx_passthrough():
    async def _impl(session: Any, fn: Any) -> Any:
        fake_tx = MagicMock()
        return await fn(fake_tx)
    return _impl


# ===========================================================================
# Neo4jQuestLifecycleRepository
# ===========================================================================

@pytest.mark.asyncio
async def test_lifecycle_get_quest_state_returns_state() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestLifecycleRepository(graph_db=db)  # type: ignore[arg-type]
    state = {"quest_id": "q1", "status": "in_progress"}

    with patch(f"{_MOD}.get_quest_state", new=AsyncMock(return_value=state)) as mock_fn:
        result = await repo.get_quest_state(quest_id="q1", player_id="p1")

    assert result == state
    mock_fn.assert_awaited_once_with(session=db.session, quest_id="q1", player_id="p1")


@pytest.mark.asyncio
async def test_lifecycle_get_quest_state_returns_none() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestLifecycleRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.get_quest_state", new=AsyncMock(return_value=None)):
        result = await repo.get_quest_state(quest_id="missing", player_id="p1")

    assert result is None


@pytest.mark.asyncio
async def test_lifecycle_persist_state_and_event_runs_in_tx() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestLifecycleRepository(graph_db=db)  # type: ignore[arg-type]
    stored = {"quest_id": "q1", "status": "completed"}
    tx_calls: list[int] = [0]

    async def _fake_tx(session: Any, fn: Any) -> Any:
        tx_calls[0] += 1
        return await fn(MagicMock())

    with (
        patch(f"{_MOD}.run_in_tx", side_effect=_fake_tx),
        patch(f"{_MOD}.upsert_quest_state", new=AsyncMock(return_value=stored)),
        patch(f"{_MOD}.upsert_quest_lifecycle_event", new=AsyncMock()),
    ):
        result = await repo.persist_state_and_event(
            quest_id="q1",
            player_id="p1",
            state_payload={"status": "completed"},
            event_node={"id": "e1"},
        )

    assert result == stored
    assert tx_calls[0] == 1


@pytest.mark.asyncio
async def test_lifecycle_persist_state_propagates_error() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestLifecycleRepository(graph_db=db)  # type: ignore[arg-type]

    async def _exploding_tx(session: Any, fn: Any) -> Any:
        raise RuntimeError("write_failed")

    with patch(f"{_MOD}.run_in_tx", side_effect=_exploding_tx):
        with pytest.raises(RuntimeError, match="write_failed"):
            await repo.persist_state_and_event(
                quest_id="q1", player_id="p1", state_payload={}, event_node={}
            )


@pytest.mark.asyncio
async def test_lifecycle_emit_lifecycle_event_runs_in_tx() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestLifecycleRepository(graph_db=db)  # type: ignore[arg-type]
    tx_calls: list[int] = [0]

    async def _fake_tx(session: Any, fn: Any) -> None:
        tx_calls[0] += 1
        await fn(MagicMock())

    with (
        patch(f"{_MOD}.run_in_tx", side_effect=_fake_tx),
        patch(f"{_MOD}.upsert_quest_lifecycle_event", new=AsyncMock()),
    ):
        await repo.emit_lifecycle_event(event_node={"id": "e1"})

    assert tx_calls[0] == 1


@pytest.mark.asyncio
async def test_lifecycle_emit_lifecycle_event_propagates_error() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestLifecycleRepository(graph_db=db)  # type: ignore[arg-type]

    async def _exploding_tx(session: Any, fn: Any) -> None:
        raise RuntimeError("event_write_failed")

    with patch(f"{_MOD}.run_in_tx", side_effect=_exploding_tx):
        with pytest.raises(RuntimeError, match="event_write_failed"):
            await repo.emit_lifecycle_event(event_node={})


@pytest.mark.asyncio
async def test_lifecycle_update_quest_node_status_delegates() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestLifecycleRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.update_quest_node_status", new=AsyncMock()) as mock_fn:
        await repo.update_quest_node_status(quest_id="q1", status="active")

    mock_fn.assert_awaited_once_with(session=db.session, quest_id="q1", status="active")


@pytest.mark.asyncio
async def test_lifecycle_update_quest_node_status_propagates_error() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestLifecycleRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.update_quest_node_status", new=AsyncMock(side_effect=RuntimeError("db_err"))):
        with pytest.raises(RuntimeError, match="db_err"):
            await repo.update_quest_node_status(quest_id="q1", status="bad")


@pytest.mark.asyncio
async def test_lifecycle_get_world_state_delegates() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestLifecycleRepository(graph_db=db)  # type: ignore[arg-type]
    ws = MagicMock()

    with patch(f"{_MOD}.get_world_state", new=AsyncMock(return_value=ws)) as mock_fn:
        result = await repo.get_world_state(world_id="world")

    assert result is ws
    mock_fn.assert_awaited_once_with(session=db.session, world_id="world")


@pytest.mark.asyncio
async def test_lifecycle_get_world_state_propagates_error() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestLifecycleRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.get_world_state", new=AsyncMock(side_effect=RuntimeError("missing"))):
        with pytest.raises(RuntimeError, match="missing"):
            await repo.get_world_state()


# ===========================================================================
# Neo4jQuestOfferRepository
# ===========================================================================

@pytest.mark.asyncio
async def test_offer_get_quest_returns_quest() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestOfferRepository(graph_db=db)  # type: ignore[arg-type]
    quest = {"quest_id": "q1", "title": "Gather Herbs"}

    with patch(f"{_MOD}.get_quest", new=AsyncMock(return_value=quest)) as mock_fn:
        result = await repo.get_quest(quest_id="q1")

    assert result == quest
    mock_fn.assert_awaited_once_with(db.session, "q1")


@pytest.mark.asyncio
async def test_offer_get_quest_returns_none_when_absent() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestOfferRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.get_quest", new=AsyncMock(return_value=None)):
        result = await repo.get_quest(quest_id="missing")

    assert result is None


@pytest.mark.asyncio
async def test_offer_update_quest_node_status_delegates() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestOfferRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.update_quest_node_status", new=AsyncMock()) as mock_fn:
        await repo.update_quest_node_status(quest_id="q1", status="offered")

    mock_fn.assert_awaited_once_with(session=db.session, quest_id="q1", status="offered")


@pytest.mark.asyncio
async def test_offer_update_quest_node_status_propagates_error() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestOfferRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.update_quest_node_status", new=AsyncMock(side_effect=RuntimeError("fail"))):
        with pytest.raises(RuntimeError, match="fail"):
            await repo.update_quest_node_status(quest_id="q1", status="bad")


@pytest.mark.asyncio
async def test_offer_quest_atomic_happy_path_returns_stored() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestOfferRepository(graph_db=db)  # type: ignore[arg-type]
    stored = {"quest_id": "q1", "status": "offered"}

    async def _fake_tx(session: Any, fn: Any) -> Any:
        return await fn(MagicMock())

    with (
        patch(f"{_MOD}.run_in_tx", side_effect=_fake_tx),
        patch(f"{_MOD}.create_quest_state_if_absent", new=AsyncMock(return_value=stored)),
        patch(f"{_MOD}.upsert_quest_lifecycle_event", new=AsyncMock()),
    ):
        result = await repo.offer_quest_atomic(
            quest_id="q1",
            player_id="p1",
            state_payload={"status": "offered"},
            event_node={"id": "e1"},
        )

    assert result == stored


@pytest.mark.asyncio
async def test_offer_quest_atomic_raises_on_non_offered_status() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestOfferRepository(graph_db=db)  # type: ignore[arg-type]
    stored = {"quest_id": "q1", "status": "in_progress"}

    async def _fake_tx(session: Any, fn: Any) -> Any:
        return await fn(MagicMock())

    with (
        patch(f"{_MOD}.run_in_tx", side_effect=_fake_tx),
        patch(f"{_MOD}.create_quest_state_if_absent", new=AsyncMock(return_value=stored)),
        patch(f"{_MOD}.upsert_quest_lifecycle_event", new=AsyncMock()),
    ):
        with pytest.raises(QuestTransitionError, match="QUEST_TRANSITION_INVALID"):
            await repo.offer_quest_atomic(
                quest_id="q1",
                player_id="p1",
                state_payload={"status": "offered"},
                event_node={"id": "e1"},
            )


# ===========================================================================
# Neo4jQuestChainRepository
# ===========================================================================

@pytest.mark.asyncio
async def test_chain_get_quest_returns_quest() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestChainRepository(graph_db=db)  # type: ignore[arg-type]
    quest = {"quest_id": "q2", "title": "The Chain"}

    with patch(f"{_MOD}.get_quest", new=AsyncMock(return_value=quest)) as mock_fn:
        result = await repo.get_quest(quest_id="q2")

    assert result == quest
    mock_fn.assert_awaited_once_with(db.session, "q2")


@pytest.mark.asyncio
async def test_chain_get_quest_returns_none() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestChainRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.get_quest", new=AsyncMock(return_value=None)):
        result = await repo.get_quest(quest_id="missing")

    assert result is None


@pytest.mark.asyncio
async def test_chain_get_unlocked_quests_delegates() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestChainRepository(graph_db=db)  # type: ignore[arg-type]
    unlocked = ["q2", "q3"]

    with patch(f"{_MOD}.get_unlocked_quests", new=AsyncMock(return_value=unlocked)) as mock_fn:
        result = await repo.get_unlocked_quests(quest_id="q1", outcome="success")

    assert result == unlocked
    mock_fn.assert_awaited_once_with(session=db.session, quest_id="q1", outcome="success")


@pytest.mark.asyncio
async def test_chain_get_unlocked_quests_propagates_error() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestChainRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.get_unlocked_quests", new=AsyncMock(side_effect=RuntimeError("fail"))):
        with pytest.raises(RuntimeError, match="fail"):
            await repo.get_unlocked_quests(quest_id="q1", outcome="success")


@pytest.mark.asyncio
async def test_chain_get_choice_unlocked_quest_returns_id() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestChainRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.get_choice_unlocked_quest", new=AsyncMock(return_value="q5")) as mock_fn:
        result = await repo.get_choice_unlocked_quest(quest_id="q1", choice_id="c1")

    assert result == "q5"
    mock_fn.assert_awaited_once_with(session=db.session, quest_id="q1", choice_id="c1")


@pytest.mark.asyncio
async def test_chain_get_choice_unlocked_quest_returns_none() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestChainRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.get_choice_unlocked_quest", new=AsyncMock(return_value=None)):
        result = await repo.get_choice_unlocked_quest(quest_id="q1", choice_id="no_choice")

    assert result is None
