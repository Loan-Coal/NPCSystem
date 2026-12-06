"""
Module: engine_client
Layer: evals (eval harness — not part of src/)
Purpose: Shared CLI helpers and httpx.Client factory for the four eval runners.
         Centralises --base-url / --api-key argument registration, client
         construction, and the /health reachability check so each runner calls
         the same logic (D03-evals-009, rule 7, T36.1).
Dependencies: argparse, os, httpx
Used by: runner, generate_runner, anti_hallucination_runner
Does NOT: import from src/npc_engine/, perform any I/O at module level.
"""

from __future__ import annotations

import argparse
import os

import httpx

_DEFAULT_BASE_URL: str = "http://localhost:8000"
_DEFAULT_API_KEY_ENV: str = "API_KEY_SECRET"
_DEFAULT_API_KEY_FALLBACK: str = "eval-key-change-me"


class EngineUnreachableError(Exception):
    """Raised when the NPC engine /health endpoint cannot be reached or returns non-2xx."""


def add_engine_args(parser: argparse.ArgumentParser) -> None:
    """Add ``--base-url`` and ``--api-key`` arguments to *parser*.

    Args:
        parser: The ArgumentParser to extend.
    """
    parser.add_argument("--base-url", default=_DEFAULT_BASE_URL)
    parser.add_argument(
        "--api-key",
        default=os.getenv(_DEFAULT_API_KEY_ENV, _DEFAULT_API_KEY_FALLBACK),
    )


def make_engine_client(base_url: str, api_key: str) -> httpx.Client:
    """Return an ``httpx.Client`` configured with the engine's Bearer auth header.

    The caller is responsible for closing the client (use as a context manager).

    Args:
        base_url: Base URL of the NPC engine API (unused here, kept for symmetry).
        api_key: API key placed in the ``Authorization: Bearer`` header.

    Returns:
        A new, unclosed ``httpx.Client``.
    """
    headers = {"Authorization": f"Bearer {api_key}"}
    return httpx.Client(headers=headers)


def check_server_reachable(client: httpx.Client, base_url: str) -> None:
    """Assert that the engine's ``/health`` endpoint responds with a 2xx status.

    Args:
        client: An open ``httpx.Client`` (must already carry auth headers if needed).
        base_url: Base URL of the NPC engine API.

    Raises:
        EngineUnreachableError: when the request fails or the response is non-2xx.
    """
    try:
        resp = client.get(f"{base_url}/health", timeout=5.0)
        resp.raise_for_status()
    except Exception as exc:
        raise EngineUnreachableError(f"Server not reachable at {base_url}: {exc}") from exc
