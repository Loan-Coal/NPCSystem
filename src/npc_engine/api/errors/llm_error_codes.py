"""
Layer: api
Purpose: Map LLM exception types to stable wire-level error code strings for HTTP 503 and WS ErrorFrame.
Does NOT: perform I/O, log, or build HTTP responses.
"""

from __future__ import annotations

from npc_engine.utils.errors import LLMOutputError, LLMRequestError, LLMTimeoutError


def llm_error_code(exc: LLMTimeoutError | LLMRequestError) -> str:
    """Return the wire-level error code for an LLM exception.

    LLMOutputError is a subclass of LLMRequestError, so it must be tested first.

    Args:
        exc: An LLMTimeoutError or any LLMRequestError subclass.

    Returns:
        One of: llm_timeout, llm_invalid_output, llm_output_blocked, llm_unavailable.
    """
    if isinstance(exc, LLMTimeoutError):
        return "llm_timeout"
    if isinstance(exc, LLMOutputError):
        return "llm_invalid_output" if exc.reason == "invalid" else "llm_output_blocked"
    return "llm_unavailable"
