"""
Module: body_size_limit
Layer: api
Purpose: Pure-ASGI middleware that rejects HTTP request bodies exceeding the configured cap.
         Checks Content-Length first; when absent, pre-reads the streaming body before the
         application sees any bytes. WebSocket frames are out of scope (D01-001, T37.3).
Does NOT: inspect auth headers, modify responses, or touch WebSocket frames.
Dependencies injected: max_bytes passed to constructor from Settings.MAX_REQUEST_BODY_BYTES.
Used by: main.py
"""

from __future__ import annotations

import json

from starlette.types import ASGIApp, Message, Receive, Scope, Send

_HTTP_TOO_LARGE = 413
_ERROR_CODE = "REQUEST_ENTITY_TOO_LARGE"
_ERROR_MESSAGE = "Request body exceeds the maximum allowed size."


async def _send_413(send: Send, max_bytes: int) -> None:
    """Emit a 413 JSON response without forwarding to the application.

    Args:
        send: ASGI send callable for the current connection.
        max_bytes: The cap in bytes, included in the error message.
    """
    body = json.dumps(
        {
            "error": {
                "code": _ERROR_CODE,
                "message": f"{_ERROR_MESSAGE} Maximum: {max_bytes} bytes.",
                "details": [],
            }
        }
    ).encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": _HTTP_TOO_LARGE,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("utf-8")),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


class BodySizeLimitMiddleware:
    """Pure-ASGI middleware that returns 413 when the HTTP request body is too large.

    Checks Content-Length first (O(1) fast path). When that header is absent or
    below the limit, pre-reads the streaming body chunks and rejects them before
    the application sees any bytes. WebSocket and lifespan scopes pass through.
    """

    def __init__(self, app: ASGIApp, *, max_bytes: int) -> None:
        """Initialise with the ASGI application and byte cap.

        Args:
            app: ASGI application to wrap.
            max_bytes: Maximum request body size in bytes; exceeding returns 413.
        """
        self._app = app
        self._max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Check body size before forwarding HTTP requests.

        Non-HTTP scopes (websocket, lifespan) pass through unchanged.

        Args:
            scope: ASGI connection scope.
            receive: ASGI receive callable.
            send: ASGI send callable.
        """
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        # Fast path: Content-Length header present and parseable as a decimal integer.
        for name, value in scope.get("headers", []):
            if name.lower() == b"content-length":
                cl_str = value.decode("ascii", errors="ignore").strip()
                if cl_str.isdecimal() and int(cl_str) > self._max_bytes:
                    await _send_413(send, self._max_bytes)
                    return
                break

        # Streaming path: pre-read body chunks and replay if within limit
        buffered: list[Message] = []
        seen = 0

        while True:
            message: Message = await receive()
            buffered.append(message)
            if message.get("type") == "http.request":
                seen += len(message.get("body", b""))
                if seen > self._max_bytes:
                    await _send_413(send, self._max_bytes)
                    return
                if not message.get("more_body", False):
                    break
            else:
                # http.disconnect or unknown — stop accumulating
                break

        idx = 0

        async def _replay_receive() -> Message:
            nonlocal idx
            if idx < len(buffered):
                msg = buffered[idx]
                idx += 1
                return msg
            return await receive()

        await self._app(scope, _replay_receive, send)
