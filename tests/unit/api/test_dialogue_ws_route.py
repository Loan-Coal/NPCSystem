"""
Module: test_dialogue_ws_route
Layer: tests/unit
Purpose: Unit tests for src/npc_engine/api/routes/dialogue/ws_frames — verifies the
         DoneFrame assembles done.data correctly, including base64 audio when TTS
         produces audio_bytes (DEC-325, T26.3).
Dependencies: npc_engine.api.routes.dialogue.ws_frames, npc_engine.engines.dialogue.dialogue_models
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


class TestDialogueWsRouteAudio:
    """DoneFrame includes audio_bytes_b64 when handler returns audio."""

    def test_done_message_includes_audio_bytes_b64_when_present(self) -> None:
        """When handler.handle() returns audio_bytes, done data must include audio_bytes_b64."""
        from npc_engine.api.routes.dialogue.ws_frames import DoneFrame

        wav_bytes = b"RIFF\x00\x00\x00\x00WAVEfmt "
        response = _make_response(audio_bytes=wav_bytes)
        data = DoneFrame.from_response(response).model_dump(mode="json")["data"]

        assert "audio_bytes_b64" in data
        decoded = base64.b64decode(data["audio_bytes_b64"])
        assert decoded == wav_bytes

    def test_done_message_audio_bytes_b64_is_none_when_absent(self) -> None:
        """When handler returns no audio, audio_bytes_b64 is None in done data."""
        from npc_engine.api.routes.dialogue.ws_frames import DoneFrame

        response = _make_response(audio_bytes=None)
        data = DoneFrame.from_response(response).model_dump(mode="json")["data"]

        assert data["audio_bytes_b64"] is None

    def test_done_message_contains_standard_fields(self) -> None:
        """done data always contains degradation_level, emotion, relation_deltas, action, facial_expression."""
        from npc_engine.api.routes.dialogue.ws_frames import DoneFrame

        response = _make_response()
        data = DoneFrame.from_response(response).model_dump(mode="json")["data"]

        for key in ("degradation_level", "emotion", "relation_deltas", "action", "facial_expression"):
            assert key in data, f"Missing key: {key}"
