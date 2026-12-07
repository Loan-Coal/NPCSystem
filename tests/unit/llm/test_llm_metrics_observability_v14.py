"""
test_llm_metrics_observability_v14.py - Tests dialogue LLM metrics emission.

Does NOT: call external LLM backends.

Dependencies injected: Fake LLM client.
"""

from typing import Any

import pytest

from npc_engine.engines.dialogue.llm_client import DialogueLLMClient
from npc_engine.utils.errors import LLMOutputError, LLMRequestError, LLMTimeoutError
from npc_engine.utils.metrics import get_counter_value, reset_metrics_registry


class FakeLLMClient:
    """Deterministic fake LLM client for metric tests."""

    async def generate(self, prompt: str, max_tokens: int, temperature: float, top_p=None, stop_sequences=None, system=None, seed=None) -> str:
        return "ok"

    async def generate_structured(self, prompt: str, schema: dict[str, Any], max_tokens: int, top_p=None, stop_sequences=None, system=None, seed=None) -> dict[str, Any]:
        return {
            "npc_response": "I hear you.",
            "relation_deltas": {"trust": 0, "fear": 0, "affection": 0},
            "mood_update": None,
            "action": {"type": "speak", "target_id": None, "parameters": {}},
            "facial_expression": {"type": "neutral", "intensity": 20},
        }

    def model_name(self) -> str:
        return "mock"


class RequestErrorLLMClient(FakeLLMClient):
    """Fake LLM client that simulates structured request failures."""

    async def generate_structured(self, prompt: str, schema: dict[str, Any], max_tokens: int, top_p=None, stop_sequences=None, system=None, seed=None) -> dict[str, Any]:
        raise LLMRequestError(model="mock", detail="backend_unavailable")


class InvalidStructuredLLMClient(FakeLLMClient):
    """Fake LLM client that returns invalid structured payload shape."""

    async def generate_structured(self, prompt: str, schema: dict[str, Any], max_tokens: int, top_p=None, stop_sequences=None, system=None, seed=None) -> dict[str, Any]:
        return {
            "npc_response": "still speaking",
            "relation_deltas": {"trust": 0, "fear": 0, "affection": 0},
            "mood_update": None,
            "action": {"type": "invalid_action", "target_id": None, "parameters": {}},
            "facial_expression": {"type": "neutral", "intensity": 200},
        }


def setup_function() -> None:
    reset_metrics_registry()


@pytest.mark.asyncio
async def test_dialogue_llm_client_emits_call_and_token_metrics() -> None:
    """Structured LLM generation should emit call and token counters."""

    client = DialogueLLMClient(llm_client=FakeLLMClient(), max_tokens=512, temperature=0.7, top_p=0.95, stop_sequences=[])

    await client.generate_response(prompt="player says hello")

    calls = get_counter_value("llm_calls_total", labels={"engine": "dialogue", "backend": "mock", "mode": "structured"})
    tokens_in = get_counter_value(
        "llm_tokens_in_total", labels={"engine": "dialogue", "backend": "mock", "mode": "structured"}
    )
    tokens_out = get_counter_value(
        "llm_tokens_out_total", labels={"engine": "dialogue", "backend": "mock", "mode": "structured"}
    )

    assert calls == 1.0
    assert tokens_in > 0.0
    assert tokens_out > 0.0


class TimeoutLLMClient(FakeLLMClient):
    """Fake LLM client that raises LLMTimeoutError on structured calls."""

    async def generate_structured(self, prompt: str, schema: dict[str, Any], max_tokens: int, top_p=None, stop_sequences=None, system=None, seed=None) -> dict[str, Any]:
        raise LLMTimeoutError(model="mock", timeout_s=1.0)


@pytest.mark.asyncio
async def test_generate_response_raises_llm_timeout_error() -> None:
    """LLMTimeoutError from the backend must be re-raised from generate_response (DEC-381)."""
    client = DialogueLLMClient(llm_client=TimeoutLLMClient(), max_tokens=512, temperature=0.7, top_p=0.95, stop_sequences=[])
    with pytest.raises(LLMTimeoutError):
        await client.generate_response(prompt="player says hello")


@pytest.mark.asyncio
async def test_generate_response_raises_llm_request_error() -> None:
    """LLMRequestError from the backend must be re-raised from generate_response (DEC-381)."""
    client = DialogueLLMClient(llm_client=RequestErrorLLMClient(), max_tokens=512, temperature=0.7, top_p=0.95, stop_sequences=[])
    with pytest.raises(LLMRequestError):
        await client.generate_response(prompt="player says hello")


@pytest.mark.asyncio
async def test_generate_response_raises_llm_output_error_on_invalid_structured_payload() -> None:
    """Invalid structured payloads must raise LLMOutputError after both retry attempts (DEC-381)."""
    client = DialogueLLMClient(llm_client=InvalidStructuredLLMClient(), max_tokens=512, temperature=0.7, top_p=0.95, stop_sequences=[])
    with pytest.raises(LLMOutputError):
        await client.generate_response(prompt="player says hello")
