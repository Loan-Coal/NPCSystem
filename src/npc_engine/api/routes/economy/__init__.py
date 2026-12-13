"""
Package: routes.economy
Layer: api
Purpose: HTTP router for what an NPC sells and buys, and at what price.
Public surface: trade_offers_router.
Does NOT: define route handlers, middleware, or app lifespan.
"""

from __future__ import annotations

from npc_engine.api.routes.economy.trade_offers import router as trade_offers_router

__all__ = ["trade_offers_router"]
