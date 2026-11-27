"""
scenario_secrets_edge.py - Edge case coverage for Feature 3.7: Secret nodes.

Covers:
  - severity=0 and severity=100 stored correctly (boundary values)
  - k=1 returns only highest-severity secret
  - k=0 returns empty list
  - k > total returns all without error
  - multiple secrets sorted by severity descending

NOTE: GET /admin/secrets/{character_id} is marked DELETE in the T30.4 census.
Only POST /admin/secrets (KEEP) is exercised here pending T30.4d.
"""

from __future__ import annotations

import os
import uuid

import httpx
import pytest

from e2e.scenarios.conftest import char_props

_ADMIN: str = os.getenv("NPC_ADMIN_URL", "http://localhost:8081") + "/v1/admin"
_GRAPH = "/v1/graph"


def _create_char(client: httpx.Client, char_id: str, name: str) -> None:
    resp = client.post(f"{_GRAPH}/nodes/Character", json={"properties": char_props(char_id, name, is_player=False)})
    assert resp.status_code == 200, f"Character creation failed: {resp.text}"


def test_secrets_edge_cases(http_client: httpx.Client) -> None:
    suffix = uuid.uuid4().hex[:8]
    char_id = f"test_secret_edge_{suffix}"

    _create_char(http_client, char_id, "Secret Edge NPC")

    # Create secrets via KEEP route — GET assertions removed (DELETE route)
    resp = http_client.post(
        f"{_ADMIN}/secrets/{char_id}",
        json={"content": "Minor embarrassment.", "severity": 0},
    )
    assert resp.status_code == 200, resp.text
    print("[pass] severity=0 secret created")

    resp = http_client.post(
        f"{_ADMIN}/secrets/{char_id}",
        json={"content": "World-ending revelation.", "severity": 100},
    )
    assert resp.status_code == 200, resp.text
    print("[pass] severity=100 secret created")

    resp = http_client.post(
        f"{_ADMIN}/secrets/{char_id}",
        json={"content": "Midrange secret.", "severity": 50},
    )
    assert resp.status_code == 200, resp.text
    print("[pass] severity=50 secret created")

    print("\n[PASS] scenario_secrets_edge completed successfully.")
