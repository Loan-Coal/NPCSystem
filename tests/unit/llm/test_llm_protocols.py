"""
test_llm_protocols.py - ISP split of the LLM client protocol (SEV-23 / DEC-121).

Does NOT: make network calls. Uses minimal stub objects to probe Protocol membership.

Dependencies injected: None.
"""

from __future__ import annotations

import inspect
from typing import Any

import pytest

from npc_engine.engines.llm.mock_adapter import MockLLMAdapter
from npc_engine.engines.llm.ollama_adapter import OllamaAdapter
from npc_engine.engines.llm.openai_adapter import OpenAICompatibleAdapter
from npc_engine.engines.llm.protocols import (
    LLMClientProtocol,
    LLMGenerateProtocol,
    LLMStructuredProtocol,
)

_SEEDED_METHODS = ("generate", "generate_structured")
_ADAPTERS = (OllamaAdapter, MockLLMAdapter, OpenAICompatibleAdapter)
_PROTOCOL_OWNERS = (
    (LLMGenerateProtocol, "generate"),
    (LLMStructuredProtocol, "generate_structured"),
)


class _GenerateOnly:
    """Backend that only supports plain-text generation."""

    async def generate(self, prompt: str, max_tokens: int, temperature: float,
                        top_p: float | None = None, stop_sequences: list[str] | None = None,
                        system: str | None = None, seed: int | None = None) -> str:
        return ""

    async def health_check(self) -> bool:
        return True

    def model_name(self) -> str:
        return "gen-only"


class _Full(_GenerateOnly):
    """Backend that satisfies every protocol."""

    async def generate_structured(self, prompt: str, schema: dict[str, Any], max_tokens: int,
                                  top_p: float | None = None, stop_sequences: list[str] | None = None,
                                  system: str | None = None, seed: int | None = None) -> dict[str, Any]:
        return {}


def test_generate_only_satisfies_only_generate_protocol() -> None:
    obj = _GenerateOnly()
    assert isinstance(obj, LLMGenerateProtocol)
    assert not isinstance(obj, LLMStructuredProtocol)
    assert not isinstance(obj, LLMClientProtocol)


def test_full_backend_satisfies_every_protocol() -> None:
    obj = _Full()
    assert isinstance(obj, LLMGenerateProtocol)
    assert isinstance(obj, LLMStructuredProtocol)
    assert isinstance(obj, LLMClientProtocol)


# ---------------------------------------------------------------------------
# seed parity (EVAL-P20.0 / DEC-176)
#
# runtime_checkable isinstance() only verifies method PRESENCE, never signatures,
# so protocol conformance cannot catch an adapter that forgot the seed parameter.
# These signature assertions are what enforce the LSP contract instead.
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("protocol, method", _PROTOCOL_OWNERS)
def test_protocol_declares_optional_seed(protocol: type, method: str) -> None:
    param = inspect.signature(getattr(protocol, method)).parameters["seed"]
    assert param.default is None


@pytest.mark.parametrize("adapter", _ADAPTERS)
@pytest.mark.parametrize("method", _SEEDED_METHODS)
def test_every_adapter_accepts_optional_seed(adapter: type, method: str) -> None:
    param = inspect.signature(getattr(adapter, method)).parameters["seed"]
    assert param.default is None
