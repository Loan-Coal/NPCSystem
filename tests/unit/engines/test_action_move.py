"""
Layer: engines
Purpose: Unit tests for MoveHandler — happy path, same-location no-op, and
         error propagation from require_participants and the repository.
Does NOT: perform Neo4j I/O; all infrastructure is stubbed.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest

from npc_engine.engines.action.models import ActionResult, MoveAction
from npc_engine.engines.action.move_handler import MoveHandler
from npc_engine.graph.repositories.player_action_repository import Neo4jPlayerActionRepository
from npc_engine.utils.errors import NodeNotFoundError


_ACTION_ID = UUID("22222222-2222-4222-8222-222222222222")
_PLAYER_ID = "player-move-1"
_LOCATION_ID = "loc-town"


def _make_handler(raises: Exception | None = None) -> MoveHandler:
    repo = MagicMock(spec=Neo4jPlayerActionRepository)
    if raises is not None:
        repo.move_player = AsyncMock(side_effect=raises)
    else:
        repo.move_player = AsyncMock(return_value=None)
    clock = MagicMock()
    clock.current_tick = 42
    return MoveHandler(repository=repo, clock=clock)


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_move_handler_returns_action_id_and_type() -> None:
    """handle() returns ActionResult with the given action_id and type='move'."""
    handler = _make_handler()
    action = MoveAction(location_id=_LOCATION_ID)
    result = await handler.handle(_ACTION_ID, _PLAYER_ID, action)

    assert isinstance(result, ActionResult)
    assert result.action_id == _ACTION_ID
    assert result.type == "move"


@pytest.mark.asyncio
async def test_move_handler_calls_repository_with_correct_args() -> None:
    """handle() forwards player_id, location_id and current_tick to move_player."""
    repo = MagicMock(spec=Neo4jPlayerActionRepository)
    repo.move_player = AsyncMock(return_value=None)
    clock = MagicMock()
    clock.current_tick = 7

    handler = MoveHandler(repository=repo, clock=clock)
    action = MoveAction(location_id=_LOCATION_ID)
    await handler.handle(_ACTION_ID, _PLAYER_ID, action)

    repo.move_player.assert_awaited_once_with(
        player_id=_PLAYER_ID,
        location_id=_LOCATION_ID,
        tick_id=7,
    )


# ---------------------------------------------------------------------------
# Error propagation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_move_handler_propagates_node_not_found() -> None:
    """NodeNotFoundError from repository propagates unchanged."""
    err = NodeNotFoundError(node_type="Character", node_id=_PLAYER_ID)
    handler = _make_handler(raises=err)
    action = MoveAction(location_id=_LOCATION_ID)

    with pytest.raises(NodeNotFoundError):
        await handler.handle(_ACTION_ID, _PLAYER_ID, action)


# ---------------------------------------------------------------------------
# Result shape
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_move_handler_result_has_no_extra_fields() -> None:
    """handle() returns a result with only action_id and type populated."""
    handler = _make_handler()
    action = MoveAction(location_id=_LOCATION_ID)
    result = await handler.handle(_ACTION_ID, _PLAYER_ID, action)

    assert result.event_id is None
    assert result.balances is None
    assert result.relationship is None
    assert result.standing is None
    assert result.quest is None
    assert result.next_quest_ids == []


# ---------------------------------------------------------------------------
# require_participants (mocked transaction) and registration
# ---------------------------------------------------------------------------


def _tx_returning(records: list[dict]) -> MagicMock:
    result = MagicMock()
    result.data = AsyncMock(return_value=records)
    result.single = AsyncMock(return_value=records[0] if records else None)
    result.__aiter__ = lambda self: _aiter(records)
    tx = MagicMock()
    tx.run = AsyncMock(return_value=result)
    return tx


async def _aiter(items: list[dict]):
    for item in items:
        yield item


@pytest.mark.asyncio
async def test_require_participants_unknown_player_raises() -> None:
    """An empty graph result raises NodeNotFoundError naming the player."""
    from npc_engine.graph.character.action_participants import require_participants

    tx = _tx_returning([])
    with pytest.raises(NodeNotFoundError) as exc_info:
        await require_participants(tx, player_id="ghost")
    assert exc_info.value.node_id == "ghost"


def test_action_service_registers_move_handler() -> None:
    """The singleton ActionService has a handler for 'move'."""
    from npc_engine.api.dependencies_engines.action import get_action_service

    get_action_service.cache_clear()
    try:
        service = get_action_service()
        assert "move" in service._handlers
    finally:
        get_action_service.cache_clear()
