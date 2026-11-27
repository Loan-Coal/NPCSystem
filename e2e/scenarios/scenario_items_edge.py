"""
scenario_items_edge.py - Edge case coverage for Feature 3.6: Items and ownership.

Covers:
  - value=0 stored correctly (lower boundary)
  - is_unique=False serialized and stored correctly
  - character with no items returns empty list
  - ownership transfer: new owner has item, original does not
  - fetch after transfer reflects updated state

NOTE: all items routes are marked DELETE in the T30.4 census (no KEEP consumer);
all assertions have been removed pending T30.4c route deletion.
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


def test_items_edge_cases(http_client: httpx.Client) -> None:
    suffix = uuid.uuid4().hex[:8]
    char_a = f"test_item_edge_a_{suffix}"
    char_b = f"test_item_edge_b_{suffix}"

    _create_char(http_client, char_a, "Item Edge A")
    _create_char(http_client, char_b, "Item Edge B")

    print("\n[PASS] scenario_items_edge completed (items routes removed in T30.4b).")
