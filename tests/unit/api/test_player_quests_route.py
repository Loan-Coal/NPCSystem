"""Unit tests for GET /v1/player/{player_id}/quests (T45.12)."""
from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from npc_engine.api.routes.quest import player_quests


def _state(quest_id: str, player_id: str, status: str = "accepted", **extra: Any) -> dict[str, Any]:
    return {
        "quest_id": quest_id,
        "player_id": player_id,
        "reward_source_id": "system",
        "title": f"Title {quest_id}",
        "status": status,
        "objectives": [],
        "objective_progress": {},
        "item_rewards": [],
        "currency_reward": None,
        "rewards_applied": False,
        **extra,
    }


class _FakeRepo:
    def __init__(self, states: dict[str, list[dict[str, Any]]]) -> None:
        self.states = states
        self.calls: list[tuple[str, int]] = []

    async def list_player_quest_states(self, *, player_id: str, limit: int = 100) -> list[dict[str, Any]]:
        self.calls.append((player_id, limit))
        return list(self.states.get(player_id, []))


def _client(repo: _FakeRepo) -> TestClient:
    app = FastAPI()
    app.include_router(player_quests.router, prefix="/v1")
    app.dependency_overrides[player_quests.get_player_quest_repo] = lambda: repo
    return TestClient(app)


def test_returns_quest_views_in_repository_order() -> None:
    """Every state of the player is mapped to a QuestView, order preserved."""
    repo = _FakeRepo(
        {
            "p1": [
                _state("q-b", "p1", "completed", currency_reward={"amount": 25}),
                _state(
                    "q-a",
                    "p1",
                    "accepted",
                    objectives=[{"objective_id": "o1", "target_count": 2}],
                    choices=[{"choice_id": "c1"}],
                    chosen_choice_id="c1",
                ),
            ]
        }
    )
    response = _client(repo).get("/v1/player/p1/quests")
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    views = body["data"]
    assert [v["quest_id"] for v in views] == ["q-b", "q-a"]
    assert views[0]["status"] == "completed"
    assert views[0]["currency_reward"] == 25
    assert views[1]["title"] == "Title q-a"
    assert views[1]["choice_ids"] == ["c1"]
    assert views[1]["chosen_choice_id"] == "c1"
    assert views[1]["objectives"][0]["objective_id"] == "o1"


def test_unknown_or_questless_player_gets_empty_list() -> None:
    """A player with no states, or an unknown one, gets an empty list and 200."""
    repo = _FakeRepo({"p1": [_state("q-a", "p1")]})
    response = _client(repo).get("/v1/player/nobody/quests")
    assert response.status_code == 200
    assert response.json()["data"] == []


def test_reads_only_the_requested_player_capped_at_100() -> None:
    """The repository is asked for the path player's rows with a limit of 100."""
    repo = _FakeRepo({"p1": [_state("q-a", "p1")], "p2": [_state("q-z", "p2")]})
    response = _client(repo).get("/v1/player/p2/quests")
    assert [v["quest_id"] for v in response.json()["data"]] == ["q-z"]
    assert repo.calls == [("p2", 100)]
