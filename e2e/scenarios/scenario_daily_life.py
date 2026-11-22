"""
scenario_daily_life.py - Schedule nodes drive NPC locations throughout the day.

NOTE: all schedule routes (POST/GET /admin/schedules/) are marked DELETE in the
T30.4 census (no KEEP consumer); all schedule creation, assignment, and query
steps have been removed pending T30.4c route deletion. Location and character
graph nodes (KEEP routes) are still seeded.
"""

from __future__ import annotations

from datetime import datetime, timezone

import httpx
import pytest

from conftest import Narrator, api_post

SCENARIO_ID = "scenario_daily_life"

LOC_BARRACKS = "loc_barracks_dl"
LOC_MARKET = "loc_market_dl"
CHAR_GUARD = "char_guard_dl"
CHAR_MERCHANT = "char_merchant_dl"


def _seed_location(client: httpx.Client, loc_id: str, name: str, tag: str) -> dict:
    return api_post(client, "/v1/graph/nodes/location", {
        "properties": {
            "id": loc_id,
            "name": name,
            "location_tag": tag,
            "descriptor": f"A {tag} in the city.",
            "last_graph_updated_at": datetime.now(timezone.utc).isoformat(),
        }
    })


def _seed_character(client: httpx.Client, char_id: str, name: str, loc_id: str) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    api_post(client, "/v1/graph/nodes/character", {
        "properties": {
            "id": char_id,
            "name": name,
            "archetype": "guard",
            "biography": f"{name} patrols the city.",
            "is_player": False,
            "is_active": True,
            "gossipy": 50,
            "credulity": 50,
            "honesty": 50,
            "created_at": now,
            "updated_at": now,
            "last_graph_updated_at": now,
        }
    })
    return api_post(client, "/v1/graph/edges/located_at", {
        "src_id": char_id,
        "dst_id": loc_id,
        "properties": {
            "arrived_at": now,
            "is_permanent_resident": False,
        },
    })


def test_daily_life_schedule_queries(http_client: httpx.Client) -> None:
    """Seed locations and characters; schedule routes removed in T30.4b."""
    n = Narrator(SCENARIO_ID)
    n.narrate("Seeding world: two locations and two characters.")

    n.step("Seed barracks location", _seed_location(http_client, LOC_BARRACKS, "Barracks", "barracks"))
    n.step("Seed market location", _seed_location(http_client, LOC_MARKET, "Market Square", "market"))
    n.step("Seed guard character", _seed_character(http_client, CHAR_GUARD, "Guard Erik", LOC_BARRACKS))
    n.step("Seed merchant character", _seed_character(http_client, CHAR_MERCHANT, "Merchant Lena", LOC_MARKET))

    n.save()
    print("\n[PASS] scenario_daily_life completed (schedule routes removed in T30.4b).")


def test_daily_life_disruption(http_client: httpx.Client) -> None:
    """Routine disruption scenario; schedule routes removed in T30.4b."""
    n = Narrator(SCENARIO_ID + "_disruption")
    n.narrate("Seeding prerequisite data: barracks, market, guard character.")

    _seed_location(http_client, LOC_BARRACKS, "Barracks", "barracks")
    _seed_location(http_client, LOC_MARKET, "Market Square", "market")
    _seed_character(http_client, CHAR_GUARD, "Guard Erik", LOC_BARRACKS)

    n.save()
    print("\n[PASS] scenario_daily_life_disruption completed (schedule routes removed in T30.4b).")
