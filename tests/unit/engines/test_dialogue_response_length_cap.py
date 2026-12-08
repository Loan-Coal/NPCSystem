"""
test_dialogue_response_length_cap.py
Layer: test
Purpose: Verify that DialogueResponse enforces a maximum length on npc_response and
that the dialogue LLM config max_tokens leaves room for the longest allowed reply.

Finding L12-12, SEV-06 (T2.2).
"""

from __future__ import annotations

import pathlib

import pytest
import yaml
from pydantic import ValidationError

from npc_engine.config import NPC_RESPONSE_MAX_CHARS
from npc_engine.engines.dialogue.dialogue_models import DialogueGeneration, DialogueResponse

_LLM_CONFIG = pathlib.Path("src/npc_engine/engines/dialogue/llm_config.yaml")

# Typical characters per token on English dialogue.
_CHARS_PER_TOKEN = 4


class TestDialogueResponseLengthCap:
    """DialogueResponse must structurally cap npc_response length."""

    def test_rejects_over_long_npc_response(self) -> None:
        """ValidationError raised when npc_response exceeds NPC_RESPONSE_MAX_CHARS."""
        with pytest.raises(ValidationError):
            DialogueResponse(npc_response="x" * (NPC_RESPONSE_MAX_CHARS + 1))

    def test_accepts_npc_response_at_cap(self) -> None:
        """DialogueResponse accepts npc_response exactly at the cap."""
        resp = DialogueResponse(npc_response="a" * NPC_RESPONSE_MAX_CHARS)
        assert len(resp.npc_response) == NPC_RESPONSE_MAX_CHARS

    def test_the_longest_allowed_reply_fits_in_max_tokens(self) -> None:
        """A reply at the character cap must still close its JSON, or the player gets a canned line.

        max_tokens covers the spoken text and every other required field. The old check counted
        only the text, and replies were cut off mid-JSON.
        """
        cfg = yaml.safe_load(_LLM_CONFIG.read_text(encoding="utf-8"))
        longest = DialogueGeneration(
            npc_response="a" * NPC_RESPONSE_MAX_CHARS, mood_update="neutral"
        ).model_dump_json(exclude_none=True)
        assert len(longest) / _CHARS_PER_TOKEN <= cfg["llm"]["max_tokens"]
