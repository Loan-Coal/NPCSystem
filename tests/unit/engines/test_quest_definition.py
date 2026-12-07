"""
Layer: tests/unit
Purpose: Unit tests for engines/quest/quest_definition.py — QuestChoice,
    QuestDefinition, and parse_quest_definition validation rules.

Does NOT: touch Neo4j, the LLM, or HTTP routes.
"""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from npc_engine.engines.quest.quest_definition import (
    QuestChoice,
    QuestDefinition,
    parse_quest_definition,
)
from npc_engine.engines.quest.models import QuestObjectiveInput, QuestRewardItem
from npc_engine.utils.errors import QuestTransitionError


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _obj(
    objective_id: str = "obj1",
    objective_type: str = "deliver",
    target_id: str = "item_herb",
    target_count: int = 1,
) -> dict:
    return {
        "objective_id": objective_id,
        "objective_type": objective_type,
        "target_id": target_id,
        "target_count": target_count,
    }


def _minimal_definition(**overrides) -> dict:
    base: dict = {
        "title": "Gather Herbs",
        "objectives": [_obj()],
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# QuestChoice
# ---------------------------------------------------------------------------

class TestQuestChoice:
    def test_minimal_happy_path(self) -> None:
        c = QuestChoice(choice_id="choice_a")
        assert c.choice_id == "choice_a"
        assert c.reputation_delta == 0
        assert c.faction_id is None

    def test_choice_id_too_short(self) -> None:
        with pytest.raises(ValidationError):
            QuestChoice(choice_id="")

    def test_choice_id_too_long(self) -> None:
        with pytest.raises(ValidationError):
            QuestChoice(choice_id="x" * 65)

    def test_currency_reward_range_low(self) -> None:
        with pytest.raises(ValidationError):
            QuestChoice(choice_id="c1", currency_reward=0)

    def test_currency_reward_range_high(self) -> None:
        with pytest.raises(ValidationError):
            QuestChoice(choice_id="c1", currency_reward=1001)

    def test_reputation_delta_range(self) -> None:
        with pytest.raises(ValidationError):
            QuestChoice(choice_id="c1", reputation_delta=101)
        with pytest.raises(ValidationError):
            QuestChoice(choice_id="c1", reputation_delta=-101)

    def test_nonzero_reputation_delta_requires_faction_id(self) -> None:
        with pytest.raises(ValidationError, match="faction_id"):
            QuestChoice(choice_id="c1", reputation_delta=10)

    def test_nonzero_reputation_delta_with_faction_id_valid(self) -> None:
        c = QuestChoice(choice_id="c1", reputation_delta=10, faction_id="f1")
        assert c.reputation_delta == 10
        assert c.faction_id == "f1"

    def test_zero_reputation_delta_no_faction_ok(self) -> None:
        c = QuestChoice(choice_id="c1", reputation_delta=0)
        assert c.faction_id is None

    def test_extra_fields_forbidden(self) -> None:
        with pytest.raises(ValidationError):
            QuestChoice(choice_id="c1", unknown_field="x")

    def test_frozen(self) -> None:
        c = QuestChoice(choice_id="c1")
        with pytest.raises((ValidationError, AttributeError, TypeError)):
            c.choice_id = "other"  # type: ignore[misc]


# ---------------------------------------------------------------------------
# QuestDefinition — happy path
# ---------------------------------------------------------------------------

class TestQuestDefinitionHappyPath:
    def test_minimal_definition(self) -> None:
        d = QuestDefinition(**_minimal_definition())
        assert d.title == "Gather Herbs"
        assert len(d.objectives) == 1
        assert d.choices == []
        assert d.item_rewards == []
        assert d.reward_source_id == "system"

    def test_full_definition(self) -> None:
        d = QuestDefinition(
            title="Epic Quest",
            objectives=[_obj("o1"), _obj("o2", target_id="item_sword", objective_type="kill", target_count=3)],
            item_rewards=[{"item_id": "sword", "quantity": 1}],
            currency_reward=100,
            reward_source_id="merchant_joe",
            deliver_to_id="npc_elder",
            choices=[],
        )
        assert d.currency_reward == 100
        assert d.deliver_to_id == "npc_elder"

    def test_choices_with_deliver_to_on_quest(self) -> None:
        d = QuestDefinition(
            title="Choose Your Path",
            objectives=[_obj()],
            deliver_to_id="npc_elder",
            choices=[
                QuestChoice(choice_id="choice_a"),
                QuestChoice(choice_id="choice_b"),
            ],
        )
        assert len(d.choices) == 2

    def test_choices_with_deliver_to_on_every_choice(self) -> None:
        d = QuestDefinition(
            title="Choose Your Path",
            objectives=[_obj()],
            choices=[
                QuestChoice(choice_id="choice_a", deliver_to_id="npc_a"),
                QuestChoice(choice_id="choice_b", deliver_to_id="npc_b"),
            ],
        )
        assert len(d.choices) == 2

    def test_json_round_trip(self) -> None:
        raw = QuestDefinition(**_minimal_definition())
        serialized = raw.model_dump_json()
        restored = QuestDefinition.model_validate_json(serialized)
        assert restored == raw

    def test_json_dict_round_trip(self) -> None:
        payload = _minimal_definition()
        d = QuestDefinition(**payload)
        d2 = QuestDefinition.model_validate(json.loads(d.model_dump_json()))
        assert d2.title == d.title


# ---------------------------------------------------------------------------
# QuestDefinition — validation failures
# ---------------------------------------------------------------------------

class TestQuestDefinitionValidation:
    def test_title_too_short(self) -> None:
        with pytest.raises(ValidationError):
            QuestDefinition(**_minimal_definition(title=""))

    def test_title_too_long(self) -> None:
        with pytest.raises(ValidationError):
            QuestDefinition(**_minimal_definition(title="x" * 201))

    def test_objectives_empty(self) -> None:
        with pytest.raises(ValidationError):
            QuestDefinition(**_minimal_definition(objectives=[]))

    def test_objectives_too_many(self) -> None:
        with pytest.raises(ValidationError):
            QuestDefinition(**_minimal_definition(
                objectives=[_obj(f"o{i}", target_id="t") for i in range(11)]
            ))

    def test_objective_missing_target_id(self) -> None:
        with pytest.raises(ValidationError, match="target_id"):
            QuestDefinition(
                title="Test",
                objectives=[{"objective_id": "o1", "objective_type": "deliver", "target_count": 1}],
            )

    def test_duplicate_objective_ids(self) -> None:
        with pytest.raises(ValidationError, match="duplicate"):
            QuestDefinition(
                title="Test",
                objectives=[_obj("obj1"), _obj("obj1")],
            )

    def test_duplicate_choice_ids(self) -> None:
        with pytest.raises(ValidationError, match="duplicate"):
            QuestDefinition(
                title="Test",
                objectives=[_obj()],
                deliver_to_id="npc_elder",
                choices=[
                    QuestChoice(choice_id="c1"),
                    QuestChoice(choice_id="c1"),
                ],
            )

    def test_too_many_choices(self) -> None:
        with pytest.raises(ValidationError):
            QuestDefinition(
                title="Test",
                objectives=[_obj()],
                deliver_to_id="npc_elder",
                choices=[QuestChoice(choice_id=f"c{i}") for i in range(5)],
            )

    def test_deliver_objective_target_count_must_be_one(self) -> None:
        with pytest.raises(ValidationError, match="target_count"):
            QuestDefinition(
                title="Test",
                objectives=[_obj(target_count=2)],
            )

    def test_deliver_objective_needs_deliver_to_on_quest(self) -> None:
        with pytest.raises(ValidationError, match="deliver_to_id"):
            QuestDefinition(
                title="Test",
                objectives=[_obj()],
                choices=[QuestChoice(choice_id="c1")],
            )

    def test_deliver_objective_needs_deliver_to_on_all_choices(self) -> None:
        with pytest.raises(ValidationError, match="deliver_to_id"):
            QuestDefinition(
                title="Test",
                objectives=[_obj()],
                choices=[
                    QuestChoice(choice_id="c1", deliver_to_id="npc_a"),
                    QuestChoice(choice_id="c2"),
                ],
            )

    def test_currency_reward_range_low(self) -> None:
        with pytest.raises(ValidationError):
            QuestDefinition(**_minimal_definition(deliver_to_id="npc", currency_reward=0))

    def test_currency_reward_range_high(self) -> None:
        with pytest.raises(ValidationError):
            QuestDefinition(**_minimal_definition(deliver_to_id="npc", currency_reward=1001))

    def test_extra_fields_forbidden(self) -> None:
        with pytest.raises(ValidationError):
            QuestDefinition(**_minimal_definition(unknown_field="x"))


# ---------------------------------------------------------------------------
# parse_quest_definition
# ---------------------------------------------------------------------------

class TestParseQuestDefinition:
    def test_none_input_returns_none(self) -> None:
        assert parse_quest_definition(None) is None

    def test_blank_string_returns_none(self) -> None:
        assert parse_quest_definition("   ") is None

    def test_valid_json_string_returns_definition(self) -> None:
        payload = {
            "title": "Gather Herbs",
            "objectives": [_obj()],
        }
        result = parse_quest_definition(json.dumps(payload))
        assert result is not None
        assert result.title == "Gather Herbs"

    def test_invalid_json_raises_quest_transition_error(self) -> None:
        with pytest.raises(QuestTransitionError) as exc_info:
            parse_quest_definition("not_json")
        assert exc_info.value.code == "QUEST_DEFINITION_INVALID"

    def test_invalid_definition_raises_quest_transition_error(self) -> None:
        payload = json.dumps({"title": "", "objectives": []})
        with pytest.raises(QuestTransitionError) as exc_info:
            parse_quest_definition(payload)
        assert exc_info.value.code == "QUEST_DEFINITION_INVALID"
