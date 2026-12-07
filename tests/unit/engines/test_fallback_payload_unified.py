"""
test_fallback_payload_unified.py - Verify the unified fallback payload (T28.2).

The JSON fallback path is gone; the default payload dict is defined once in
degradation.py and reused by llm_client and mock_adapter.

Does NOT: hit Neo4j or external LLM services.
"""

from __future__ import annotations

import pytest

from npc_engine.engines.dialogue.degradation import DEFAULT_FALLBACK_PAYLOAD
from npc_engine.engines.llm.mock_adapter import DEFAULT_RESPONSE
from npc_engine.engines.dialogue.llm_client import DialogueLLMClient
from npc_engine.engines.llm.mock_adapter import MockLLMAdapter


def test_default_fallback_payload_has_required_keys() -> None:
    """DEFAULT_FALLBACK_PAYLOAD must have the full dialogue response structure."""
    assert "npc_response" in DEFAULT_FALLBACK_PAYLOAD
    assert "relation_deltas" in DEFAULT_FALLBACK_PAYLOAD
    assert "action" in DEFAULT_FALLBACK_PAYLOAD
    assert "facial_expression" in DEFAULT_FALLBACK_PAYLOAD


def test_mock_adapter_default_response_is_unified_payload() -> None:
    """mock_adapter.DEFAULT_RESPONSE must reference the same object as degradation.DEFAULT_FALLBACK_PAYLOAD."""
    assert DEFAULT_RESPONSE is DEFAULT_FALLBACK_PAYLOAD


def test_dialogue_llm_client_accepts_no_fallback_path() -> None:
    """DialogueLLMClient must be constructible without a fallback_path parameter."""
    client = DialogueLLMClient(
        llm_client=MockLLMAdapter(),
        max_tokens=256,
        temperature=0.7,
        top_p=0.95,
        stop_sequences=[],
    )
    assert isinstance(client, DialogueLLMClient)


@pytest.mark.asyncio
async def test_dialogue_llm_client_fallback_uses_unified_payload() -> None:
    """The LLM client fallback must return DEFAULT_FALLBACK_PAYLOAD on all failure modes."""
    from npc_engine.engines.llm.mock_adapter import MockLLMAdapter
    from npc_engine.utils.errors import LLMRequestError

    class _AlwaysFail:
        async def generate_structured(self, **_kw):
            raise LLMRequestError(model="test", detail="forced")

        def model_name(self) -> str:
            return "test"

    client = DialogueLLMClient(
        llm_client=_AlwaysFail(),
        max_tokens=256,
        temperature=0.7,
        top_p=0.95,
        stop_sequences=[],
    )
    result = await client.generate_response(prompt="hello")
    assert result["npc_response"] == DEFAULT_FALLBACK_PAYLOAD["npc_response"]
    assert result["relation_deltas"] == DEFAULT_FALLBACK_PAYLOAD["relation_deltas"]
