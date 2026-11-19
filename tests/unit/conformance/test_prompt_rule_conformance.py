"""
Module: test_prompt_rule_conformance
Layer: tests/unit/conformance
Purpose: Conformance tests for dialogue prompt rule numbering and trigger hygiene (DEC-305, DEC-306).
Dependencies: re, collections, pathlib, npc_engine.engines.dialogue.prompt_builder
Used by: pytest conformance suite
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from npc_engine.engines.dialogue.prompt_builder import build_system_prompt

_PROMPTS_DIR = (
    Path(__file__).resolve().parents[3]
    / "src"
    / "npc_engine"
    / "prompts"
    / "dialogue"
)


def test_no_duplicate_rule_numbers_in_system_prompt() -> None:
    """No rule number must appear twice in the rendered system prompt.

    Both system_v1.yaml and system_state_v1.yaml are concatenated by
    build_system_prompt(); if either file reuses a rule number the model
    receives two rules with the same label (DEC-305).
    """
    prompt = build_system_prompt()
    rule_numbers = re.findall(r"^\s*(\d+)\.\s+[A-Z]", prompt, re.MULTILINE)
    counts = Counter(rule_numbers)
    duplicates = {n: c for n, c in counts.items() if c > 1}
    assert not duplicates, (
        f"Duplicate rule numbers in rendered system prompt: {duplicates}"
    )


def test_available_interactions_not_in_dialogue_prompt_yaml() -> None:
    """'available_interactions' must not appear in any dialogue prompt YAML.

    Nothing in the engine produces this field, so Rule 11 never fires when its
    trigger reads it.  The trigger must be rewritten to fire on context that is
    actually present (DEC-306).
    """
    for yaml_file in _PROMPTS_DIR.glob("*.yaml"):
        content = yaml_file.read_text(encoding="utf-8")
        assert "available_interactions" not in content, (
            f"{yaml_file.name} still contains 'available_interactions'"
        )
