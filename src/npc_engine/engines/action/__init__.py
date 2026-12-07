"""
Package: action
Layer: engines
Purpose: Action request models, result types, and ActionService for safe idempotent action dispatch.
Does NOT: perform graph I/O directly; delegates to injected handlers.
Public surface: ActionRequest, ActionResult, Action, ActionService, ActionHandlerMap.
"""

from __future__ import annotations

from npc_engine.engines.action.models import (
    Action,
    ActionRequest,
    ActionResult,
    ActionHandlerMap,
    AcceptQuestAction,
    BuyAction,
    ChangeRelationshipAction,
    ChangeReputationAction,
    CompleteQuestAction,
    GiveItemAction,
    MoveAction,
    ReportEventAction,
    SellAction,
)
from npc_engine.engines.action.action_service import ActionService

__all__ = [
    "AcceptQuestAction",
    "Action",
    "ActionHandlerMap",
    "ActionRequest",
    "ActionResult",
    "ActionService",
    "BuyAction",
    "ChangeRelationshipAction",
    "ChangeReputationAction",
    "CompleteQuestAction",
    "GiveItemAction",
    "MoveAction",
    "ReportEventAction",
    "SellAction",
]
