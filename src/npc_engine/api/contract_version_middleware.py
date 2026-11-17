"""
Module: contract_version_middleware
Layer: api
Purpose: Middleware that stamps every HTTP response with X-Contract-Version (DEC-300, DEC-324).
Does NOT: authenticate requests, log, or modify the response body.
Dependencies injected: None.
Used by: main.py
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp

from npc_engine.config import CONTRACT_VERSION

_HEADER_NAME = "X-Contract-Version"


class ContractVersionMiddleware(BaseHTTPMiddleware):
    """Add ``X-Contract-Version`` to every HTTP response.

    The value is the module-level ``CONTRACT_VERSION`` constant from ``config``.
    Clients use this header to detect when a version bump requires upgrading.
    """

    def __init__(self, app: ASGIApp) -> None:
        """Initialise with the ASGI application to wrap.

        Args:
            app: The ASGI application to wrap.
        """
        super().__init__(app)

    async def dispatch(self, request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        """Forward the request and stamp the version header on the response.

        Args:
            request: Incoming HTTP request.
            call_next: ASGI callable forwarding to the next layer.

        Returns:
            Response with ``X-Contract-Version`` header set.
        """
        response = await call_next(request)
        response.headers[_HEADER_NAME] = str(CONTRACT_VERSION)
        return response
