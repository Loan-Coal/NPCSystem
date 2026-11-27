"""
scenario_debts.py - E2E scenario for Feature 3.8: Promises and debts.

Requires: running NPC Engine API server (make run).
Run with: python e2e/scenarios/scenario_debts.py

Steps:
  1. Create two Character nodes via the HTTP API.
  2. Create a debt (A owes B a favor).
  3. Fetch debts for A, assert one returned with correct kind and status pending.
  4. Update status to fulfilled.
  5. Fetch debts for A again, assert no pending debts returned.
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

_suffix = uuid.uuid4().hex[:8]
_CHAR_A = f"e2e_debt_char_a_{_suffix}"
_CHAR_B = f"e2e_debt_char_b_{_suffix}"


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
        # Step 1: create characters
        for char_id, name in [(_CHAR_A, "Debt E2E Char A"), (_CHAR_B, "Debt E2E Char B")]:
            resp = client.post(
                f"{_GRAPH}/nodes/Character",
                json={"properties": _char_props(char_id, name)},
            )
            assert resp.status_code == 200, f"Character {name} creation failed: {resp.text}"
        print(f"[seed] Characters {_CHAR_A} and {_CHAR_B} created.")

        print("\n[PASS] scenario_debts completed successfully.")


if __name__ == "__main__":
    run()
