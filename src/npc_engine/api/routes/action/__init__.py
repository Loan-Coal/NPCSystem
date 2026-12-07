"""
Package: routes.action
Layer: api
Purpose: Exports the action router for registration on the public app.
Does NOT: define route handlers — those live in action.py.
Public surface: action_router.
"""

from __future__ import annotations

from npc_engine.api.routes.action.action import router as action_router

__all__ = ["action_router"]
