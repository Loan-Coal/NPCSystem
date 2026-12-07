"""
quest.__init__.py - Quest engine namespace for lifecycle orchestration and reward routing.
Layer: engines
Purpose: Quest lifecycle orchestration (offer → accept → progress → evaluate → reward)
         and reward routing.
Public surface: (list re-exports here)

Does NOT: define quest state transition behavior.

"""

from __future__ import annotations

from npc_engine.engines.quest.quest_definition import (
    QuestChoice,
    QuestDefinition,
    parse_quest_definition,
)

__all__ = ["QuestChoice", "QuestDefinition", "parse_quest_definition"]
