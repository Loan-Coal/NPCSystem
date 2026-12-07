"""
Module: test_player_isolation
Layer: tests
Purpose: No two eval cases share a player, because the engine keeps one chat per player and NPC.
Dependencies: evals/preconditions, evals/generation_collection, evals/runner, evals/anti_hallucination_runner
Used by: pytest
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import anti_hallucination_runner
import runner
from generation_collection import collect_records
from preconditions import build_player_props, player_for_case


def _client() -> MagicMock:
    client = MagicMock()
    client.get.return_value.status_code = 200
    client.post.return_value.status_code = 200
    client.post.return_value.json.return_value = {"data": {"npc_response": "Hello there, traveller."}}
    return client


def _case(case_id: str, player_id: str = "player_eval") -> dict[str, Any]:
    return {
        "case_id": case_id, "seed": {"npc_id": "lira_fence", "player_id": player_id},
        "input": {"player_message": "Hello"}, "expected": [{"kind": "schema"}],
    }


def _ah_case(case_id: str) -> dict[str, Any]:
    return {
        "id": case_id, "npc_id": "lira_fence", "question": "Hello?", "expected_verdict": "grounded",
        "expected_fact_substrings": ["hello"], "category": "grounded", "notes": "", "world": "demo",
    }


def _players(client: MagicMock) -> list[str]:
    bodies = [call.kwargs["json"] for call in client.post.call_args_list]
    return [body["player_id"] for body in bodies if "player_message" in body]


def test_every_case_and_repetition_talks_as_a_different_player() -> None:
    client = _client()
    records = collect_records([_case("a"), _case("b")], [_ah_case("c"), _ah_case("d")], client, "", k=2)
    players = _players(client)
    assert len(players) == 8
    assert len(set(players)) == 8
    assert {record.player_id for record in records} == set(players)


def test_the_live_runners_isolate_cases_too() -> None:
    client = _client()
    for case in (_case("a"), _case("b")):
        runner._process_case(case, client, "")
    for ah_case in (_ah_case("c"), _ah_case("d")):
        anti_hallucination_runner._post_dialogue(ah_case, client, "")
    assert len(set(_players(client))) == 4


def test_the_player_id_is_repeatable_and_does_not_hint_at_the_case() -> None:
    player = player_for_case("case_adv_leading_betrayal", repetition=1)
    assert player == player_for_case("case_adv_leading_betrayal", repetition=1)
    assert "betrayal" not in player


def test_a_case_that_names_its_own_player_keeps_it() -> None:
    assert player_for_case("case_001", seed_player="player_1") == "player_1"


def test_eval_players_are_never_indexed_for_retrieval() -> None:
    """The embedding sync only takes active characters; many test players would crowd out real context."""
    assert build_player_props("p")["is_active"] is False
