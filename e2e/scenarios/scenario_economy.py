"""
scenario_economy.py - Economy engine: pricing and trade offer evaluation (Phase 4.4).

NOTE: all economy and items routes are marked DELETE in the T30.4 census (no KEEP
consumer); pricing, trade, and item-creation steps have been removed pending T30.4c
route deletion. Character and location creation (graph routes, KEEP) is retained.
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone

import httpx

from e2e.scenarios.conftest import Narrator, api_post, char_props, loc_props

SCENARIO_ID = "scenario_economy"
_GRAPH = "/v1/graph"
_ADMIN: str = os.getenv("NPC_ADMIN_URL", "http://localhost:8081") + "/v1/admin"


def test_economy_trade(http_client: httpx.Client) -> None:
    """Seed buyer, seller, and location; economy routes removed in T30.4b."""
    n = Narrator(SCENARIO_ID)
    suffix = uuid.uuid4().hex[:8]
    now = datetime.now(timezone.utc).isoformat()

    buyer_id = f"eco_buyer_{suffix}"
    seller_id = f"eco_seller_{suffix}"
    location_id = f"eco_location_{suffix}"

    n.narrate("Seed buyer, seller, and a frontier location for the trade scenario.")

    buyer_props = char_props(buyer_id, "Economy Buyer", is_player=True, now=now)
    buyer_props = {**buyer_props, "currency_balance": 100}

    n.step("Create buyer with 100 currency", api_post(http_client, f"{_GRAPH}/nodes/Character", {
        "properties": buyer_props,
    }))

    n.step("Create seller", api_post(http_client, f"{_GRAPH}/nodes/Character", {
        "properties": char_props(seller_id, "Economy Seller", is_player=False, now=now),
    }))

    n.step("Create frontier location", api_post(http_client, f"{_GRAPH}/nodes/Location", {
        "properties": {
            **loc_props(location_id, "Economy Test Frontier", location_tag="frontier", now=now),
            "location_type": "frontier",
        },
    }))

    n.save()
    print("\n[PASS] scenario_economy completed (economy/items routes removed in T30.4b).")
