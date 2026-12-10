"""
Layer: engines
Purpose: Builds a QuestDefinition from a quest template's completion block and slot fills.
Does NOT: call LLMs or touch the graph.
"""

from __future__ import annotations

from npc_engine.engines.quest.models import QuestObjectiveInput
from npc_engine.engines.quest.quest_definition import QuestDefinition
from npc_engine.engines.quest_generation.slot_models import QuestTemplateRecord


def build_definition(
    template: QuestTemplateRecord,
    fills_raw: dict[str, str],
    quest_giver_id: str,
) -> QuestDefinition:
    """Build the QuestDefinition for a filled template."""
    completion = template.completion
    return QuestDefinition(
        title=template.name,
        objectives=[
            QuestObjectiveInput(
                objective_id=o.objective_id,
                target_count=1,
                objective_type=o.objective_type,  # type: ignore[arg-type]
                target_id=fills_raw[o.target_slot],
            )
            for o in completion.objectives
        ],
        currency_reward=completion.currency_reward,
        deliver_to_id=quest_giver_id if completion.deliver_to_giver else None,
    )
