"""
Layer: engines
Purpose: Unit tests for ActionService — idempotency lifecycle and domain-error mapping.
Does NOT: perform Neo4j I/O; all infrastructure is stubbed.
"""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest

from npc_engine.engines.action.action_service import ActionService
from npc_engine.engines.action.models import (
    ActionHandlerMap,
    ActionRequest,
    ActionResult,
    MoveAction,
    ChangeRelationshipAction,
    ChangeReputationAction,
    BuyAction,
)
from npc_engine.engines.idempotency.models import IdempotencyPreflightResult
from npc_engine.utils.errors import (
    ActionRejectedError,
    CurrencyInsufficientFundsError,
    EngineWiringError,
    ItemTransferValidationError,
    NodeNotFoundError,
    QuestTransitionError,
    RelationDeltaExceededError,
    ReputationNotFoundError,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_ACTION_ID = UUID("11111111-1111-4111-8111-111111111111")
_PLAYER_ID = "player-1"
_LOCATION_ID = "loc-1"


def _make_move_request(action_id: UUID = _ACTION_ID) -> ActionRequest:
    return ActionRequest(
        action_id=action_id,
        player_id=_PLAYER_ID,
        action=MoveAction(location_id=_LOCATION_ID),
    )


def _move_result(action_id: UUID = _ACTION_ID) -> ActionResult:
    return ActionResult(action_id=action_id, type="move")


def _preflight_proceed(action_id: UUID = _ACTION_ID) -> IdempotencyPreflightResult:
    return IdempotencyPreflightResult(
        decision="proceed",
        request_hash="hash-abc",
    )


def _build_service(
    *,
    preflight_result: IdempotencyPreflightResult,
    handler_result: ActionResult | None = None,
    handler_raises: Exception | None = None,
) -> tuple[ActionService, MagicMock]:
    idempotency = MagicMock()
    idempotency.preflight = AsyncMock(return_value=preflight_result)
    idempotency.finalize = AsyncMock()
    idempotency.release = AsyncMock()

    async def _handler(action_id: UUID, player_id: str, action: Any) -> ActionResult:
        if handler_raises is not None:
            raise handler_raises
        return handler_result or _move_result(action_id)

    handlers: ActionHandlerMap = {"move": _handler}
    service = ActionService(idempotency=idempotency, handlers=handlers)
    return service, idempotency


# ---------------------------------------------------------------------------
# Proceed path
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_proceed_calls_handler_and_finalizes() -> None:
    """Happy path: preflight=proceed, handler returns, finalize called."""
    result = _move_result()
    service, idempotency = _build_service(
        preflight_result=_preflight_proceed(), handler_result=result
    )
    returned = await service.execute(_make_move_request())

    assert returned.action_id == _ACTION_ID
    assert returned.type == "move"
    idempotency.finalize.assert_awaited_once()
    idempotency.release.assert_not_awaited()


@pytest.mark.asyncio
async def test_proceed_releases_on_handler_error() -> None:
    """When the handler raises, release is called and exception propagates."""
    service, idempotency = _build_service(
        preflight_result=_preflight_proceed(),
        handler_raises=ValueError("boom"),
    )
    with pytest.raises(ValueError, match="boom"):
        await service.execute(_make_move_request())

    idempotency.release.assert_awaited_once()
    idempotency.finalize.assert_not_awaited()


@pytest.mark.asyncio
async def test_proceed_still_returns_result_when_finalize_fails() -> None:
    """When finalize raises, the result is still returned (action committed)."""
    result = _move_result()
    service, idempotency = _build_service(
        preflight_result=_preflight_proceed(), handler_result=result
    )
    idempotency.finalize.side_effect = RuntimeError("neo4j down")

    returned = await service.execute(_make_move_request())
    assert returned.type == "move"
    idempotency.release.assert_not_awaited()


# ---------------------------------------------------------------------------
# Replay path
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_replay_returns_stored_result_without_calling_handler() -> None:
    """Replay decision: stored result is returned; handler never called."""
    stored = _move_result()
    preflight = IdempotencyPreflightResult(
        decision="replay",
        request_hash="hash-abc",
        response_body=stored.model_dump_json(),
        response_status_code=200,
    )
    handler_called = False

    async def _handler(action_id: UUID, player_id: str, action: Any) -> ActionResult:
        nonlocal handler_called
        handler_called = True
        return stored

    idempotency = MagicMock()
    idempotency.preflight = AsyncMock(return_value=preflight)
    idempotency.finalize = AsyncMock()
    idempotency.release = AsyncMock()

    service = ActionService(idempotency=idempotency, handlers={"move": _handler})
    returned = await service.execute(_make_move_request())

    assert not handler_called
    assert returned.type == "move"


# ---------------------------------------------------------------------------
# Conflict / in-flight
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_conflict_raises_action_id_reused() -> None:
    """Conflict decision raises ActionRejectedError with ACTION_ID_REUSED code."""
    preflight = IdempotencyPreflightResult(
        decision="conflict", request_hash="hash-abc"
    )
    service, _ = _build_service(preflight_result=preflight)
    with pytest.raises(ActionRejectedError) as exc_info:
        await service.execute(_make_move_request())
    assert exc_info.value.code == "ACTION_ID_REUSED"


@pytest.mark.asyncio
async def test_in_flight_raises_action_in_progress() -> None:
    """In-flight decision raises ActionRejectedError with ACTION_IN_PROGRESS code."""
    preflight = IdempotencyPreflightResult(
        decision="in_flight",
        request_hash="hash-abc",
        pending_timeout_seconds=5,
    )
    service, _ = _build_service(preflight_result=preflight)
    with pytest.raises(ActionRejectedError) as exc_info:
        await service.execute(_make_move_request())
    assert exc_info.value.code == "ACTION_IN_PROGRESS"


# ---------------------------------------------------------------------------
# No handler → EngineWiringError
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_missing_handler_raises_engine_wiring_error() -> None:
    """Action type with no handler raises EngineWiringError."""
    idempotency = MagicMock()
    idempotency.preflight = AsyncMock(return_value=_preflight_proceed())
    idempotency.release = AsyncMock()
    service = ActionService(idempotency=idempotency, handlers={})
    with pytest.raises(EngineWiringError):
        await service.execute(_make_move_request())
    idempotency.release.assert_awaited_once()


# ---------------------------------------------------------------------------
# Domain-error mapping
# ---------------------------------------------------------------------------


async def _service_raises(exc: Exception) -> ActionService:
    async def _handler(action_id: UUID, player_id: str, action: Any) -> ActionResult:
        raise exc

    idempotency = MagicMock()
    idempotency.preflight = AsyncMock(return_value=_preflight_proceed())
    idempotency.release = AsyncMock()
    idempotency.finalize = AsyncMock()
    return ActionService(idempotency=idempotency, handlers={"move": _handler})


@pytest.mark.asyncio
async def test_node_not_found_maps_to_not_found() -> None:
    service = await _service_raises(NodeNotFoundError(node_type="NPC", node_id="npc-1"))
    with pytest.raises(ActionRejectedError) as exc_info:
        await service.execute(_make_move_request())
    assert exc_info.value.code == "NOT_FOUND"


@pytest.mark.asyncio
async def test_reputation_not_found_maps_to_not_found() -> None:
    service = await _service_raises(
        ReputationNotFoundError(character_id="p1", faction_id="f1")
    )
    with pytest.raises(ActionRejectedError) as exc_info:
        await service.execute(_make_move_request())
    assert exc_info.value.code == "NOT_FOUND"


@pytest.mark.asyncio
async def test_currency_insufficient_maps_to_insufficient_funds() -> None:
    service = await _service_raises(
        CurrencyInsufficientFundsError(source_id="p1", amount=100, available_balance=50)
    )
    with pytest.raises(ActionRejectedError) as exc_info:
        await service.execute(_make_move_request())
    assert exc_info.value.code == "INSUFFICIENT_FUNDS"


@pytest.mark.asyncio
async def test_item_transfer_validation_maps_to_item_not_owned() -> None:
    service = await _service_raises(
        ItemTransferValidationError(code="ITEM_NOT_OWNED", detail="item not in inventory")
    )
    with pytest.raises(ActionRejectedError) as exc_info:
        await service.execute(_make_move_request())
    assert exc_info.value.code == "ITEM_NOT_OWNED"


@pytest.mark.asyncio
async def test_relation_delta_exceeded_maps_to_relation_limit_reached() -> None:
    service = await _service_raises(
        RelationDeltaExceededError(
            field="trust", requested_delta=20, max_allowed=15, context="per-turn"
        )
    )
    with pytest.raises(ActionRejectedError) as exc_info:
        await service.execute(_make_move_request())
    assert exc_info.value.code == "RELATION_LIMIT_REACHED"


@pytest.mark.asyncio
async def test_quest_transition_error_maps_to_its_own_code() -> None:
    service = await _service_raises(
        QuestTransitionError(code="QUEST_ALREADY_ACCEPTED", detail="already accepted")
    )
    with pytest.raises(ActionRejectedError) as exc_info:
        await service.execute(_make_move_request())
    assert exc_info.value.code == "QUEST_ALREADY_ACCEPTED"
