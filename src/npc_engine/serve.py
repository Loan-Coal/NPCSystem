"""
Module: serve
Layer: api
Purpose: Process entry point — runs the public app and the admin app under one event loop.
         Each app gets its own uvicorn.Server; they share the loop so the admin routes
         read the same singleton state as the public app without a second lifespan.
Does NOT: define routes, middleware, or business logic.
Dependencies injected: npc_engine.main.create_app, npc_engine.api.router_registry.build_admin_app,
                       npc_engine.config.get_settings, uvicorn
Used by: Dockerfile CMD (python -m npc_engine.serve).
"""

from __future__ import annotations

import asyncio
import logging

import uvicorn

from npc_engine.api.router_registry import build_admin_app
from npc_engine.config import get_settings
from npc_engine.main import create_app
from npc_engine.utils.logging import configure_logging

_logger = logging.getLogger(__name__)


async def _serve() -> None:
    """Run the public and admin ASGI apps concurrently under one event loop."""
    settings = get_settings()
    configure_logging(level=settings.LOG_LEVEL)

    public_app = create_app()
    admin_app = build_admin_app(settings)

    public_config = uvicorn.Config(
        public_app,
        host="0.0.0.0",
        port=8000,
        loop="none",
        log_config=None,
    )
    admin_config = uvicorn.Config(
        admin_app,
        host="127.0.0.1",
        port=settings.ADMIN_PORT,
        loop="none",
        log_config=None,
    )

    public_server = uvicorn.Server(public_config)
    admin_server = uvicorn.Server(admin_config)

    _logger.info(
        "serve.starting public_port=8000 admin_port=%s",
        settings.ADMIN_PORT,
    )
    await asyncio.gather(
        public_server.serve(),
        admin_server.serve(),
    )


if __name__ == "__main__":
    asyncio.run(_serve())
