"""
schemas.py - Shared API request and response models.
Layer: api
Purpose: Shared API request and response models.

Does NOT: execute graph or LLM logic.

"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from npc_engine.api.response_models.npc_state import CharacterNode, EventNode, RelationEdge
from npc_engine.common.intent_models import TriggerType
from npc_engine.engines.dialogue.dialogue_models import (
    ActionModel,
    ActionType,
    DialogueRequest,
    DialogueResponse,
    ExpressionType,
    FacialExpressionModel,
    FrozenDialogueModel,
    RelationDeltas,
)

PlayerActionType = Literal["attack", "give_item", "steal", "help", "observe", "buy_item", "sell_item"]


class FrozenApiModel(FrozenDialogueModel):
    """Frozen base class for all API schema models.

    Inherits model_config from FrozenDialogueModel (frozen=True, extra='forbid').
    Using a named class rather than a value alias allows mypy to treat it as a
    valid base class and enables proper OpenAPI schema generation.
    """

__all__ = [
    "ActionModel",
    "ActionType",
    "DialogueRequest",
    "DialogueResponse",
    "ExpressionType",
    "FacialExpressionModel",
    "FrozenApiModel",
    "RelationDeltas",
    "PlayerActionType",
    "FrozenApiModel",
    "NPCStateResponse",
    "EmotionResponse",
    "ActionReportRequest",
    "ConversationIntentResponse",
]


class NPCStateResponse(FrozenApiModel):
    """Compact NPC state response model."""

    character: CharacterNode | None
    relations: list[RelationEdge]
    events: list[EventNode]


class EmotionResponse(FrozenApiModel):
    """Emotion response model."""

    npc_id: str
    label: str
    valence: int
    arousal: int
    updated_at: str


class ActionReportRequest(FrozenApiModel):
    """Game-reported player action against NPC."""

    player_id: str
    npc_id: str
    action_type: PlayerActionType
    intensity: int = Field(default=0, ge=0, le=100)
    counterparty_id: str | None = None
    currency_amount: int | None = Field(default=None, gt=0)
    currency_reason: str | None = None
    session_scope: str | None = None


class ConversationIntentResponse(FrozenApiModel):
    """Public API response schema for a pending NPC intent (Phase 14).

    Converted from the internal ConversationIntent model by the route handler.
    Never exposes internal node IDs or graph implementation details beyond
    those needed by the client to open the dialogue panel.
    """

    intent_id: str = Field(..., description="Unique id for marking the intent delivered.")
    npc_id: str = Field(..., description="ID of the NPC that wants to speak.")
    tick: int = Field(..., description="Game tick at which the intent was formed.")
    score: float = Field(..., description="Intent urgency score (0–1).")
    reason: str = Field(..., description="Human-readable trigger phrase.")
    trigger_type: TriggerType = Field(..., description="Trigger category: need, event, or goal.")
    trigger_ref: str = Field(..., description="ID of the triggering Need, Event, or Goal node.")

