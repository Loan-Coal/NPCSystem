"""
Module: test_engine_client
Layer: test (unit)
Purpose: Verify engine_client helpers — argument injection, client factory, and
         server reachability check — without hitting a real server.
Dependencies: engine_client, httpx, pytest
Used by: pytest (tests/unit/evals/)
Does NOT: start a network server or import from src/npc_engine/.
"""

from __future__ import annotations

import argparse

import httpx
import pytest

from engine_client import EngineUnreachableError, add_engine_args, check_server_reachable, make_engine_client


def _make_client(status: int) -> httpx.Client:
    """Return an httpx.Client whose transport always responds with *status*."""

    def _handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status)

    return httpx.Client(transport=httpx.MockTransport(_handler))


def test_check_server_reachable_raises_on_503() -> None:
    """check_server_reachable raises EngineUnreachableError when /health returns 503."""
    client = _make_client(503)
    with pytest.raises(EngineUnreachableError):
        check_server_reachable(client, "http://localhost:8000")


def test_check_server_reachable_raises_on_connection_error() -> None:
    """check_server_reachable raises EngineUnreachableError when the host is unreachable."""

    def _raise(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    client = httpx.Client(transport=httpx.MockTransport(_raise))
    with pytest.raises(EngineUnreachableError):
        check_server_reachable(client, "http://localhost:8000")


def test_check_server_reachable_does_not_raise_on_200() -> None:
    """check_server_reachable returns None when /health returns 200."""
    client = _make_client(200)
    result = check_server_reachable(client, "http://localhost:8000")
    assert result is None


def test_make_engine_client_sets_auth_header() -> None:
    """make_engine_client includes Authorization: Bearer <key> in every request."""
    captured: list[httpx.Request] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200)

    with make_engine_client("http://localhost:8000", "test-key") as client:
        client._transport = httpx.MockTransport(_handler)  # inject stub after construction
        client.get("http://localhost:8000/health")

    assert len(captured) == 1
    assert captured[0].headers["authorization"] == "Bearer test-key"


def test_add_engine_args_registers_base_url_and_api_key() -> None:
    """add_engine_args registers --base-url and --api-key on the given parser."""
    parser = argparse.ArgumentParser()
    add_engine_args(parser)
    args = parser.parse_args(["--base-url", "http://example.com", "--api-key", "mykey"])
    assert args.base_url == "http://example.com"
    assert args.api_key == "mykey"
