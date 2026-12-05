"""
test_http_errors.py - Unit tests for the HTTP error translation helper.

Verifies that each of the three httpx transport exceptions is mapped to the
correct LLM domain error through translate_http_errors, independently of any
adapter implementation.

Does NOT: call live services or exercise adapter code paths.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import httpx
import pytest

from npc_engine.engines.llm.http_errors import translate_http_errors
from npc_engine.utils.errors import LLMRequestError, LLMTimeoutError

_MODEL = "test-model"
_TIMEOUT = 30.0


class _BareHTTPError(httpx.HTTPError):
    """Minimal httpx.HTTPError subclass that is neither TimeoutException nor HTTPStatusError."""


def test_timeout_exception_maps_to_llm_timeout_error() -> None:
    """httpx.TimeoutException → LLMTimeoutError with model and timeout_s."""
    with pytest.raises(LLMTimeoutError) as exc_info:
        with translate_http_errors(_MODEL, _TIMEOUT):
            raise httpx.TimeoutException("timed out")

    err = exc_info.value
    assert err.model == _MODEL
    assert err.timeout_s == _TIMEOUT


def test_http_status_error_maps_to_request_error_with_code() -> None:
    """httpx.HTTPStatusError → LLMRequestError with detail 'http_error:NNN'."""
    mock_response = MagicMock()
    mock_response.status_code = 503
    mock_request = MagicMock()

    with pytest.raises(LLMRequestError) as exc_info:
        with translate_http_errors(_MODEL, _TIMEOUT):
            raise httpx.HTTPStatusError(
                "service unavailable", request=mock_request, response=mock_response
            )

    err = exc_info.value
    assert err.model == _MODEL
    assert err.detail == "http_error:503"


def test_http_error_maps_to_request_error() -> None:
    """httpx.HTTPError (non-status, non-timeout) → LLMRequestError with detail 'http_error'."""
    with pytest.raises(LLMRequestError) as exc_info:
        with translate_http_errors(_MODEL, _TIMEOUT):
            raise _BareHTTPError("connection refused")

    err = exc_info.value
    assert err.model == _MODEL
    assert err.detail == "http_error"
