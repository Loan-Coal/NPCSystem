"""
Layer: tests/unit
Purpose: LLM errors become HTTP 503 (REST) and WS ErrorFrame (WebSocket) — T43.1.
Does NOT: test graph layer, TTS, auth rejection, or business logic.
"""

from __future__ import annotations

import hashlib
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from npc_engine.api.errors.exception_handlers import register_exception_handlers
from npc_engine.api.errors.llm_error_codes import llm_error_code  # RED anchor: fails here today
from npc_engine.config import Settings
from npc_engine.utils.errors import (
    GraphUnavailableError,
    LLMOutputError,
    LLMRequestError,
    LLMTimeoutError,
)


# ---------------------------------------------------------------------------
# REST tests
# ---------------------------------------------------------------------------

def _app_raising(exc: Exception) -> FastAPI:
    """Minimal FastAPI app with handlers registered; one route that raises exc."""
    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/boom")
    async def boom() -> dict:
        raise exc

    return app


class TestLLMErrorREST:
    """LLM errors yield HTTP 503 with the correct error code and fixed message."""

    def test_llm_timeout_returns_503_llm_timeout(self) -> None:
        """LLMTimeoutError → 503 llm_timeout."""
        exc = LLMTimeoutError(model="qwen2.5:7b", timeout_s=30.0)
        resp = TestClient(_app_raising(exc), raise_server_exceptions=False).get("/boom")
        assert resp.status_code == 503
        assert resp.json()["error"]["code"] == "llm_timeout"
        assert resp.json()["error"]["message"] == "the language model timed out"

    def test_llm_request_error_returns_503_llm_unavailable(self) -> None:
        """Generic LLMRequestError → 503 llm_unavailable."""
        exc = LLMRequestError(model="qwen2.5:7b", detail="connection failed")
        resp = TestClient(_app_raising(exc), raise_server_exceptions=False).get("/boom")
        assert resp.status_code == 503
        assert resp.json()["error"]["code"] == "llm_unavailable"
        assert resp.json()["error"]["message"] == "the language model is unavailable"

    def test_llm_output_invalid_returns_503_llm_invalid_output(self) -> None:
        """LLMOutputError(reason='invalid') → 503 llm_invalid_output."""
        exc = LLMOutputError(model="qwen2.5:7b", detail="bad json", reason="invalid")
        resp = TestClient(_app_raising(exc), raise_server_exceptions=False).get("/boom")
        assert resp.status_code == 503
        assert resp.json()["error"]["code"] == "llm_invalid_output"
        assert resp.json()["error"]["message"] == "the language model returned an invalid reply"

    def test_llm_output_blocked_returns_503_llm_output_blocked(self) -> None:
        """LLMOutputError(reason='blocked') → 503 llm_output_blocked."""
        exc = LLMOutputError(model="qwen2.5:7b", detail="content blocked", reason="blocked")
        resp = TestClient(_app_raising(exc), raise_server_exceptions=False).get("/boom")
        assert resp.status_code == 503
        assert resp.json()["error"]["code"] == "llm_output_blocked"
        assert resp.json()["error"]["message"] == "the reply was blocked by the content rating"

    def test_llm_error_does_not_leak_internal_detail(self) -> None:
        """str(exc) must never appear in the response body (L1-02)."""
        exc = LLMRequestError(model="qwen2.5:7b", detail="secret_internal_detail")
        resp = TestClient(_app_raising(exc), raise_server_exceptions=False).get("/boom")
        assert "secret_internal_detail" not in resp.text


# ---------------------------------------------------------------------------
# llm_error_code unit tests
# ---------------------------------------------------------------------------

class TestLLMErrorCode:
    """llm_error_code maps exception types to the correct string codes."""

    def test_llm_timeout_maps_to_llm_timeout(self) -> None:
        exc = LLMTimeoutError(model="qwen2.5:7b", timeout_s=30.0)
        assert llm_error_code(exc) == "llm_timeout"

    def test_llm_output_invalid_maps_to_llm_invalid_output(self) -> None:
        exc = LLMOutputError(model="qwen2.5:7b", detail="bad json", reason="invalid")
        assert llm_error_code(exc) == "llm_invalid_output"

    def test_llm_output_blocked_maps_to_llm_output_blocked(self) -> None:
        exc = LLMOutputError(model="qwen2.5:7b", detail="content blocked", reason="blocked")
        assert llm_error_code(exc) == "llm_output_blocked"

    def test_generic_llm_request_error_maps_to_llm_unavailable(self) -> None:
        exc = LLMRequestError(model="qwen2.5:7b", detail="http 500")
        assert llm_error_code(exc) == "llm_unavailable"


# ---------------------------------------------------------------------------
# WS tests
# ---------------------------------------------------------------------------

_AUTH: str = "Bearer llm-error-503-test"

_PERMISSIVE_SETTINGS = Settings(
    API_KEY_SECRET="local_dev_secret_change_this_2026",
    WS_DIALOGUE_RATE_LIMIT_TURNS_PER_SECOND=100.0,
    WS_DIALOGUE_RATE_LIMIT_TURNS_BURST=100,
)


def _make_ws() -> MagicMock:
    """Return a minimal mock WebSocket."""
    ws = MagicMock()
    ws.headers = {"Authorization": _AUTH}
    ws.accept = AsyncMock()
    ws.close = AsyncMock()
    ws.send_json = AsyncMock()
    ws.receive_json = AsyncMock(
        return_value={
            "player_id": "player_x",
            "npc_id": "mira_innkeeper",
            "player_message": "Hello",
        }
    )
    ws.receive = AsyncMock(return_value={"type": "websocket.disconnect"})
    return ws


async def _run_ws_with_error(exc: Exception) -> MagicMock:
    """Invoke dialogue_ws with _run_first_turn raising exc; return the mock ws."""
    from npc_engine.api.routes.dialogue.dialogue_ws import (
        _active_ws_connections,
        _ws_turn_rate_buckets,
        dialogue_ws,
    )

    _active_ws_connections.clear()
    _ws_turn_rate_buckets.clear()

    ws = _make_ws()

    with (
        patch(
            "npc_engine.api.routes.dialogue.dialogue_ws"
            ".resolve_scope_from_authorization"
        ),
        patch(
            "npc_engine.api.routes.dialogue.dialogue_ws.get_settings",
            return_value=_PERMISSIVE_SETTINGS,
        ),
        patch(
            "npc_engine.api.routes.dialogue.dialogue_ws._run_first_turn",
            side_effect=exc,
        ),
    ):
        await dialogue_ws(ws)

    return ws


class TestLLMErrorWS:
    """LLM and graph errors send the correct ErrorFrame and close with 1011."""

    async def test_ws_llm_timeout_sends_llm_timeout_frame(self) -> None:
        """LLMTimeoutError → ErrorFrame(data='llm_timeout') + close 1011."""
        exc = LLMTimeoutError(model="qwen2.5:7b", timeout_s=30.0)
        ws = await _run_ws_with_error(exc)
        ws.send_json.assert_called_once_with({"type": "error", "data": "llm_timeout"})
        ws.close.assert_called_once_with(code=1011)

    async def test_ws_llm_request_error_sends_llm_unavailable_frame(self) -> None:
        """Generic LLMRequestError → ErrorFrame(data='llm_unavailable') + close 1011."""
        exc = LLMRequestError(model="qwen2.5:7b", detail="connection failed")
        ws = await _run_ws_with_error(exc)
        ws.send_json.assert_called_once_with({"type": "error", "data": "llm_unavailable"})
        ws.close.assert_called_once_with(code=1011)

    async def test_ws_llm_output_invalid_sends_llm_invalid_output_frame(self) -> None:
        """LLMOutputError(reason='invalid') → ErrorFrame(data='llm_invalid_output')."""
        exc = LLMOutputError(model="qwen2.5:7b", detail="bad json", reason="invalid")
        ws = await _run_ws_with_error(exc)
        ws.send_json.assert_called_once_with({"type": "error", "data": "llm_invalid_output"})
        ws.close.assert_called_once_with(code=1011)

    async def test_ws_llm_output_blocked_sends_llm_output_blocked_frame(self) -> None:
        """LLMOutputError(reason='blocked') → ErrorFrame(data='llm_output_blocked')."""
        exc = LLMOutputError(model="qwen2.5:7b", detail="content blocked", reason="blocked")
        ws = await _run_ws_with_error(exc)
        ws.send_json.assert_called_once_with({"type": "error", "data": "llm_output_blocked"})
        ws.close.assert_called_once_with(code=1011)

    async def test_ws_graph_unavailable_sends_graph_unavailable_frame(self) -> None:
        """GraphUnavailableError → ErrorFrame(data='graph_unavailable') + close 1011."""
        exc = GraphUnavailableError(uri="bolt://localhost:7687", cause="refused")
        ws = await _run_ws_with_error(exc)
        ws.send_json.assert_called_once_with({"type": "error", "data": "graph_unavailable"})
        ws.close.assert_called_once_with(code=1011)
