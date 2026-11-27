"""
scenario_memory_edge.py - Edge case coverage for Feature 3.2/3.3: Memory nodes.

Covers:
  - direct POST /admin/memories/{char_id} with vividness=3 stored correctly

NOTE: from-arousal, GET memories, and decay routes are marked DELETE in the
T30.4 census. Arousal-threshold and decay edge cases have been removed pending
T30.4c route deletion; only POST /admin/memories (KEEP) is exercised here.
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


def test_memory_edge_cases(http_client: httpx.Client) -> None:
    """Create a memory via the direct POST route and verify it is accepted."""
    suffix = uuid.uuid4().hex[:8]
    char_id = f"test_memory_edge_{suffix}"

    _create_char(http_client, char_id, "Memory Edge NPC")

    # Create a memory with vividness=3 directly (KEEP route)
    resp = http_client.post(
        f"{_ADMIN}/memories/{char_id}",
        json={"content": "Fading memory.", "vividness": 3, "emotional_charge": 10},
    )
    assert resp.status_code == 200, resp.text
    low_viv_id = resp.json()["data"]["memory_id"]
    assert low_viv_id is not None, "Expected memory_id from direct POST"
    print(f"[pass] direct memory created: {low_viv_id}")

    print("\n[PASS] scenario_memory_edge completed successfully.")
