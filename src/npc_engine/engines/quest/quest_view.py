"""
Layer: engines
Purpose: Read-only projection of a quest's current state for embedding in ActionResult.
Does NOT: perform graph I/O or lifecycle transitions.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from npc_engine.engines.quest.models import QuestObjectiveInput, QuestStateRecord, QuestStatus


class QuestView(BaseModel):
    """Snapshot of a quest's state returned as part of an ActionResult.

    Attributes:
        quest_id: Stable quest identifier.
        title: Human-readable quest title.
        status: Current lifecycle status.
        objectives: Ordered list of objectives.
        choice_ids: Available branch-choice identifiers (empty when no branching).
        chosen_choice_id: The choice the player has already committed to, if any.
        currency_reward: Reward amount in the world's default currency, if applicable.
    """

    quest_id: str
    title: str
    status: QuestStatus
    objectives: list[QuestObjectiveInput]
    choice_ids: list[str] = []
    chosen_choice_id: str | None = None
    currency_reward: int | None = None

    model_config = ConfigDict(frozen=True, extra="forbid")


def quest_view_from_state(state: QuestStateRecord) -> QuestView:
    """Project a persisted quest state into a QuestView."""
    return QuestView(
        quest_id=state.quest_id,
        title=state.title,
        status=state.status,
        objectives=state.objectives,
        choice_ids=[c.choice_id for c in state.choices],
        chosen_choice_id=state.chosen_choice_id,
        currency_reward=state.currency_reward.amount if state.currency_reward else None,
    )
