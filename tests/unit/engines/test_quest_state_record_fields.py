"""
Layer: tests
Purpose: QuestStateRecord carries choices, chosen_choice_id, deliver_to_id and accepted_at_tick
    with defaults, and never carries accepted_at (graph-only, DEC-384).
"""

from __future__ import annotations

from npc_engine.engines.quest.models import QuestStateRecord
from npc_engine.engines.quest.quest_definition import QuestChoice

_BASE = {
    "quest_id": "q1",
    "player_id": "p1",
    "title": "T",
    "status": "offered",
    "objectives": [],
    "objective_progress": {},
    "item_rewards": [],
}


def test_old_shape_record_reads_back_with_defaults() -> None:
    record = QuestStateRecord(**_BASE)
    assert record.choices == []
    assert record.chosen_choice_id is None
    assert record.deliver_to_id is None
    assert record.accepted_at_tick is None


def test_record_holds_two_choices_and_new_scalars() -> None:
    choices = [QuestChoice(choice_id="c1"), QuestChoice(choice_id="c2", deliver_to_id="npc_b")]
    record = QuestStateRecord(
        **_BASE,
        choices=choices,
        chosen_choice_id="c2",
        deliver_to_id="npc_b",
        accepted_at_tick=7,
    )
    assert [c.choice_id for c in record.choices] == ["c1", "c2"]
    assert record.chosen_choice_id == "c2"
    assert record.deliver_to_id == "npc_b"
    assert record.accepted_at_tick == 7


def test_record_does_not_carry_accepted_at() -> None:
    assert "accepted_at" not in QuestStateRecord.model_fields
