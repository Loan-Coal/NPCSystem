"""
Module: test_output_field_coverage
Layer: tests/unit/conformance
Purpose: Every field of DialogueGeneration must be named in the Output rules section (T19.4).
Dependencies: re, npc_engine.engines.dialogue.dialogue_models, npc_engine.engines.dialogue.prompt_builder
Used by: pytest conformance suite
"""

from __future__ import annotations

import re

from npc_engine.engines.dialogue.dialogue_models import DialogueGeneration
from npc_engine.engines.dialogue.prompt_builder import build_system_prompt


def _output_rules_section(prompt: str) -> str:
    """Extract the Output rules block from the rendered system prompt."""
    match = re.search(r"Output rules:(.*)", prompt, re.DOTALL)
    assert match, "No 'Output rules:' section found in rendered system prompt"
    return match.group(1)


def test_every_dialogue_generation_field_named_in_output_rules() -> None:
    """Every field of DialogueGeneration must be named in the Output rules section.

    Before T19.4, facial_expression and mood_update had zero guidance; this test
    ensures that gap cannot reopen.
    """
    prompt = build_system_prompt()
    output_section = _output_rules_section(prompt)
    field_names = list(DialogueGeneration.model_fields.keys())
    missing = [name for name in field_names if name not in output_section]
    assert not missing, (
        f"DialogueGeneration fields with no Output rules guidance: {missing}"
    )
