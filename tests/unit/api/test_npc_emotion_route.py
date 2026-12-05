"""
Module: test_npc_emotion_route
Layer: api
Purpose: Unit tests for GET /v1/npc/{npc_id}/emotion — OkEnvelope wrapping.
Does NOT: touch Neo4j or the LLM.
"""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from npc_engine.api.dependencies import get_emotion_store
from npc_engine.api.routes.dialogue import npc_state
from npc_engine.engines.emotion.emotion_state import EmotionState

_NPC_ID = "mira_innkeeper"
_STATE = EmotionState(
    npc_id=_NPC_ID,
    label="content",
    valence=10,
    arousal=20,
    updated_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
)


def _build_app() -> FastAPI:
    app = FastAPI()
    app.include_router(npc_state.router, prefix="/v1")
    mock_store = MagicMock()
    mock_store.get = AsyncMock(return_value=_STATE)
    app.dependency_overrides[get_emotion_store] = lambda: mock_store
    return app


def test_returns_ok_envelope() -> None:
    """Route wraps EmotionResponse in OkEnvelope."""
    client = TestClient(_build_app())
    response = client.get(f"/v1/npc/{_NPC_ID}/emotion")
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["data"]["npc_id"] == _NPC_ID
    assert body["data"]["label"] == "content"


def test_data_fields_match_state() -> None:
    """Envelope data contains valence, arousal, and updated_at from the store."""
    client = TestClient(_build_app())
    response = client.get(f"/v1/npc/{_NPC_ID}/emotion")
    data = response.json()["data"]
    assert data["valence"] == 10
    assert data["arousal"] == 20
    assert "updated_at" in data
