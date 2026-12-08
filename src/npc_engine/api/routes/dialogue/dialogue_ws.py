"""
dialogue_ws.py - WebSocket endpoint for streamed dialogue token events.
Layer: api
Purpose: Stream dialogue token chunks over a WebSocket, capping concurrent
         connections per API key to prevent unmetered LLM amplification.
         After the first-turn done message, enters an idle drain loop that
         pushes proactive NPC lines from the shared ProactiveQueue (F1.2).
Does NOT: mutate relation or emotion state directly.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
from collections.abc import Iterator
import re
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from npc_engine.api.rate_limit import _TokenBucket
from npc_engine.api.dependencies import (
    build_dialogue_handler,
    get_db_session,
    get_llm_client,
    get_llm_config,
)
from npc_engine.api.dependencies_engines import get_pricing_engine, get_proactive_queue
from npc_engine.api.dependencies_infra import get_dialogue_engine_model_config
from npc_engine.api.routes.dialogue.ws_frames import (
    DoneFrame,
    ErrorFrame,
    ProactiveLineFrame,
    TokenFrame,
)
from npc_engine.api.schemas import DialogueRequest, DialogueResponse
from npc_engine.auth.api_key import resolve_scope_from_authorization
from npc_engine.config import get_settings
from npc_engine.engines.dialogue.dialogue_handler import DialogueHandler
from npc_engine.engines.dialogue.system_state_context import resolve_system_state
from npc_engine.engines.proactive_dialogue.models import ProactiveLine
from npc_engine.engines.proactive_dialogue.proactive_queue import ProactiveQueue
from npc_engine.api.errors.llm_error_codes import llm_error_code
from npc_engine.utils.errors import AuthError, GraphUnavailableError, LLMRequestError, LLMTimeoutError
from npc_engine.utils.logging import get_logger


router = APIRouter()
logger = get_logger(__name__)

# Seconds to sleep between consecutive drain-queue polls in the idle loop.
# Short enough to feel responsive; long enough not to busy-spin the event loop.
PROACTIVE_DRAIN_POLL_SECONDS: float = 0.5

# Maximum number of concurrent WebSocket connections allowed per API key.
# Requests that would exceed this cap are rejected before accepting the socket,
# preventing per-frame LLM calls from being used as an unmetered amplification vector.
MAX_WS_CONNECTIONS_PER_KEY: int = 5

# WebSocket close code sent when the per-key dialogue turn rate limit is exceeded.
# 1008 = Policy Violation (RFC 6455), matching the existing connection-cap close code.
WS_TURN_RATE_LIMIT_CLOSE_CODE: int = 1008


def check_ws_connection_limit(current_count: int) -> bool:
    """Return True when a new WS connection may be opened for a given key.

    Args:
        current_count: Number of active WebSocket connections for this key.

    Returns:
        True when current_count is below MAX_WS_CONNECTIONS_PER_KEY.
    """
    return current_count < MAX_WS_CONNECTIONS_PER_KEY


# Active WebSocket connection counts keyed by a hash of the API key, guarded by a
# lock so the check-and-increment is atomic (L1-01: the cap was previously defined
# but never enforced at the endpoint).
_active_ws_connections: dict[str, int] = {}
_ws_connections_lock = asyncio.Lock()

# Per-key token buckets for the per-turn dialogue throughput limit.
# Keyed by the same SHA-256 key_id as _active_ws_connections so the two accounting
# structures are always aligned. Created lazily on first turn from each key.
_ws_turn_rate_buckets: dict[str, _TokenBucket] = {}
_ws_turn_rate_lock = asyncio.Lock()


def _ws_key_id(authorization: str) -> str:
    """Return a non-reversible per-key identity (SHA-256) for connection accounting."""
    return hashlib.sha256(authorization.encode("utf-8")).hexdigest()


async def _acquire_ws_slot(key_id: str) -> bool:
    """Atomically reserve a connection slot for key_id; False when already at cap."""
    async with _ws_connections_lock:
        current = _active_ws_connections.get(key_id, 0)
        if not check_ws_connection_limit(current):
            return False
        _active_ws_connections[key_id] = current + 1
        return True


async def _release_ws_slot(key_id: str) -> None:
    """Release one previously-acquired connection slot for key_id."""
    async with _ws_connections_lock:
        remaining = _active_ws_connections.get(key_id, 0) - 1
        if remaining > 0:
            _active_ws_connections[key_id] = remaining
        else:
            _active_ws_connections.pop(key_id, None)


async def _consume_ws_turn_rate(key_id: str, settings: Any) -> bool:
    """Consume one token from the per-key dialogue turn rate bucket.

    Creates the bucket on first access using the current settings values.
    Returns True when the turn is within the allowed rate; False when throttled.

    Args:
        key_id: Non-reversible key identity (SHA-256) used to look up the bucket.
        settings: Application settings supplying rate and burst parameters.

    Returns:
        True when the turn may proceed; False when the per-key rate is exceeded.
    """
    async with _ws_turn_rate_lock:
        if key_id not in _ws_turn_rate_buckets:
            _ws_turn_rate_buckets[key_id] = _TokenBucket(
                rate=settings.WS_DIALOGUE_RATE_LIMIT_TURNS_PER_SECOND,
                capacity=float(settings.WS_DIALOGUE_RATE_LIMIT_TURNS_BURST),
            )
        return _ws_turn_rate_buckets[key_id].consume()


async def _gate_ws_turn(
    websocket: WebSocket, settings: Any, authorization: str
) -> str | None:
    """Check auth, rate limit, and connection cap for an incoming WS turn.

    Closes the socket and returns None if any check fails.  Returns the
    opaque key_id (and an acquired connection slot) on success.

    Args:
        websocket: Incoming WebSocket connection (not yet accepted).
        settings: Application settings for rate and cap parameters.
        authorization: Raw Authorization header value from the request.

    Returns:
        Non-reversible key_id string when the turn is admitted; None when
        the connection was closed and the caller should return immediately.
    """
    try:
        resolve_scope_from_authorization(authorization=authorization, settings=settings)
    except AuthError:
        await websocket.close(code=1008)
        return None

    key_id = _ws_key_id(authorization)

    if not await _consume_ws_turn_rate(key_id, settings):
        logger.warning("ws_turn_rate_limit_reached", extra={"key_id": key_id[:8]})
        await websocket.close(code=WS_TURN_RATE_LIMIT_CLOSE_CODE)
        return None

    if not await _acquire_ws_slot(key_id):
        logger.warning("ws_connection_cap_reached", extra={"max": MAX_WS_CONNECTIONS_PER_KEY})
        await websocket.close(code=1008)
        return None

    return key_id



def _iter_token_chunks(text: str) -> Iterator[str]:
    """Split text into non-empty word chunks while preserving trailing whitespace."""

    for match in re.finditer(r"\S+\s*", text):
        chunk = match.group(0)
        if chunk != "":
            yield chunk


async def push_proactive_line(ws: WebSocket, line: ProactiveLine) -> None:
    """Send a proactive_line push message over an open WebSocket connection.

    This is a standalone helper used by the idle drain loop and any future
    caller that holds an open WebSocket and a ProactiveLine.  It does NOT
    modify the existing dialogue WS handler first-turn flow.

    Args:
        ws: The already-accepted WebSocket connection to push to.
        line: ProactiveLine produced by ProactiveDialogueEngine.generate_line.
    """
    await ws.send_json(ProactiveLineFrame.from_line(line).model_dump())


async def drain_proactive_lines(
    ws: WebSocket,
    queue: ProactiveQueue,
    recipient_id: str,
) -> int:
    """Drain all queued proactive lines for *recipient_id* and push them to *ws*.

    Pops lines atomically from the queue and calls ``push_proactive_line`` for
    each one.  Safe to call repeatedly (returns 0 when nothing is buffered).
    Extracted as a standalone helper so tests can drive it without a live WS.

    Args:
        ws: Open WebSocket connection to the target player.
        queue: Shared ProactiveQueue holding buffered lines.
        recipient_id: Player ID to drain (matches the key used by ``enqueue``).

    Returns:
        Number of lines pushed in this call (0 when the queue was empty).
    """
    lines = queue.drain(recipient_id)
    for line in lines:
        await push_proactive_line(ws, line)
    return len(lines)


async def _poll_for_disconnect(websocket: WebSocket, timeout: float) -> bool:
    """Wait up to *timeout* seconds for a message from the client.

    Returns True when the client has sent a disconnect signal; False when the
    poll window expired without any message.  Propagates WebSocketDisconnect
    so the caller's outer exception handler can release the connection slot.

    Args:
        websocket: The open WebSocket connection to poll.
        timeout: Maximum seconds to wait for a client message.

    Returns:
        True when a websocket.disconnect message was received; False on timeout.

    Raises:
        WebSocketDisconnect: When the client closes the connection.
    """
    try:
        msg = await asyncio.wait_for(websocket.receive(), timeout=timeout)
        return msg.get("type") == "websocket.disconnect"
    except asyncio.TimeoutError:
        return False


async def _await_handle_or_disconnect(
    handle_task: "asyncio.Task[Any]",
    websocket: WebSocket,
) -> Any:
    """Race the handle task against a disconnect probe from the client.

    Creates a concurrent probe that calls ``websocket.receive()``.  If the
    probe resolves first (client disconnected), the handle task is cancelled
    and ``WebSocketDisconnect`` is raised.  Otherwise the probe is cancelled
    and the handle result is returned.  Cleanup suppresses all exceptions so
    cancelled teardown never masks the disconnect signal (T29.3).

    Args:
        handle_task: Scheduled handler coroutine task.
        websocket: Open WebSocket connection to monitor for disconnect.

    Returns:
        Handler result when it completes before the client disconnects.

    Raises:
        WebSocketDisconnect: When the client disconnects before the handler finishes.
        Exception: Any exception raised by the handler task (via handle_task.result()).
    """
    disconnect_task = asyncio.create_task(websocket.receive())
    done, _pending = await asyncio.wait(
        [handle_task, disconnect_task],
        return_when=asyncio.FIRST_COMPLETED,
    )
    if disconnect_task in done:
        handle_task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await handle_task
        raise WebSocketDisconnect()
    disconnect_task.cancel()
    with contextlib.suppress(asyncio.CancelledError, Exception):
        await disconnect_task
    return handle_task.result()


async def _handle_with_state(handler: DialogueHandler, request: DialogueRequest, world_id: str) -> DialogueResponse:
    """Run the turn with the same live trade and quest facts as POST /dialogue."""
    async with contextlib.asynccontextmanager(get_db_session)() as session:
        state = await resolve_system_state(
            session=session, npc_id=request.npc_id, player_id=request.player_id, pricing_engine=get_pricing_engine(),
            world_id=world_id,
        )
    return await handler.handle(request=request, system_state_context=state)


async def _run_first_turn(websocket: WebSocket, settings: Any) -> str:
    """Execute the first-turn dialogue exchange and return the player_id.

    Receives one JSON payload, builds and runs the dialogue handler, streams
    token chunks, and sends the ``done`` message.  The handler is run as a
    concurrent task raced against a disconnect probe (see
    ``_await_handle_or_disconnect``) so a client that drops during the LLM
    call does not hold its slot or consume further tokens (T29.3).

    Args:
        websocket: Accepted WebSocket connection.
        settings: Application settings (already resolved by the caller).

    Returns:
        player_id extracted from the validated DialogueRequest.

    Raises:
        WebSocketDisconnect: If the client disconnects during the turn.
        Exception: Any other error from the handler (re-raised to the caller).
    """
    payload = await websocket.receive_json()
    request = DialogueRequest.model_validate(payload)
    engine_model_config = get_dialogue_engine_model_config()
    handler = build_dialogue_handler(
        settings=settings,
        llm_client=get_llm_client(settings=settings, engine_model_config=engine_model_config),
        llm_config=get_llm_config(),
        engine_model_config=engine_model_config,
    )
    handle_task = asyncio.create_task(_handle_with_state(handler, request, settings.WORLD_ID))
    final_response = await _await_handle_or_disconnect(handle_task, websocket)
    for chunk in _iter_token_chunks(final_response.npc_response):
        await websocket.send_json(TokenFrame(data=chunk).model_dump())
    await websocket.send_json(DoneFrame.from_response(final_response).model_dump(mode="json"))
    return request.player_id


@router.websocket("/ws/dialogue")
async def dialogue_ws(websocket: WebSocket) -> None:
    """Stream token chunks for a dialogue request payload.

    Phase 1: receive JSON payload, stream token chunks, send done.
    Phase 2 (idle drain): poll the ProactiveQueue and push NPC-initiated lines
    until the client disconnects.
    """
    settings = get_settings()
    authorization = websocket.headers.get("Authorization", "")
    key_id = await _gate_ws_turn(websocket, settings, authorization)
    if key_id is None:
        return

    await websocket.accept()
    try:
        player_id = await _run_first_turn(websocket, settings)
        proactive_queue = get_proactive_queue()
        while True:
            await drain_proactive_lines(websocket, proactive_queue, player_id)
            if await _poll_for_disconnect(websocket, PROACTIVE_DRAIN_POLL_SECONDS):
                raise WebSocketDisconnect()
    except WebSocketDisconnect:
        return
    except (LLMTimeoutError, LLMRequestError) as error:
        code = llm_error_code(error)
        logger.error("ws_llm_error", extra={"code": code, "detail": str(error)})
        await websocket.send_json(ErrorFrame(data=code).model_dump())
        await websocket.close(code=1011)
    except GraphUnavailableError as error:
        logger.error("ws_graph_unavailable", extra={"detail": str(error)})
        await websocket.send_json(ErrorFrame(data="graph_unavailable").model_dump())
        await websocket.close(code=1011)
    except Exception as error:
        logger.exception("ws_dialogue_error", extra={"detail": str(error)})
        await websocket.send_json(ErrorFrame(data="internal_error").model_dump())
        await websocket.close(code=1011)
    finally:
        await _release_ws_slot(key_id)
