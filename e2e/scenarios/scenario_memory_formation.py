"""
scenario_memory_formation.py - E2E scenario for Feature 3.2: Memory nodes and formation.

Requires: running NPC Engine API server (make run).
Run with: python e2e/scenarios/scenario_memory_formation.py

Steps:
  1. Create a Character node via the HTTP API.
  2. Create a Memory via the direct POST admin endpoint.

NOTE: from-arousal, GET memories, and decay routes are marked DELETE in the
T30.4 census; those steps have been removed pending T30.4c route deletion.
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

_CHAR_ID = f"e2e_mem_char_{uuid.uuid4().hex[:8]}"
_MEM_CONTENT = "The player threatened the innkeeper in front of the guard."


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
    """Create a character and plant one memory via the direct POST route."""
    with _client() as client:
        # Step 1: create character
        resp = client.post(
            f"{_GRAPH}/nodes/Character",
            json={"properties": _char_props(_CHAR_ID, "Test NPC")},
        )
        assert resp.status_code == 200, f"Character creation failed: {resp.text}"
        print(f"[seed] Character {_CHAR_ID} created.")

        # Step 2: create memory directly (KEEP route)
        resp = client.post(
            f"{_ADMIN}/memories/{_CHAR_ID}",
            json={"content": _MEM_CONTENT, "vividness": 80, "emotional_charge": 90},
        )
        assert resp.status_code == 200, resp.text
        memory_id = resp.json()["data"]["memory_id"]
        print(f"[create] Memory created: {memory_id}")
        assert memory_id is not None, "Memory should have been created"

        print("\n[PASS] scenario_memory_formation completed successfully.")


if __name__ == "__main__":
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2] / "src"))
    run()
