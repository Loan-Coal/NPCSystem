"""
Layer: tests/unit
Purpose: Pins build_definition and the template completion block: both shipped templates,
    reward source, and the loader's rejection of a missing completion block.
Does NOT: call LLMs or touch the graph.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from npc_engine.engines.quest_generation.definition_builder import build_definition
from npc_engine.engines.quest_generation.slot_models import QuestTemplateRecord
from npc_engine.engines.quest_generation.template_loader import load_templates

_TEMPLATES_DIR = (
    Path(__file__).resolve().parents[4]
    / "src" / "npc_engine" / "prompts" / "quest_generation" / "templates"
)


def _template(template_id: str) -> QuestTemplateRecord:
    return next(t for t in load_templates(_TEMPLATES_DIR) if t.id == template_id)


def test_fetch_item_definition_delivers_item_to_giver() -> None:
    definition = build_definition(_template("fetch_item_v1"), {"item": "item_9"}, "giver_1")
    assert definition.title == "Fetch Item"
    assert [(o.objective_id, o.objective_type, o.target_id) for o in definition.objectives] == [
        ("deliver_item", "deliver", "item_9")
    ]
    assert definition.deliver_to_id == "giver_1"
    assert definition.currency_reward == 10
    assert definition.reward_source_id == "system"


def test_escort_definition_has_visit_and_talk_objectives() -> None:
    fills = {"target": "npc_2", "destination": "loc_3"}
    definition = build_definition(_template("escort_npc_v1"), fills, "guard_1")
    assert definition.title == "Escort NPC"
    assert [(o.objective_id, o.objective_type, o.target_id) for o in definition.objectives] == [
        ("reach_destination", "visit", "loc_3"),
        ("talk_to_target", "talk", "npc_2"),
    ]
    assert definition.deliver_to_id is None
    assert definition.currency_reward == 25
    assert definition.reward_source_id == "system"


def test_loader_templates_carry_completion_block() -> None:
    fetch = _template("fetch_item_v1").completion
    assert fetch.deliver_to_giver is True
    assert fetch.currency_reward == 10
    assert [o.target_slot for o in fetch.objectives] == ["item"]
    escort = _template("escort_npc_v1").completion
    assert escort.deliver_to_giver is False
    assert escort.currency_reward == 25


def test_loader_rejects_template_without_completion(tmp_path: Path) -> None:
    (tmp_path / "nocomp.yaml").write_text(
        "id: nocomp_v1\nname: No Completion\narchetype: merchant\nseverity: 10\n"
        "slot_definitions:\n  - name: item\n    node_type: item\n    required: true\n"
        "description_template: 'Get {item}.'\nreward_template: '5 gold'\n"
    )
    with pytest.raises(ValueError, match="completion"):
        load_templates(tmp_path)


def test_loader_rejects_optional_slot_as_target_slot(tmp_path: Path) -> None:
    (tmp_path / "opt.yaml").write_text(
        "id: opt_v1\nname: Opt\narchetype: merchant\nseverity: 10\n"
        "slot_definitions:\n  - name: item\n    node_type: item\n    required: true\n"
        "  - name: place\n    node_type: location\n    required: false\n"
        "description_template: 'Get {item}.'\nreward_template: '5 gold'\n"
        "completion:\n  objectives:\n"
        "    - objective_id: go\n      objective_type: visit\n      target_slot: place\n"
        "  currency_reward: 5\n"
    )
    with pytest.raises(ValueError, match="target_slot"):
        load_templates(tmp_path)
