"""
Package: routes.admin
Layer: api
Purpose: HTTP routers for admin/designer tooling (batch ops, graph, system observability).
Public surface: batch_router, graph_router, system_router, system_v1_router.
Does NOT: define route handlers, middleware, or app lifespan.
Dependencies injected: None (re-export hub).
"""

from __future__ import annotations

from .batch import router as batch_router
from .graph import router as graph_router
from .system import router as system_router
from .system import v1_router as system_v1_router

__all__ = [
    "batch_router",
    "graph_router",
    "system_router",
    "system_v1_router",
]
