"""
ws_frames.py — WebSocket frame type models (DEC-325, T26.3).
Layer: api
Purpose: Pydantic discriminated union of all WS frame types so every frame is
         typed and serialised via model_dump, never hand-built dicts.
Does NOT: perform I/O, hold LLM state, or reference graph layer.
Dependencies injected: None.
Used by: api.routes.dialogue.dialogue_ws, scripts.api_contract_extractor
"""

from __future__ import annotations

import base64
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from npc_engine.engines.dialogue.dialogue_models import DialogueResponse
from npc_engine.engines.proactive_dialogue.models import ProactiveLine, ProactiveReason


class TokenFrame(BaseModel):
    """WS token frame — one streamed text chunk."""

    model_config = ConfigDict(frozen=True)
    type: Literal["token"] = "token"
    data: str


class DoneFrameData(DialogueResponse):
    """Full dialogue response data for the WS done frame, plus the WS-only audio_bytes_b64.

    Inherits every field from DialogueResponse and adds audio_bytes_b64 so the caller
    never needs to build done.data by hand.  Serialise with model_dump(mode="json") to
    produce a JSON-safe dict: bytes fields are base64-encoded in that mode.
    """

    audio_bytes_b64: str | None = None

    @classmethod
    def from_response(cls, response: DialogueResponse) -> "DoneFrameData":
        """Build DoneFrameData from a completed DialogueResponse.

        Args:
            response: Fully resolved dialogue response from the handler.

        Returns:
            DoneFrameData with all DialogueResponse fields plus audio_bytes_b64.
        """
        audio_b64 = (
            base64.b64encode(response.audio_bytes).decode()
            if response.audio_bytes
            else None
        )
        return cls(
            npc_response=response.npc_response,
            relation_deltas=response.relation_deltas,
            mood_update=response.mood_update,
            emotion=response.emotion,
            action=response.action,
            facial_expression=response.facial_expression,
            learned_facts=response.learned_facts,
            memories_recalled=response.memories_recalled,
            session_id=response.session_id,
            cached=response.cached,
            degradation_level=response.degradation_level,
            audio_bytes=response.audio_bytes,
            context_receipt=response.context_receipt,
            audio_bytes_b64=audio_b64,
        )


class DoneFrame(BaseModel):
    """WS done frame — signals end of token stream and carries full response data."""

    model_config = ConfigDict(frozen=True)
    type: Literal["done"] = "done"
    data: DoneFrameData

    @classmethod
    def from_response(cls, response: DialogueResponse) -> "DoneFrame":
        """Build DoneFrame from a completed DialogueResponse.

        Args:
            response: Fully resolved dialogue response from the handler.

        Returns:
            DoneFrame ready for model_dump(mode="json") and WebSocket send.
        """
        return cls(data=DoneFrameData.from_response(response))


class ErrorFrame(BaseModel):
    """WS error frame — carries a short error code string."""

    model_config = ConfigDict(frozen=True)
    type: Literal["error"] = "error"
    data: str


class ProactiveLineFrame(BaseModel):
    """WS proactive_line frame — flat dict matching the DEC-073 wire format."""

    model_config = ConfigDict(frozen=True)
    type: Literal["proactive_line"] = "proactive_line"
    npc_id: str
    content: str
    reason: ProactiveReason
    tick: int

    @classmethod
    def from_line(cls, line: ProactiveLine) -> "ProactiveLineFrame":
        """Build ProactiveLineFrame from a ProactiveLine model.

        Args:
            line: ProactiveLine produced by ProactiveDialogueEngine.

        Returns:
            ProactiveLineFrame matching the DEC-073 wire format.
        """
        return cls(
            npc_id=line.npc_id,
            content=line.content,
            reason=line.reason,
            tick=line.tick,
        )


WSFrame = Annotated[
    TokenFrame | DoneFrame | ErrorFrame | ProactiveLineFrame,
    Field(discriminator="type"),
]
"""Discriminated union of all WebSocket frame types (DEC-325)."""
