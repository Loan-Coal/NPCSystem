"""
Package: routes.world
Layer: api
Purpose: HTTP routers for world time and location hierarchy admin writes.
Public surface: clock_router, locations_admin_router.
Does NOT: define route handlers, middleware, or app lifespan.
Dependencies injected: None (re-export hub).
"""

from __future__ import annotations

from .clock import router as clock_router
from .locations import admin_router as locations_admin_router

__all__ = [
    "clock_router",
    "locations_admin_router",
]
