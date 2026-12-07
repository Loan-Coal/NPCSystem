"""
Module: test_prompt_matches_reply_standard
Layer: tests/unit/conformance
Purpose: The dialogue rules must not order what the owner's reply standard fails (DEC-400, DEC-401).
Dependencies: re, pytest, npc_engine.engines.dialogue.prompt_builder
Used by: pytest conformance suite
"""

from __future__ import annotations

import re

import pytest

from npc_engine.engines.dialogue.prompt_builder import build_system_prompt


def _prompt() -> str:
    return " ".join(build_system_prompt().split())


@pytest.mark.parametrize("topic", ["response MUST reflect", "reflect it in every response"])
def test_no_rule_forces_a_topic_into_every_reply(topic: str) -> None:
    """A reply that drags in the war when asked about something else is a fail."""
    assert topic not in _prompt()


def test_no_rule_orders_a_memory_to_be_recited_in_full() -> None:
    """Ordering every detail, word for word, produces the same sentences in every chat."""
    assert "You MUST include every named" not in _prompt()
    assert "exact words you would speak" not in _prompt()


def test_no_rule_sets_a_minimum_word_count() -> None:
    """One short sentence is a good reply, above all from a clipped speaker."""
    assert re.findall(r"≥ ?\d+ words|at least \d+ words", _prompt()) == []


def test_examples_do_not_name_the_demo_world() -> None:
    """A small model repeats example names, which then look like invented facts in another game."""
    prompt = _prompt().lower()
    assert [name for name in ("northmen", "king's pass", "iron guard") if name in prompt] == []


def test_beliefs_goals_and_memories_may_be_used_without_a_known_event() -> None:
    """Known events limit what an NPC reports, not what it thinks, wants or remembers."""
    assert "beliefs, goals and memories" in _prompt()


def test_every_rule_that_is_referred_to_exists() -> None:
    prompt = build_system_prompt()
    defined = set(re.findall(r"^\s*(\d+)\.\s+[A-Z]", prompt, re.MULTILINE))
    assert set(re.findall(r"Rule (\d+)", prompt)) - defined == set()
