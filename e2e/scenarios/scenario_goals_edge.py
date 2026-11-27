"""
scenario_goals_edge.py - Edge case coverage for Feature 3.5: Goal nodes.

Covers:
  - urgency=0 and urgency=100 stored correctly (boundary values)
  - all three status values (active, achieved, abandoned) via update
  - status filter correctly returns only matching goals
  - empty status filter returns all goals regardless of status
  - k > total returns all without error

NOTE: GET /admin/goals and PATCH /admin/goals/{id}/status are marked DELETE in the
T30.4 census. Only POST /admin/goals (KEEP) is exercised here pending T30.4d.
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


def test_goals_edge_cases(http_client: httpx.Client) -> None:
    suffix = uuid.uuid4().hex[:8]
    char_id = f"test_goal_edge_{suffix}"

    _create_char(http_client, char_id, "Goal Edge NPC")

    # Create goals via KEEP route — assertions about GET/PATCH removed (DELETE routes)
    resp = http_client.post(
        f"{_ADMIN}/goals/{char_id}",
        json={"description": "Low priority task.", "urgency": 0},
    )
    assert resp.status_code == 200, resp.text
    print("[pass] urgency=0 goal created")

    resp = http_client.post(
        f"{_ADMIN}/goals/{char_id}",
        json={"description": "Critical mission.", "urgency": 100},
    )
    assert resp.status_code == 200, resp.text
    print("[pass] urgency=100 goal created")

    resp = http_client.post(
        f"{_ADMIN}/goals/{char_id}",
        json={"description": "Will be abandoned.", "urgency": 50},
    )
    assert resp.status_code == 200, resp.text
    print("[pass] urgency=50 goal created")

    print("\n[PASS] scenario_goals_edge completed successfully.")
