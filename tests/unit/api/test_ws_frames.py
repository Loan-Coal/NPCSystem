"""
Module: test_ws_frames
Layer: tests/unit
Purpose: Unit tests for ws_frames — WS frame type models (T26.3, DEC-325).
         RED anchor: done.data keys must equal DialogueResponse.model_fields + audio_bytes_b64.
Dependencies: npc_engine.api.routes.dialogue.dialogue_ws, npc_engine.engines.dialogue.dialogue_models
Used by: make test
"""

from __future__ import annotations

import base64

import pytest

from npc_engine.engines.dialogue.dialogue_models import (
    ActionModel,
    DialogueResponse,
    FacialExpressionModel,
    RelationDeltas,
)


def _make_response(audio_bytes: bytes | None = None) -> DialogueResponse:
    """Build a minimal DialogueResponse, optionally with audio."""
    return DialogueResponse(
        npc_response="Hello traveller.",
        relation_deltas=RelationDeltas(),
        mood_update="calm",
        action=ActionModel(),
        facial_expression=FacialExpressionModel(),
        session_id="p:n",
        degradation_level="full",
        audio_bytes=audio_bytes,
    )


class TestDoneFrameDataKeys:
    """done.data keys must equal all DialogueResponse fields plus audio_bytes_b64."""

    def test_done_data_has_all_response_fields_plus_audio_bytes_b64(self) -> None:
        """DoneFrame.data keys must equal DialogueResponse.model_fields | {audio_bytes_b64}."""
        from npc_engine.api.routes.dialogue.ws_frames import DoneFrame

        response = _make_response()
        frame = DoneFrame.from_response(response)
        data_keys = set(frame.model_dump(mode="json")["data"].keys())

        expected_keys = set(DialogueResponse.model_fields.keys()) | {"audio_bytes_b64"}
        assert data_keys == expected_keys

    def test_done_frame_audio_bytes_b64_is_base64_when_audio_present(self) -> None:
        """audio_bytes_b64 carries base64-encoded WAV bytes in the frame."""
        from npc_engine.api.routes.dialogue.ws_frames import DoneFrame

        wav_bytes = b"RIFF\x00\x00\x00\x00WAVEfmt "
        response = _make_response(audio_bytes=wav_bytes)
        frame = DoneFrame.from_response(response)
        data = frame.model_dump(mode="json")["data"]

        assert data["audio_bytes_b64"] == base64.b64encode(wav_bytes).decode()

    def test_done_frame_audio_bytes_b64_is_none_when_absent(self) -> None:
        """audio_bytes_b64 is None when no audio was produced."""
        from npc_engine.api.routes.dialogue.ws_frames import DoneFrame

        response = _make_response(audio_bytes=None)
        frame = DoneFrame.from_response(response)
        data = frame.model_dump(mode="json")["data"]

        assert data["audio_bytes_b64"] is None

    def test_done_frame_includes_learned_facts(self) -> None:
        """done.data includes learned_facts (dropped by the old whitelist)."""
        from npc_engine.api.routes.dialogue.ws_frames import DoneFrame

        response = DialogueResponse(
            npc_response="Interesting.",
            relation_deltas=RelationDeltas(),
            mood_update="curious",
            action=ActionModel(),
            facial_expression=FacialExpressionModel(),
            session_id="p:n",
            degradation_level="full",
            learned_facts=("The gate opens at dawn.",),
        )
        frame = DoneFrame.from_response(response)
        data = frame.model_dump(mode="json")["data"]

        assert data["learned_facts"] == ["The gate opens at dawn."]

    def test_done_frame_includes_memories_recalled(self) -> None:
        """done.data includes memories_recalled (dropped by the old whitelist)."""
        from npc_engine.api.routes.dialogue.ws_frames import DoneFrame

        response = DialogueResponse(
            npc_response="I remember now.",
            relation_deltas=RelationDeltas(),
            mood_update="nostalgic",
            action=ActionModel(),
            facial_expression=FacialExpressionModel(),
            session_id="p:n",
            degradation_level="full",
            memories_recalled=("mem_42",),
        )
        frame = DoneFrame.from_response(response)
        data = frame.model_dump(mode="json")["data"]

        assert data["memories_recalled"] == ["mem_42"]

    def test_done_frame_type_is_done(self) -> None:
        """DoneFrame.type is always 'done'."""
        from npc_engine.api.routes.dialogue.ws_frames import DoneFrame

        response = _make_response()
        frame = DoneFrame.from_response(response)
        assert frame.model_dump()["type"] == "done"


class TestTokenFrame:
    """TokenFrame carries a text chunk under data."""

    def test_token_frame_type_and_data(self) -> None:
        """TokenFrame serialises to {type: token, data: <chunk>}."""
        from npc_engine.api.routes.dialogue.ws_frames import TokenFrame

        frame = TokenFrame(data="Hello ")
        dumped = frame.model_dump()
        assert dumped == {"type": "token", "data": "Hello "}


class TestErrorFrame:
    """ErrorFrame carries a string error code under data."""

    def test_error_frame_type_and_data(self) -> None:
        """ErrorFrame serialises to {type: error, data: <code>}."""
        from npc_engine.api.routes.dialogue.ws_frames import ErrorFrame

        frame = ErrorFrame(data="internal_error")
        dumped = frame.model_dump()
        assert dumped == {"type": "error", "data": "internal_error"}


class TestProactiveLineFrame:
    """ProactiveLineFrame carries proactive NPC line fields."""

    def test_proactive_line_frame_fields(self) -> None:
        """ProactiveLineFrame serialises to flat dict matching DEC-073 wire format."""
        from npc_engine.engines.proactive_dialogue.models import ProactiveLine

        from npc_engine.api.routes.dialogue.ws_frames import ProactiveLineFrame

        line = ProactiveLine(
            npc_id="npc_a",
            content="Did you hear about the merchant?",
            reason="pending_rumor",
            tick=5,
        )
        frame = ProactiveLineFrame.from_line(line)
        dumped = frame.model_dump()
        assert dumped == {
            "type": "proactive_line",
            "npc_id": "npc_a",
            "content": "Did you hear about the merchant?",
            "reason": "pending_rumor",
            "tick": 5,
        }
