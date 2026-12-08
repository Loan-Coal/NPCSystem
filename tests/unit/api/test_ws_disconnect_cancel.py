"""
Module: test_ws_disconnect_cancel
Layer: tests/unit/api
Purpose: Regression test for T29.3 — a client disconnect during handler.handle must
         cancel the in-flight task and release the connection slot.
         Spec: dialogue_ws.py awaits handler.handle inline; a disconnect detected only
         after done does not cancel the LLM call. Fix: run handle as a task, race it
         against websocket.receive for disconnect, cancel on disconnect.
RED anchor: sleeping handler is raced against an immediate disconnect; dialogue_ws must
            complete within 0.3 s and slot must return to 0.
Does NOT: test business logic, TTS, or auth rejection.
Dependencies: asyncio, unittest.mock.
"""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from npc_engine.api.routes.dialogue.dialogue_ws import (
    _active_ws_connections,
    _handle_with_state,
    _ws_turn_rate_buckets,
    dialogue_ws,
)
from npc_engine.api.schemas import DialogueRequest
from npc_engine.config import Settings


_AUTH: str = "Bearer ws-disconnect-cancel-test"
# Budget for the fix to detect disconnect and complete the coroutine.
# 0.3 s is generous; the fix takes only a few event-loop iterations.
_SETTLE_SECONDS: float = 0.3


def _key_id(auth: str) -> str:
    return hashlib.sha256(auth.encode()).hexdigest()


def _make_ws() -> MagicMock:
    """Return a mock WebSocket that sends a disconnect immediately on receive()."""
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


_PERMISSIVE_SETTINGS = Settings(
    API_KEY_SECRET="local_dev_secret_change_this_2026",
    WS_DIALOGUE_RATE_LIMIT_TURNS_PER_SECOND=100.0,
    WS_DIALOGUE_RATE_LIMIT_TURNS_BURST=100,
)


async def _no_database() -> AsyncGenerator[str, None]:
    yield "session"


async def test_a_websocket_turn_carries_the_npcs_live_trade_state() -> None:
    """Without it, a trader on this route cannot know what it sells."""
    handler, resolve = AsyncMock(), AsyncMock(return_value="STATE")
    request = DialogueRequest(npc_id="n", player_id="p", player_message="What do you sell?")
    module = "npc_engine.api.routes.dialogue.dialogue_ws"
    with patch(f"{module}.get_db_session", new=_no_database), patch(f"{module}.resolve_system_state", new=resolve):
        await _handle_with_state(handler, request, "w")
    handler.handle.assert_awaited_once_with(request=request, system_state_context="STATE")
    assert resolve.await_args is not None
    assert [resolve.await_args.kwargs[k] for k in ("session", "npc_id", "world_id")] == ["session", "n", "w"]


class TestWsDisconnectCancelsHandler:
    """Disconnect during handler.handle cancels the in-flight task and frees the slot."""

    async def test_disconnect_during_handle_cancels_task_and_releases_slot(self) -> None:
        """With a sleeping handler, a client disconnect cancels it and slot returns to 0.

        RED anchor: handler sleeps 10 s; websocket.receive returns disconnect immediately.
        Current code (inline await) stays blocked for 10 s — test fails because
        dialogue_ws does not complete within _SETTLE_SECONDS.
        Fixed code (task + race) detects disconnect, cancels the handler, releases slot.
        """
        _active_ws_connections.clear()
        _ws_turn_rate_buckets.clear()

        handler_cancelled = asyncio.Event()

        async def _slow_handle(request, system_state_context):  # type: ignore[no-untyped-def]
            try:
                await asyncio.sleep(10.0)
                raise AssertionError("unreachable: handle should have been cancelled")
            except asyncio.CancelledError:
                handler_cancelled.set()
                raise

        mock_handler = MagicMock()
        mock_handler.handle = _slow_handle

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
                "npc_engine.api.routes.dialogue.dialogue_ws.build_dialogue_handler",
                return_value=mock_handler,
            ),
            patch("npc_engine.api.routes.dialogue.dialogue_ws.get_db_session", new=_no_database),
            patch("npc_engine.api.routes.dialogue.dialogue_ws.resolve_system_state", new=AsyncMock()),
            patch("npc_engine.api.routes.dialogue.dialogue_ws.get_llm_client"),
            patch("npc_engine.api.routes.dialogue.dialogue_ws.get_llm_config"),
            patch(
                "npc_engine.api.routes.dialogue.dialogue_ws"
                ".get_dialogue_engine_model_config"
            ),
        ):
            task = asyncio.create_task(dialogue_ws(ws))
            await asyncio.sleep(_SETTLE_SECONDS)
            completed_in_time = task.done()
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

        assert completed_in_time, (
            "dialogue_ws did not complete within "
            f"{_SETTLE_SECONDS} s after client disconnect — "
            "handler.handle must be raced against websocket.receive "
            "and cancelled on disconnect (T29.3)"
        )
        assert handler_cancelled.is_set(), (
            "handler.handle was not cancelled — "
            "asyncio.create_task + asyncio.wait must race it against websocket.receive"
        )
        assert _active_ws_connections.get(_key_id(_AUTH), 0) == 0, (
            "WS slot was not released after disconnect — "
            "finally block in dialogue_ws must reach _release_ws_slot"
        )
