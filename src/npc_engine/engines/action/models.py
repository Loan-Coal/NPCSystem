"""
Layer: engines
Purpose: Pydantic request and result models for the action dispatch surface.
         All nine action types plus the ActionResult that every handler must return.
Does NOT: perform I/O, graph writes, or LLM calls.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from npc_engine.engines.quest.quest_view import QuestView


_EVENT_TYPE_RE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")

_ID_FIELD = Field(min_length=1, max_length=128)


# ---------------------------------------------------------------------------
# Individual action types — discriminated union on ``type``
# ---------------------------------------------------------------------------


class MoveAction(BaseModel):
    """Player or NPC movement to a new location."""

    type: Literal["move"] = "move"
    location_id: str = _ID_FIELD

    model_config = ConfigDict(frozen=True, extra="forbid")


class BuyAction(BaseModel):
    """Purchase an item from an NPC."""

    type: Literal["buy"] = "buy"
    npc_id: str = _ID_FIELD
    item_id: str = _ID_FIELD
    price: int = Field(ge=1, le=1000)

    model_config = ConfigDict(frozen=True, extra="forbid")


class SellAction(BaseModel):
    """Sell an item to an NPC."""

    type: Literal["sell"] = "sell"
    npc_id: str = _ID_FIELD
    item_id: str = _ID_FIELD
    price: int = Field(ge=1, le=1000)

    model_config = ConfigDict(frozen=True, extra="forbid")


class GiveItemAction(BaseModel):
    """Give an item to an NPC without a price exchange."""

    type: Literal["give_item"] = "give_item"
    npc_id: str = _ID_FIELD
    item_id: str = _ID_FIELD

    model_config = ConfigDict(frozen=True, extra="forbid")


class ChangeRelationshipAction(BaseModel):
    """Adjust relationship dimensions between the player and an NPC."""

    type: Literal["change_relationship"] = "change_relationship"
    npc_id: str = _ID_FIELD
    trust: int = Field(default=0, ge=-15, le=15)
    fear: int = Field(default=0, ge=-15, le=15)
    affection: int = Field(default=0, ge=-15, le=15)

    model_config = ConfigDict(frozen=True, extra="forbid")

    @model_validator(mode="after")
    def _at_least_one_nonzero(self) -> "ChangeRelationshipAction":
        """Reject deltas where every dimension is zero."""
        if self.trust == 0 and self.fear == 0 and self.affection == 0:
            raise ValueError("at least one of trust, fear, affection must be non-zero")
        return self


class ChangeReputationAction(BaseModel):
    """Adjust a player's standing with a faction."""

    type: Literal["change_reputation"] = "change_reputation"
    faction_id: str = _ID_FIELD
    delta: int = Field(ge=-100, le=100)

    model_config = ConfigDict(frozen=True, extra="forbid")

    @field_validator("delta")
    @classmethod
    def _not_zero(cls, v: int) -> int:
        if v == 0:
            raise ValueError("delta must not be zero")
        return v


class ReportEventAction(BaseModel):
    """Report a world event to the engine."""

    type: Literal["report_event"] = "report_event"
    location_id: str = _ID_FIELD
    summary: str = Field(min_length=1, max_length=500)
    event_type: str
    severity: int = Field(ge=0, le=100)
    witness_ids: list[str] | None = Field(default=None, max_length=20)

    model_config = ConfigDict(frozen=True, extra="forbid")

    @field_validator("event_type")
    @classmethod
    def _valid_event_type(cls, v: str) -> str:
        if not _EVENT_TYPE_RE.match(v):
            raise ValueError("event_type must match ^[a-z][a-z0-9_]{0,39}$")
        return v


class AcceptQuestAction(BaseModel):
    """Player accepts a quest offer."""

    type: Literal["accept_quest"] = "accept_quest"
    quest_id: str = _ID_FIELD

    model_config = ConfigDict(frozen=True, extra="forbid")


class CompleteQuestAction(BaseModel):
    """Player completes a quest, optionally choosing a branching outcome."""

    type: Literal["complete_quest"] = "complete_quest"
    quest_id: str = _ID_FIELD
    choice_id: str | None = None

    model_config = ConfigDict(frozen=True, extra="forbid")


Action = Annotated[
    MoveAction
    | BuyAction
    | SellAction
    | GiveItemAction
    | ChangeRelationshipAction
    | ChangeReputationAction
    | ReportEventAction
    | AcceptQuestAction
    | CompleteQuestAction,
    Field(discriminator="type"),
]


# ---------------------------------------------------------------------------
# Top-level request
# ---------------------------------------------------------------------------


class ActionRequest(BaseModel):
    """Validated inbound action request from the game client."""

    action_id: UUID
    player_id: str = _ID_FIELD
    action: Action

    model_config = ConfigDict(frozen=True, extra="forbid")


# ---------------------------------------------------------------------------
# Result
# ---------------------------------------------------------------------------


class BalancePair(BaseModel):
    """Player and NPC balances after a currency exchange."""

    player: int
    npc: int

    model_config = ConfigDict(frozen=True)


class RelationshipDelta(BaseModel):
    """Resulting relationship dimensions after a change_relationship action."""

    trust: int
    fear: int
    affection: int

    model_config = ConfigDict(frozen=True)


class ActionResult(BaseModel):
    """Payload returned from every action handler.

    All fields except ``action_id`` and ``type`` are optional because only relevant
    handlers populate them.
    """

    action_id: UUID
    type: Literal[
        "move",
        "buy",
        "sell",
        "give_item",
        "change_relationship",
        "change_reputation",
        "report_event",
        "accept_quest",
        "complete_quest",
    ]
    event_id: str | None = None
    balances: BalancePair | None = None
    relationship: RelationshipDelta | None = None
    standing: int | None = None
    quest: QuestView | None = None
    next_quest_ids: list[str] = Field(default_factory=list)

    model_config = ConfigDict(frozen=True)


# ---------------------------------------------------------------------------
# Handler map type alias
# ---------------------------------------------------------------------------

ActionHandlerMap = dict[
    str,
    Callable[[UUID, str, Any], Awaitable[ActionResult]],
]
