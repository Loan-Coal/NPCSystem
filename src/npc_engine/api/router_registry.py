"""
Layer: api
Purpose: Register all HTTP route routers (public /v1 + admin /v1/admin) and the dashboard on the app.
         Provides build_admin_app() to construct the second ASGI app (DEC-330, T32.1a).
Does NOT: define route handlers, middleware, exception handlers, or app lifespan.
"""

from __future__ import annotations

from fastapi import FastAPI

from npc_engine.config import Settings
from npc_engine.api.dependencies_stores import get_idempotency_service
from npc_engine.api.dashboard import register_dashboard
from npc_engine.api.routes.admin import (
    batch_router,
    graph_router,
    system_router,
    system_v1_router,
)
from npc_engine.api.routes.dialogue import (
    dialogue_router,
    dialogue_ws_router,
    npc_state_router,
)
from npc_engine.api.routes.economy import trade_offers_router
from npc_engine.api.routes.faction_politics import (
    pledges_router,
)
from npc_engine.api.routes.knowledge import (
    beliefs_router,
    goals_router,
    gossip_spread_router,
    memories_router,
    rumor_trace_router,
    secrets_router,
)
from npc_engine.api.routes.action import action_router
from npc_engine.api.routes.quest import (
    player_quests_router,
    quest_generation_router,
)
from npc_engine.api.routes.social import (
    player_model_router,
    relationship_router,
    reputation_admin_router,
    reputation_graph_router,
)
from npc_engine.api.routes.setup import setup_router
from npc_engine.api.routes.world import (
    clock_router,
    locations_admin_router,
)


def _register_public_routers(app: FastAPI, settings: Settings) -> None:
    """Register the game-engine public surface under /v1/ (plus the auth-free system route).

    Args:
        app: The FastAPI application.
        settings: Runtime settings providing the /v1 prefix and feature flags.
    """
    app.include_router(setup_router)   # Auth-exempt setup routes (DEC-131, INTEG-01..03)
    app.include_router(system_router)  # Public system routes (no auth)
    app.include_router(dialogue_router, prefix=settings.API_V1_PREFIX)
    if settings.DIALOGUE_STREAM_ENABLED:
        app.include_router(dialogue_ws_router, prefix=settings.API_V1_PREFIX)
    app.include_router(npc_state_router, prefix=settings.API_V1_PREFIX)
    app.include_router(player_quests_router, prefix=settings.API_V1_PREFIX)
    app.include_router(clock_router, prefix=settings.API_V1_PREFIX)
    app.include_router(graph_router, prefix=settings.API_V1_PREFIX)
    app.include_router(reputation_graph_router, prefix=settings.API_V1_PREFIX)
    app.include_router(relationship_router, prefix=settings.API_V1_PREFIX)
    app.include_router(player_model_router, prefix=settings.API_V1_PREFIX)
    app.include_router(action_router, prefix=settings.API_V1_PREFIX)
    app.include_router(trade_offers_router, prefix=settings.API_V1_PREFIX)


def _register_admin_routers(app: FastAPI, settings: Settings) -> None:
    """Register the admin / designer-tooling surface under /v1/admin/.

    Args:
        app: The FastAPI application.
        settings: Runtime settings providing the /v1 prefix used to derive the admin prefix.
    """
    admin_prefix = f"{settings.API_V1_PREFIX}/admin"
    # SEV-14 (DEC-112): system observability moved here from the bare /v1 prefix
    # → /v1/admin/system/* (now admin-scoped). v1_router carries its own /system prefix.
    app.include_router(system_v1_router, prefix=admin_prefix)
    app.include_router(batch_router, prefix=admin_prefix)
    app.include_router(beliefs_router, prefix=admin_prefix)
    app.include_router(goals_router, prefix=admin_prefix)
    app.include_router(memories_router, prefix=admin_prefix)
    app.include_router(secrets_router, prefix=admin_prefix)
    app.include_router(reputation_admin_router, prefix=admin_prefix)
    app.include_router(quest_generation_router, prefix=admin_prefix)
    app.include_router(gossip_spread_router, prefix=admin_prefix)
    app.include_router(rumor_trace_router, prefix=admin_prefix)
    app.include_router(pledges_router, prefix=admin_prefix)
    app.include_router(locations_admin_router, prefix=admin_prefix)


def register_routers(app: FastAPI, settings: Settings) -> None:
    """Register the public route routers on the app.

    Admin routes and the designer dashboard are registered exclusively on the admin
    app built by build_admin_app() (DEC-330, DEC-348, T32.1d2).

    Args:
        app: The FastAPI application.
        settings: Runtime settings providing prefixes and feature flags.
    """
    _register_public_routers(app, settings)


def build_admin_app(settings: Settings) -> FastAPI:
    """Build the second ASGI app that serves admin routes on ADMIN_PORT (DEC-330).

    The admin app shares no lifespan — it reads the public app's app.state at
    request time via shared singleton factories.  Running two lifespans would
    start a second tick scheduler and hold a separate cache.

    Args:
        settings: Runtime settings; provides API prefix, auth key, and admin port.

    Returns:
        Configured FastAPI app with admin routers and ApiKeyMiddleware only.
    """
    from npc_engine.api.errors import register_exception_handlers
    from npc_engine.auth.middleware import ApiKeyMiddleware

    admin_app = FastAPI(title="NPC Engine Admin", version="0.1.0")
    register_exception_handlers(admin_app)
    admin_app.add_middleware(
        ApiKeyMiddleware,
        settings=settings,
        idempotency_service=get_idempotency_service(),
    )
    _register_admin_routers(admin_app, settings)
    register_dashboard(admin_app)
    admin_app.include_router(graph_router, prefix=settings.API_V1_PREFIX)
    return admin_app
