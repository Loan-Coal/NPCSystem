"""
Package: routes.dialogue
Layer: api
Purpose: HTTP routers for player-NPC dialogue and NPC state surface.
Public surface: dialogue_router, dialogue_ws_router, npc_state_router.
Does NOT: define route handlers, middleware, or app lifespan.
Dependencies injected: None (re-export hub).
"""

from __future__ import annotations

from .dialogue import router as dialogue_router
from .dialogue_ws import router as dialogue_ws_router
from .npc_state import router as npc_state_router

__all__ = [
    "dialogue_router",
    "dialogue_ws_router",
    "npc_state_router",
]
