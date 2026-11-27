"""
scenario_quest_generation.py - Quest generation engine: slot-filling and quest node creation.

Scenario:
  1. Create a character (archetype: merchant) as quest giver.
  2. Call POST /v1/admin/quests/generate with the character ID.
  3. Assert a quest node is created with a non-empty description.
  4. Call GET /v1/admin/quests/{quest_id} to verify the quest node exists.

NOTE: POST /admin/items/{character_id} is marked DELETE in the T30.4 census;
item pre-seeding has been removed pending T30.4c route deletion.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone

import httpx

from conftest import Narrator, api_get, api_patch, api_post, char_props

_ADMIN: str = os.getenv("NPC_ADMIN_URL", "http://localhost:8081") + "/v1/admin"

SCENARIO_ID = "scenario_quest_generation"

GIVER_ID = "qg_char_merchant_001"
ITEM_ID = "qg_item_sword_001"


def test_quest_generation(http_client: httpx.Client) -> None:
    n = Narrator(SCENARIO_ID)
    now = datetime.now(timezone.utc).isoformat()
    graph = "/v1/graph"

    generated_quest_id: str | None = None

    try:
        # Reset pacing rate so this test is not affected by stale DB state from prior runs.
        api_patch(http_client, f"{graph}/nodes/WorldState/world", {"properties": {"quest_generation_rate": 1.0}})

        n.narrate("Create a merchant character who will give a quest.")
        n.step("Create merchant character", api_post(http_client, f"{graph}/nodes/Character", {
            "properties": char_props(GIVER_ID, "Merchant Bob", is_player=False, archetype="merchant", now=now),
        }))

        n.narrate("Generate a quest for the merchant.")
        gen_resp = api_post(http_client, f"{_ADMIN}/quests/generate", {
            "quest_giver_id": GIVER_ID,
        })
        n.step("Generate quest", gen_resp)

        assert gen_resp["status"] == 200, f"Generate quest failed: {gen_resp['body']}"
        data = gen_resp["body"].get("data", {})
        generated_quest_id = data.get("quest_id")
        description = data.get("description", "")
        assert generated_quest_id, f"Expected quest_id in response; got: {data}"
        assert description, f"Expected non-empty description; got: {data}"

        n.narrate(f"Verify the quest node exists: {generated_quest_id}.")
        quest_resp = api_get(http_client, f"{_ADMIN}/quests/{generated_quest_id}")
        n.step("Get quest node", quest_resp)

        assert quest_resp["status"] == 200, f"Get quest failed: {quest_resp['body']}"
        quest_data = quest_resp["body"].get("data", {}).get("quest", {})
        assert quest_data.get("id") == generated_quest_id
        assert quest_data.get("quest_giver_id") == GIVER_ID
        assert quest_data.get("status") == "offered"

    finally:
        n.save()
