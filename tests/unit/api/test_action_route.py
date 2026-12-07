"""
Layer: api
Purpose: Unit tests for POST /v1/action — route wiring, envelope shape,
         ActionRejectedError HTTP mapping, 422 field limits, and idempotency header exemption.
Does NOT: test graph I/O or the idempotency service internals.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from npc_engine.api.dependencies_engines.action import get_action_service
from npc_engine.api.errors import register_exception_handlers
from npc_engine.api.routes.action import action_router
from npc_engine.engines.action.action_service import ActionService
from npc_engine.engines.action.models import ActionResult
from npc_engine.utils.errors import ActionRejectedError


# ---------------------------------------------------------------------------
# App builder
# ---------------------------------------------------------------------------


def _build_app(service: ActionService) -> FastAPI:
    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(action_router, prefix="/v1")
    app.dependency_overrides[get_action_service] = lambda: service
    return app


def _stub_service(result: ActionResult | None = None, raises: Exception | None = None) -> ActionService:
    service = MagicMock(spec=ActionService)
    if raises is not None:
        service.execute = AsyncMock(side_effect=raises)
    else:
        service.execute = AsyncMock(return_value=result)
    return service


_VALID_ACTION_ID = str(uuid4())
_PLAYER_ID = "player-1"


def _move_body(action_id: str = _VALID_ACTION_ID) -> dict[str, Any]:
    return {
        "action_id": action_id,
        "player_id": _PLAYER_ID,
        "action": {"type": "move", "location_id": "loc-1"},
    }


def _move_result(action_id: str = _VALID_ACTION_ID) -> ActionResult:
    return ActionResult(action_id=UUID(action_id), type="move")


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------


def test_post_action_returns_ok_envelope() -> None:
    """POST /v1/action returns OkEnvelope with action_id and type."""
    result = _move_result()
    client = TestClient(_build_app(_stub_service(result=result)))
    response = client.post("/v1/action", json=_move_body())

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["data"]["type"] == "move"


# ---------------------------------------------------------------------------
# ActionRejectedError → 409
# ---------------------------------------------------------------------------


def test_action_rejected_conflict_returns_409() -> None:
    """ActionRejectedError with non-NOT_FOUND code → 409."""
    exc = ActionRejectedError(code="ACTION_ID_REUSED", detail="already used")
    client = TestClient(_build_app(_stub_service(raises=exc)))
    response = client.post("/v1/action", json=_move_body())

    assert response.status_code == 409
    body = response.json()
    assert body["error"]["code"] == "ACTION_ID_REUSED"


def test_action_rejected_in_progress_returns_409() -> None:
    """ACTION_IN_PROGRESS code → 409."""
    exc = ActionRejectedError(code="ACTION_IN_PROGRESS", detail="in flight")
    client = TestClient(_build_app(_stub_service(raises=exc)))
    response = client.post("/v1/action", json=_move_body())

    assert response.status_code == 409


# ---------------------------------------------------------------------------
# ActionRejectedError → 404
# ---------------------------------------------------------------------------


def test_action_rejected_not_found_returns_404() -> None:
    """ActionRejectedError with NOT_FOUND code → 404."""
    exc = ActionRejectedError(code="NOT_FOUND", detail="npc not found")
    client = TestClient(_build_app(_stub_service(raises=exc)))
    response = client.post("/v1/action", json=_move_body())

    assert response.status_code == 404


def test_action_rejected_quest_not_found_returns_404() -> None:
    """ActionRejectedError with QUEST_NOT_FOUND code → 404."""
    exc = ActionRejectedError(code="QUEST_NOT_FOUND", detail="quest not found")
    client = TestClient(_build_app(_stub_service(raises=exc)))
    response = client.post("/v1/action", json=_move_body())

    assert response.status_code == 404


def test_action_rejected_details_propagated() -> None:
    """ActionRejectedError.details become ErrorDetail entries."""
    exc = ActionRejectedError(code="NOT_FOUND", detail="missing", details=("extra-1",))
    client = TestClient(_build_app(_stub_service(raises=exc)))
    response = client.post("/v1/action", json=_move_body())

    details = response.json()["error"]["details"]
    assert any(d["reason"] == "extra-1" for d in details)


# ---------------------------------------------------------------------------
# Field limit → 422
# ---------------------------------------------------------------------------


def test_price_too_low_returns_422() -> None:
    """price=0 on buy action → 422 validation error."""
    body = {
        "action_id": str(uuid4()),
        "player_id": _PLAYER_ID,
        "action": {"type": "buy", "npc_id": "npc-1", "item_id": "item-1", "price": 0},
    }
    client = TestClient(_build_app(_stub_service()))
    response = client.post("/v1/action", json=body)
    assert response.status_code == 422


def test_price_too_high_returns_422() -> None:
    """price=1001 on sell action → 422 validation error."""
    body = {
        "action_id": str(uuid4()),
        "player_id": _PLAYER_ID,
        "action": {"type": "sell", "npc_id": "npc-1", "item_id": "item-1", "price": 1001},
    }
    client = TestClient(_build_app(_stub_service()))
    response = client.post("/v1/action", json=body)
    assert response.status_code == 422


def test_change_reputation_delta_zero_returns_422() -> None:
    """delta=0 on change_reputation → 422."""
    body = {
        "action_id": str(uuid4()),
        "player_id": _PLAYER_ID,
        "action": {"type": "change_reputation", "faction_id": "faction-1", "delta": 0},
    }
    client = TestClient(_build_app(_stub_service()))
    response = client.post("/v1/action", json=body)
    assert response.status_code == 422


def test_change_relationship_all_zero_returns_422() -> None:
    """trust=fear=affection=0 on change_relationship → 422."""
    body = {
        "action_id": str(uuid4()),
        "player_id": _PLAYER_ID,
        "action": {
            "type": "change_relationship",
            "npc_id": "npc-1",
            "trust": 0,
            "fear": 0,
            "affection": 0,
        },
    }
    client = TestClient(_build_app(_stub_service()))
    response = client.post("/v1/action", json=body)
    assert response.status_code == 422


def test_report_event_invalid_event_type_returns_422() -> None:
    """event_type not matching ^[a-z][a-z0-9_]{0,39}$ → 422."""
    body = {
        "action_id": str(uuid4()),
        "player_id": _PLAYER_ID,
        "action": {
            "type": "report_event",
            "location_id": "loc-1",
            "summary": "something happened",
            "event_type": "InvalidType",
            "severity": 50,
        },
    }
    client = TestClient(_build_app(_stub_service()))
    response = client.post("/v1/action", json=body)
    assert response.status_code == 422


def test_player_id_too_long_returns_422() -> None:
    """player_id > 128 chars → 422."""
    body = {
        "action_id": str(uuid4()),
        "player_id": "x" * 129,
        "action": {"type": "move", "location_id": "loc-1"},
    }
    client = TestClient(_build_app(_stub_service()))
    response = client.post("/v1/action", json=body)
    assert response.status_code == 422


# ---------------------------------------------------------------------------
# Idempotency header exemption
# ---------------------------------------------------------------------------


def test_requires_idempotency_key_returns_false_for_action_path() -> None:
    """_requires_idempotency_key returns False for the /v1/action path."""
    from npc_engine.auth.middleware_helpers import _requires_idempotency_key
    from npc_engine.config import Settings

    settings = Settings(API_KEY_SECRET="local_dev_secret_change_this_2026")
    assert not _requires_idempotency_key("POST", "/v1/action", settings)


def test_requires_idempotency_key_returns_true_for_other_post() -> None:
    """_requires_idempotency_key returns True for a normal POST route."""
    from npc_engine.auth.middleware_helpers import _requires_idempotency_key
    from npc_engine.config import Settings

    settings = Settings(
        API_KEY_SECRET="local_dev_secret_change_this_2026",
        IDEMPOTENCY_ENFORCE_HEADER=True,
    )
    assert _requires_idempotency_key("POST", "/v1/dialogue", settings)
