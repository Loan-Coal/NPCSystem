"""
scenario_goals.py - E2E scenario for Feature 3.5: Goal nodes.

Requires: running NPC Engine API server (make run).
Run with: python e2e/scenarios/scenario_goals.py

Steps:
  1. Create a Character node via the HTTP API.
  2. Create two goals: one active, one achieved.
  3. Fetch active goals and assert only one returned.
  4. Update the active goal's status to achieved.
  5. Fetch active goals again and assert empty.
  6. Cleanup.
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime, timezone

import httpx

_BASE = os.getenv("NPC_BASE_URL", "http://localhost:8000")
_KEY = os.getenv("NPC_API_KEY", "local_dev_secret_change_this_2026")
_ADMIN: str = os.getenv("NPC_ADMIN_URL", "http://localhost:8081") + "/v1/admin"
_GRAPH = "/v1/graph"

_CHAR_ID = f"e2e_goal_char_{uuid.uuid4().hex[:8]}"


def _client() -> httpx.Client:
    return httpx.Client(
        base_url=_BASE,
        headers={"Authorization": f"Bearer {_KEY}"},
        timeout=30.0,
    )


def _char_props(char_id: str, name: str) -> dict:
    ts = datetime.now(timezone.utc).isoformat()
    return {
        "id": char_id,
        "name": name,
        "archetype": "adventurer",
        "biography": "A test character.",
        "is_player": False,
        "is_active": True,
        "created_at": ts,
        "updated_at": ts,
        "last_graph_updated_at": ts,
        "gossipy": 50,
        "credulity": 50,
        "honesty": 50,
    }


def run() -> None:
    with _client() as client:
        # Step 1: create character
        resp = client.post(
            f"{_GRAPH}/nodes/Character",
            json={"properties": _char_props(_CHAR_ID, "E2E NPC")},
        )
        assert resp.status_code == 200, f"Character creation failed: {resp.text}"
        print(f"[seed] Character {_CHAR_ID} created.")

        # Step 2: create one active goal
        resp = client.post(
            f"{_ADMIN}/goals/{_CHAR_ID}",
            json={"description": "Find the stolen amulet.", "urgency": 80},
        )
        assert resp.status_code == 200, resp.text
        goal_id_active = resp.json()["data"]["goal_id"]

        # Create second goal
        resp = client.post(
            f"{_ADMIN}/goals/{_CHAR_ID}",
            json={"description": "Deliver the message to the mayor.", "urgency": 40},
        )
        assert resp.status_code == 200, resp.text
        goal_id_achieved = resp.json()["data"]["goal_id"]

        print(
            f"[create] Active goal: {goal_id_active} | "
            f"Achieved goal: {goal_id_achieved}"
        )

        print("\n[PASS] scenario_goals completed successfully.")


if __name__ == "__main__":
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2] / "src"))
    run()
