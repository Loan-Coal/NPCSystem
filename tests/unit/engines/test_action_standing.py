"""
Layer: engines
Purpose: Unit tests for the change_relationship and change_reputation handlers and their registration.
Does NOT: perform Neo4j I/O; the repository is mocked.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest

from npc_engine.engines.action.models import (
    ActionResult,
    ChangeRelationshipAction,
    ChangeReputationAction,
)
from npc_engine.engines.action.standing_handlers import (
    ChangeRelationshipHandler,
    ChangeReputationHandler,
)
from npc_engine.graph.repositories.player_action_repository import Neo4jPlayerActionRepository
from npc_engine.utils.errors import NodeNotFoundError, RelationDeltaExceededError

_ACTION_ID = UUID("33333333-3333-4333-8333-333333333333")
_PLAYER_ID = "player-standing-1"


def _repo() -> MagicMock:
    repo = MagicMock(spec=Neo4jPlayerActionRepository)
    repo.change_relationship = AsyncMock(return_value={"trust": 12, "fear": 0, "affection": 3})
    repo.change_reputation = AsyncMock(return_value=-40)
    return repo


def _clock(tick: int = 9) -> MagicMock:
    clock = MagicMock()
    clock.current_tick = tick
    return clock


@pytest.mark.asyncio
async def test_change_relationship_forwards_deltas_cause_and_tick() -> None:
    """The repository gets the three deltas, cause 'action:<id>' and the clock tick."""
    repo = _repo()
    handler = ChangeRelationshipHandler(repository=repo, clock=_clock(9))
    action = ChangeRelationshipAction(npc_id="npc-1", trust=5, fear=-2, affection=0)
    await handler.handle(_ACTION_ID, _PLAYER_ID, action)

    repo.change_relationship.assert_awaited_once_with(
        player_id=_PLAYER_ID,
        npc_id="npc-1",
        deltas={"trust": 5, "fear": -2, "affection": 0},
        cause_id=f"action:{_ACTION_ID}",
        tick_id=9,
    )


@pytest.mark.asyncio
async def test_change_relationship_returns_clamped_values_as_relationship() -> None:
    """The result carries type and the repository's clamped values in `relationship`."""
    handler = ChangeRelationshipHandler(repository=_repo(), clock=_clock())
    action = ChangeRelationshipAction(npc_id="npc-1", trust=15, affection=3)
    result = await handler.handle(_ACTION_ID, _PLAYER_ID, action)

    assert isinstance(result, ActionResult)
    assert result.action_id == _ACTION_ID
    assert result.type == "change_relationship"
    assert result.relationship is not None
    assert (result.relationship.trust, result.relationship.fear, result.relationship.affection) == (12, 0, 3)
    assert result.standing is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [
        NodeNotFoundError(node_type="Character", node_id="npc-1"),
        RelationDeltaExceededError(field="trust", requested_delta=15, max_allowed=40, context="window"),
    ],
)
async def test_change_relationship_propagates_repository_errors(error: Exception) -> None:
    """Repository errors reach ActionService unchanged."""
    repo = _repo()
    repo.change_relationship = AsyncMock(side_effect=error)
    handler = ChangeRelationshipHandler(repository=repo, clock=_clock())
    with pytest.raises(type(error)):
        await handler.handle(_ACTION_ID, _PLAYER_ID, ChangeRelationshipAction(npc_id="npc-1", trust=1))


@pytest.mark.asyncio
async def test_change_reputation_forwards_args_and_returns_standing() -> None:
    """The repository gets player, faction and delta; the new value is `standing`."""
    repo = _repo()
    handler = ChangeReputationHandler(repository=repo)
    result = await handler.handle(
        _ACTION_ID, _PLAYER_ID, ChangeReputationAction(faction_id="fac-1", delta=-30)
    )

    repo.change_reputation.assert_awaited_once_with(
        player_id=_PLAYER_ID, faction_id="fac-1", delta=-30
    )
    assert result.action_id == _ACTION_ID
    assert result.type == "change_reputation"
    assert result.standing == -40
    assert result.relationship is None


@pytest.mark.asyncio
async def test_change_reputation_propagates_not_found() -> None:
    """A missing faction or player error propagates unchanged."""
    repo = _repo()
    repo.change_reputation = AsyncMock(side_effect=NodeNotFoundError(node_type="Faction", node_id="x"))
    handler = ChangeReputationHandler(repository=repo)
    with pytest.raises(NodeNotFoundError):
        await handler.handle(_ACTION_ID, _PLAYER_ID, ChangeReputationAction(faction_id="x", delta=5))


def test_action_service_registers_standing_handlers() -> None:
    """The singleton ActionService has handlers for both standing actions."""
    from npc_engine.api.dependencies_engines.action import get_action_service

    get_action_service.cache_clear()
    try:
        service = get_action_service()
        assert "change_relationship" in service._handlers
        assert "change_reputation" in service._handlers
    finally:
        get_action_service.cache_clear()
