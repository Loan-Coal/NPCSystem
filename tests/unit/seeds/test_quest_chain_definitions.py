"""
Module: test_quest_chain_definitions
Layer: tests/unit
Purpose: Verify that the quest definitions demo_game seeds are accepted by the engine's parse_quest_definition.
    Lives outside demo_game because demo_game must not import npc_engine (SEV-02).
Dependencies: demo_game.seeds.seed, npc_engine quest_definition, unittest.mock (no network, no engine required)
Used by: pytest

Does NOT: touch Neo4j, the NPC Engine API, or any real I/O.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from demo_game.seeds.seed import seed_all
from npc_engine.engines.quest.quest_definition import parse_quest_definition


def _mock_client(*, node_exists: bool = False, edge_exists: bool = False) -> MagicMock:
    """Build a mock EngineClient for seed_all tests."""
    client = MagicMock()
    client.get_node.return_value = {"id": "x"} if node_exists else None
    client.get_edge.return_value = {"src_id": "a", "dst_id": "b"} if edge_exists else None
    client.get_beliefs.return_value = []
    client.upsert_node.return_value = {"data": {}}
    client.upsert_edge.return_value = {"data": {}}
    client.post_belief.return_value = {"belief_id": "b_1"}
    client.post_goal.return_value = {"goal_id": "g_1"}
    client.post_memory.return_value = {"memory_id": "m_1"}
    client.post_secret.return_value = {"secret_id": "s_1"}
    client.post_quest_generate.return_value = {"quest_id": "q_mock_1"}
    client.get_graph_edges.return_value = []
    _pledge_map: dict = {}
    client.get_pledges_for_npc.side_effect = lambda npc_id: _pledge_map.get(npc_id, [])
    return client


def _seeded_quest_payloads(client: MagicMock) -> dict[str, dict]:
    return {
        c.args[1]["id"]: c.args[1]
        for c in client.upsert_node.call_args_list
        if c.args[0] == "Quest"
    }


def test_aldric_deliver_quest_definition_parses_with_both_choices() -> None:
    """The seeded aldric_deliver_quest payload carries a definition parse_quest_definition accepts."""
    client = _mock_client()
    seed_all(client)

    payload = _seeded_quest_payloads(client)["aldric_deliver_quest"]
    assert isinstance(payload.get("definition"), str), "definition must be stored as a JSON string"
    definition = parse_quest_definition(payload["definition"])
    assert definition is not None
    assert definition.title == "Return the Ancient Amulet"
    assert [(o.objective_id, o.objective_type, o.target_id) for o in definition.objectives] == [
        ("deliver_amulet", "deliver", "ancient_amulet"),
    ]
    choices = {ch.choice_id: ch for ch in definition.choices}
    assert set(choices) == {"aldric", "lira"}
    aldric, lira = choices["aldric"], choices["lira"]
    assert (
        aldric.deliver_to_id, aldric.currency_reward, aldric.reward_source_id,
        aldric.faction_id, aldric.reputation_delta,
    ) == (
        "aldric_merchant", 50, "aldric_merchant", "city_guard", 10,
    )
    assert (
        lira.deliver_to_id, lira.currency_reward, lira.reward_source_id,
        lira.faction_id, lira.reputation_delta,
    ) == (
        "lira_fence", 80, "system", "thieves_guild", 10,
    )


_FOLLOW_UPS = {
    "demo_patrol_duty": (
        "Patrol Duty", 20,
        [("visit", "loc_market_square"), ("visit", "loc_tavern"), ("talk", "captain_sorn")],
    ),
    "demo_captain_report": ("Report to the Captain", 15, [("talk", "captain_sorn")]),
    "demo_missing_goods": (
        "The Missing Goods", 20,
        [("visit", "loc_market_square"), ("talk", "aldric_merchant")],
    ),
    "demo_fence_confrontation": ("Confront the Fence", 15, [("talk", "lira_fence")]),
}


@pytest.mark.parametrize("quest_id", sorted(_FOLLOW_UPS))
def test_follow_up_quest_definitions_parse(quest_id: str) -> None:
    client = _mock_client()
    seed_all(client)

    title, pays, objectives = _FOLLOW_UPS[quest_id]
    definition = parse_quest_definition(_seeded_quest_payloads(client)[quest_id].get("definition"))
    assert definition is not None
    assert definition.title == title
    assert definition.currency_reward == pays
    assert definition.reward_source_id == "system"
    assert definition.choices == []
    assert [
        (o.objective_id, o.objective_type, o.target_id) for o in definition.objectives
    ] == [(f"{t}_{target}", t, target) for t, target in objectives]
