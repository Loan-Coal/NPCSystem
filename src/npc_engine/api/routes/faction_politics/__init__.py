"""
Package: routes.faction_politics
Layer: api
Purpose: HTTP routers for pledges.
Public surface: pledges_router.
Does NOT: define route handlers, middleware, or app lifespan.
Dependencies injected: None (re-export hub).
"""

from __future__ import annotations

from .pledges import router as pledges_router

__all__ = [
    "pledges_router",
]
