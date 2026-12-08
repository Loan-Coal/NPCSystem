"""
Module: checks
Layer: tooling (llm_lab)
Purpose: Find target replies that break a rule code can check, before a person reads them.
Does NOT: judge quality, or notice a name that starts a sentence or a claim without a name or number.
Dependencies: re, collections, json, llm_lab.replay, llm_lab.replay_command, llm_lab.training.examples
Used by: llm_lab.training.__main__
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence

from llm_lab.replay import Scene
from llm_lab.replay_command import repeated_phrases
from llm_lab.training.examples import Example

_MOST_SENTENCES = 3
_MOST_REUSE = 2
# The last mark before a space, unless it belongs to "...", which is a pause.
_SENTENCE_END = re.compile(r"(?<!\.)[.!?](?=\s|$)")
# A capital letter after a lower-case word or comma: a name, not the start of a sentence.
_NAME = re.compile(r"(?<=[a-z,] )[A-Z][a-z]+")
_PRONOUN_FORMS = {"I"}
_SMALL = (
    "two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen "
    "nineteen twenty"
).split()
_DIGITS = {word: str(number) for number, word in enumerate(_SMALL, 2)} | {
    "thirty": "30", "forty": "40", "fifty": "50", "hundred": "100",
}
_NUMBER = re.compile(rf"\b(?:\d+|{'|'.join(_DIGITS)})\b", re.IGNORECASE)


def find_problems(examples: Sequence[Example], scenes: Mapping[str, Scene]) -> list[str]:
    """Check every target.

    Args:
        examples: The examples to check.
        scenes: Expanded scene of each example, by example id.
    Returns:
        One readable line per finding; empty when all targets pass.
    """
    problems = []
    for example in examples:
        reply = example.target.npc_response
        if len(_SENTENCE_END.findall(reply)) > _MOST_SENTENCES:
            problems.append(f"{example.id}: more than {_MOST_SENTENCES} sentences")
        problems += _action_problems(example)
        problems += [f"{example.id}: {word!r} is not in the context" for word in _unknown_words(reply, scenes[example.id])]
    phrases = repeated_phrases([example.target.npc_response for example in examples], least=_MOST_REUSE + 1)
    return problems + [f"{count} replies share {phrase!r}" for phrase, count in phrases]


def _action_problems(example: Example) -> list[str]:
    """Return actions that the scene does not allow."""
    action = example.target.action
    if action.type == "propose_trade" and action.target_id not in {item.id for item in example.stock}:
        return [f"{example.id}: proposes to sell something it does not have"]
    if action.type == "claim_completion" and (example.quest is None or action.target_id != example.quest.quest_id):
        return [f"{example.id}: completes a quest the player is not on"]
    return []


def _unknown_words(reply: str, scene: Scene) -> list[str]:
    """Return names and numbers in the reply that the NPC was never given."""
    known = f"{json.dumps(scene.context, ensure_ascii=False)} {scene.player_message}".lower()
    words = {*_NAME.findall(reply), *_NUMBER.findall(reply)} - _PRONOUN_FORMS
    return sorted(
        word for word in words
        if not any(re.search(rf"\b{form}\b", known) for form in (word.lower(), _DIGITS.get(word.lower(), word.lower())))
    )
