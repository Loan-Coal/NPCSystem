"""
test_quest_writer_queries_v14.py - Unit tests for quest writer Cypher query structure.

Does NOT: execute live Neo4j transactions.

Dependencies injected: none.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

pytest.importorskip("neo4j")

from npc_engine.graph.quest.quest_writer import (
    CYPHER_CREATE_QUEST_STATE_IF_ABSENT,
    CYPHER_GET_QUEST_STATE,
    CYPHER_MERGE_QUEST_STATE,
    upsert_quest_state,
)


@dataclass
class _ResultStub:
    async def consume(self):
        return None


class _RunnerStub:
    def __init__(self):
        self.calls: list[tuple[str, dict]] = []

    async def run(self, query: str, **params):
        self.calls.append((query, params))
        return _ResultStub()


def test_merge_query_stores_choices_json() -> None:
    """CYPHER_MERGE_QUEST_STATE must include choices_json for the branch-quest round trip."""
    assert "choices_json" in CYPHER_MERGE_QUEST_STATE


def test_merge_query_places_on_create_set_before_generic_set_clause() -> None:
    normalized_query = " ".join(CYPHER_MERGE_QUEST_STATE.split())

    merge_pos = normalized_query.find("MERGE (q:QuestState {id: $id})")
    on_create_pos = normalized_query.find("ON CREATE SET q.created_at = datetime()")
    set_pos = normalized_query.find("SET q.quest_id = $quest_id")

    assert merge_pos != -1
    assert on_create_pos != -1
    assert set_pos != -1
    assert merge_pos < on_create_pos < set_pos


@pytest.mark.asyncio
async def test_upsert_quest_state_returns_detached_payload_copies() -> None:
    """Returned quest payload should not alias nested mutable input structures."""

    runner = _RunnerStub()
    state_payload = {
        "quest_id": "q1",
        "player_id": "p1",
        "reward_source_id": "system",
        "title": "Quest",
        "status": "offered",
        "objectives": [{"objective_id": "o1", "target_count": 1}],
        "objective_progress": {"o1": 0},
        "item_rewards": [{"item_id": "i1", "quantity": 1}],
        "currency_reward": {"amount": 10},
        "rewards_applied": False,
    }

    result = await upsert_quest_state(
        session=runner,
        quest_id="q1",
        player_id="p1",
        state_payload=state_payload,
    )

    result["objectives"][0]["target_count"] = 99
    result["item_rewards"][0]["quantity"] = 99
    result["objective_progress"]["o1"] = 99

    assert state_payload["objectives"][0]["target_count"] == 1
    assert state_payload["item_rewards"][0]["quantity"] == 1
    assert state_payload["objective_progress"]["o1"] == 0


def test_all_queries_carry_new_fields() -> None:
    """All three quest-state Cypher queries must carry the four new fields."""
    new_fields = ["choices_json", "chosen_choice_id", "deliver_to_id", "accepted_at_tick"]
    for query_name, query in [
        ("CYPHER_GET_QUEST_STATE", CYPHER_GET_QUEST_STATE),
        ("CYPHER_MERGE_QUEST_STATE", CYPHER_MERGE_QUEST_STATE),
        ("CYPHER_CREATE_QUEST_STATE_IF_ABSENT", CYPHER_CREATE_QUEST_STATE_IF_ABSENT),
    ]:
        for field in new_fields:
            assert field in query, f"{query_name} missing field: {field}"


def test_merge_query_sets_accepted_at_conditionally() -> None:
    """accepted_at must only be set when status is 'accepted', preserved otherwise."""
    assert "accepted_at" in CYPHER_MERGE_QUEST_STATE
    assert "CASE WHEN $status = 'accepted'" in CYPHER_MERGE_QUEST_STATE
    assert "coalesce(q.accepted_at, datetime())" in CYPHER_MERGE_QUEST_STATE


@pytest.mark.asyncio
async def test_upsert_quest_state_carries_choices_in_returned_payload() -> None:
    """upsert_quest_state must include choices in the canonical return payload."""
    runner = _RunnerStub()
    choices = [{"choice_id": "c1", "deliver_to_id": "npc_x", "reward_source_id": None,
                "currency_reward": None, "faction_id": None, "reputation_delta": 0}]
    state_payload = {
        "quest_id": "q2",
        "player_id": "p2",
        "reward_source_id": "system",
        "title": "Branch Quest",
        "status": "offered",
        "objectives": [],
        "objective_progress": {},
        "item_rewards": [],
        "currency_reward": None,
        "rewards_applied": False,
        "choices": choices,
        "chosen_choice_id": None,
        "deliver_to_id": "npc_x",
        "accepted_at_tick": None,
    }
    result = await upsert_quest_state(
        session=runner,
        quest_id="q2",
        player_id="p2",
        state_payload=state_payload,
    )
    assert result["choices"] == choices
    assert result["deliver_to_id"] == "npc_x"
    assert result["chosen_choice_id"] is None
    assert result["accepted_at_tick"] is None


def _status_payload(status: object) -> dict:
    return {
        "quest_id": "q3",
        "player_id": "p3",
        "reward_source_id": "system",
        "title": "Status Quest",
        "status": status,
        "objectives": [],
        "objective_progress": {},
        "item_rewards": [],
        "currency_reward": None,
        "rewards_applied": False,
    }


@pytest.mark.asyncio
async def test_upsert_quest_state_returns_the_plain_status_value() -> None:
    """An enum status comes back as its plain value and the payload validates as a QuestStateRecord."""
    from npc_engine.engines.quest.models import QuestStateRecord, QuestStatus

    result = await upsert_quest_state(
        session=_RunnerStub(),
        quest_id="q3",
        player_id="p3",
        state_payload=_status_payload(QuestStatus.ACCEPTED),
    )

    assert result["status"] == "accepted"
    assert QuestStateRecord.model_validate(result).status is QuestStatus.ACCEPTED


@pytest.mark.asyncio
async def test_upsert_quest_state_leaves_a_plain_string_status_unchanged() -> None:
    """A status that is already a plain string is returned as given."""
    result = await upsert_quest_state(
        session=_RunnerStub(),
        quest_id="q3",
        player_id="p3",
        state_payload=_status_payload("offered"),
    )

    assert result["status"] == "offered"
