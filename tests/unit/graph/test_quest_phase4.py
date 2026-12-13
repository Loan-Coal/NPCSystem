"""
test_quest_phase4.py - Unit tests for Phase 4 quest lifecycle layer.

Covers:
- QuestObjectiveInput: new objective_type and target_id fields
- is_trusted_reward_source: accepts any non-empty string (NPC IDs)

Does NOT: touch the HTTP API, Redis, or the Pygame display.
"""

from __future__ import annotations

import unittest

import pytest
from pydantic import ValidationError

from npc_engine.engines.quest.models import QuestObjectiveInput
from npc_engine.engines.quest.quest_engine_helpers import is_trusted_reward_source


# ---------------------------------------------------------------------------
# QuestObjectiveInput — new fields
# ---------------------------------------------------------------------------

class TestQuestObjectiveInputFields(unittest.TestCase):
    def test_defaults(self) -> None:
        obj = QuestObjectiveInput(objective_id="o1", target_count=1)
        assert obj.objective_type == "deliver"
        assert obj.target_id is None

    def test_explicit_deliver(self) -> None:
        obj = QuestObjectiveInput(
            objective_id="o1",
            target_count=1,
            objective_type="deliver",
            target_id="ancient_amulet",
        )
        assert obj.target_id == "ancient_amulet"

    def test_other_types(self) -> None:
        for t in ("kill", "visit", "talk"):
            obj = QuestObjectiveInput(objective_id="o1", target_count=1, objective_type=t)  # type: ignore[arg-type]
            assert obj.objective_type == t

    def test_frozen(self) -> None:
        obj = QuestObjectiveInput(objective_id="o1", target_count=1)
        with pytest.raises(ValidationError, match="Instance is frozen"):
            obj.objective_id = "changed"  # type: ignore[misc]


# ---------------------------------------------------------------------------
# is_trusted_reward_source — extended to allow NPC IDs
# ---------------------------------------------------------------------------

class TestIsTrustedRewardSource(unittest.TestCase):
    def test_system(self) -> None:
        assert is_trusted_reward_source("system") is True

    def test_npc_id(self) -> None:
        assert is_trusted_reward_source("aldric_merchant") is True

    def test_empty_string(self) -> None:
        assert is_trusted_reward_source("") is False

    def test_arbitrary_character_id(self) -> None:
        assert is_trusted_reward_source("captain_sorn") is True
