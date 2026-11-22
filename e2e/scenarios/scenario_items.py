"""
scenario_items.py - E2E scenario for Feature 3.6: Item nodes and ownership.

NOTE: all items routes (POST/GET/PATCH/DELETE /admin/items/) are marked DELETE
in the T30.4 census (no KEEP consumer); all item and ownership steps have been
removed pending T30.4c route deletion.
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime, timezone

import httpx

_BASE = os.getenv("NPC_BASE_URL", "http://localhost:8000")
_KEY = os.getenv("NPC_API_KEY", "local_dev_secret_change_this_2026")
_GRAPH = "/v1/graph"

_CHAR1_ID = f"e2e_item_char1_{uuid.uuid4().hex[:8]}"
_CHAR2_ID = f"e2e_item_char2_{uuid.uuid4().hex[:8]}"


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
    """Create two characters; item routes removed in T30.4b."""
    with _client() as client:
        for char_id, name in [(_CHAR1_ID, "E2E NPC One"), (_CHAR2_ID, "E2E NPC Two")]:
            resp = client.post(
                f"{_GRAPH}/nodes/Character",
                json={"properties": _char_props(char_id, name)},
            )
            assert resp.status_code == 200, f"Character {name} creation failed: {resp.text}"
        print(f"[seed] Characters {_CHAR1_ID} and {_CHAR2_ID} created.")

    print("\n[PASS] scenario_items completed (items routes removed in T30.4b).")


if __name__ == "__main__":
    run()
