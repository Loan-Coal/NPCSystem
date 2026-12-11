"""
Layer: engines
Purpose: QuestChoice and QuestDefinition Pydantic models representing a quest's
    structured definition payload, plus parse_quest_definition helper.

Does NOT: execute graph writes or call LLMs.
"""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from npc_engine.engines.quest.models import (
    QuestChoice,
    QuestObjectiveInput,
    QuestRewardCurrency,
    QuestRewardItem,
    QuestStateRecord,
    QuestStatus,
)
from npc_engine.utils.errors import QuestTransitionError


class QuestDefinition(BaseModel):
    """Full structured definition of a quest, stored as a JSON string on the Quest node."""

    title: str = Field(min_length=1, max_length=200)
    objectives: list[QuestObjectiveInput] = Field(min_length=1, max_length=10)
    item_rewards: list[QuestRewardItem] = Field(default_factory=list)
    currency_reward: int | None = Field(default=None, ge=1, le=1000)
    reward_source_id: str = "system"
    deliver_to_id: str | None = None
    choices: list[QuestChoice] = Field(default_factory=list, max_length=4)

    model_config = ConfigDict(frozen=True, extra="forbid")

    @model_validator(mode="after")
    def _validate_definition(self) -> QuestDefinition:
        self._check_target_ids()
        self._check_unique_objective_ids()
        self._check_unique_choice_ids()
        self._check_deliver_target_counts()
        self._check_deliver_to_id_coverage()
        return self

    def _check_target_ids(self) -> None:
        for obj in self.objectives:
            if obj.target_id is None:
                raise ValueError(
                    f"objective '{obj.objective_id}' must have a target_id"
                )

    def _check_unique_objective_ids(self) -> None:
        seen: set[str] = set()
        for obj in self.objectives:
            if obj.objective_id in seen:
                raise ValueError(
                    f"duplicate objective_id: '{obj.objective_id}'"
                )
            seen.add(obj.objective_id)

    def _check_unique_choice_ids(self) -> None:
        seen: set[str] = set()
        for choice in self.choices:
            if choice.choice_id in seen:
                raise ValueError(
                    f"duplicate choice_id: '{choice.choice_id}'"
                )
            seen.add(choice.choice_id)

    def _check_deliver_target_counts(self) -> None:
        for obj in self.objectives:
            if obj.objective_type == "deliver" and obj.target_count != 1:
                raise ValueError(
                    f"deliver objective '{obj.objective_id}' must have target_count=1"
                )

    def _check_deliver_to_id_coverage(self) -> None:
        has_deliver = any(o.objective_type == "deliver" for o in self.objectives)
        if not has_deliver:
            return
        if self.deliver_to_id is not None:
            return
        if not self.choices:
            return
        for choice in self.choices:
            if choice.deliver_to_id is None:
                raise ValueError(
                    "deliver_to_id must be set on the quest or on every choice "
                    "when a deliver objective is present"
                )


def parse_quest_definition(raw: str | None) -> QuestDefinition | None:
    """Parse a JSON string into a QuestDefinition, returning None for null/blank.

    Args:
        raw: JSON string to parse, or None.

    Returns:
        Parsed QuestDefinition, or None when raw is None or whitespace-only.

    Raises:
        QuestTransitionError: When the string is non-blank but invalid JSON or
            fails QuestDefinition validation.
    """
    if raw is None or not raw.strip():
        return None
    try:
        data: Any = json.loads(raw)
        return QuestDefinition.model_validate(data)
    except (json.JSONDecodeError, ValueError) as exc:
        raise QuestTransitionError(
            code="QUEST_DEFINITION_INVALID",
            detail=str(exc),
        ) from exc


def state_from_definition(
    *,
    quest_id: str,
    player_id: str,
    definition: QuestDefinition,
    status: QuestStatus,
) -> QuestStateRecord:
    """Build a quest state from a definition, with every objective's progress at 0."""
    objectives = list(definition.objectives)
    return QuestStateRecord(
        quest_id=quest_id,
        player_id=player_id,
        reward_source_id=definition.reward_source_id,
        title=definition.title,
        status=status,
        objectives=objectives,
        objective_progress={o.objective_id: 0 for o in objectives},
        item_rewards=list(definition.item_rewards),
        currency_reward=(
            QuestRewardCurrency(amount=definition.currency_reward)
            if definition.currency_reward is not None
            else None
        ),
        choices=list(definition.choices),
        deliver_to_id=definition.deliver_to_id,
    )
