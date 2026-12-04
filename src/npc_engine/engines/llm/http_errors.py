"""
http_errors.py - httpx-to-LLM error translation (D03-src-engines-010).
Layer: engines
Purpose: translate_http_errors maps httpx exceptions to LLMTimeoutError / LLMRequestError, once.
Does NOT: make HTTP calls or retry.
Dependencies injected: None.
Used by: the Ollama and OpenAI backend adapters in engines/llm/
"""
from __future__ import annotations
from collections.abc import Generator
from contextlib import contextmanager
import httpx
from npc_engine.utils.errors import LLMRequestError, LLMTimeoutError


@contextmanager
def translate_http_errors(model: str, timeout_seconds: float) -> Generator[None, None, None]:
    """Translate httpx transport errors to LLM domain errors."""
    try:
        yield
    except httpx.TimeoutException as err:
        raise LLMTimeoutError(model=model, timeout_s=timeout_seconds) from err
    except httpx.HTTPStatusError as err:
        raise LLMRequestError(model=model, detail=f"http_error:{err.response.status_code}") from err
    except httpx.HTTPError as err:
        raise LLMRequestError(model=model, detail="http_error") from err
