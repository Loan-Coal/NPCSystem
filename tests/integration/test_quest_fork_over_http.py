"""
Layer: tests/integration
Purpose: ISSUE-394. Prove the quest fork over HTTP on the eval stack: a deliver quest with two choices and
    two UNLOCKS edges is locked, accepted, refused without a choice or without the item, completed with
    choice 1 (balance, standing, item owner, next_quest_ids), replayed under a new action_id with no second
    payment, and final against choice 2. A second player taking choice 2 unlocks the other follow-up.
Does NOT: use the seeded amulet or player_demo; each test creates its own players, items and quests through
    /v1/graph/* and deletes them afterwards. It does not seed the world. Talks to the eval API at
    EVAL_BASE_URL with EVAL_API_KEY; uses Neo4j (NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD) for cleanup only,
    because the graph API has no delete.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

import httpx
import pytest
from neo4j import GraphDatabase

_BASE_URL = os.getenv("EVAL_BASE_URL", "http://127.0.0.1:8001")
_API_KEY = os.getenv("EVAL_API_KEY", "local_dev_secret_change_this_2026")
_START_GOLD = 100
_PAY_ONE = 50
_PAY_TWO = 80
_STANDING_DELTA = 10
_CHOICE_ONE = "keep"
_CHOICE_TWO = "sell"
_NPC_ONE = "aldric_merchant"
_NPC_TWO = "lira_fence"
_FACTION_ONE = "city_guard"
_FACTION_TWO = "thieves_guild"

_CYPHER_CLEANUP = """
MATCH (n) WHERE n.id IN $ids OR (n:QuestState AND n.id ENDS WITH $state_suffix)
OPTIONAL MATCH (n)-[:TRIGGERED_BY|ABOUT|INVOLVES]-(e:Event)
DETACH DELETE n, e
"""
_CYPHER_FOLLOW_UP_EVENTS = """
MATCH (e:Event) WHERE e.id CONTAINS $tag DETACH DELETE e
"""


@dataclass(frozen=True)
class _Fork:
    """Ids of one test's world: a player, the item, the fork quest and its two follow-ups."""

    tag: str
    player: str
    item: str
    quest: str
    follow_one: str
    follow_two: str


class _Api:
    """Thin authenticated client over the eval API."""

    def __init__(self, client: httpx.Client) -> None:
        self._client = client

    def node(self, node_type: str, props: dict[str, Any]) -> None:
        """Upsert a node and require success."""
        r = self._client.post(f"/v1/graph/nodes/{node_type}", json={"properties": props})
        assert r.status_code == 200, r.text

    def edge(self, edge_type: str, src: str, dst: str, props: dict[str, Any] | None = None) -> None:
        """Upsert an edge and require success."""
        body = {"src_id": src, "dst_id": dst, "properties": props or {}}
        r = self._client.post(f"/v1/graph/edges/{edge_type}", json=body)
        assert r.status_code == 200, r.text

    def get(self, path: str) -> Any:
        """Return the `data` of a successful GET."""
        r = self._client.get(path)
        assert r.status_code == 200, r.text
        return r.json()["data"]

    def act(self, player: str, action: dict[str, Any], action_id: str | None = None) -> httpx.Response:
        """POST one action under a fresh action_id unless one is given."""
        body = {"action_id": action_id or str(uuid4()), "player_id": player, "action": action}
        return self._client.post("/v1/action", json=body)

    def accept(self, player: str, quest: str) -> httpx.Response:
        """Accept a quest."""
        return self.act(player, {"type": "accept_quest", "quest_id": quest})

    def complete(self, player: str, quest: str, choice: str | None = None, action_id: str | None = None) -> httpx.Response:
        """Complete a quest, with a choice when given."""
        action: dict[str, Any] = {"type": "complete_quest", "quest_id": quest}
        if choice is not None:
            action["choice_id"] = choice
        return self.act(player, action, action_id)

    def balance(self, player: str) -> int:
        """Return the player's currency balance."""
        return int(self.get(f"/v1/graph/nodes/Character/{player}")["currency_balance"])

    def standing(self, player: str, faction: str) -> int:
        """Return the player's standing with a faction, 0 when there is no edge."""
        rows = self.get(f"/v1/graph/characters/{player}/reputation")
        return next((int(r["standing"]) for r in rows if r["faction_id"] == faction), 0)

    def owners(self, item: str) -> set[str]:
        """Return the ids that own the item."""
        return {e["src_id"] for e in self.get(f"/v1/graph/edges/OWNS?dst_id={item}")}

    def quest_log(self, player: str) -> dict[str, str]:
        """Return quest_id -> status for the player's quest log."""
        rows = self.get(f"/v1/player/{player}/quests")
        return {r["quest_id"]: str(getattr(r["status"], "value", r["status"])) for r in rows}


def _definition(title: str, objective_target: str, choices: list[dict[str, Any]] | None = None) -> str:
    """Return a quest definition JSON string: one deliver or visit objective, optional choices."""
    kind = "deliver" if choices else "visit"
    body: dict[str, Any] = {
        "title": title,
        "objectives": [
            {"objective_id": f"{kind}_{objective_target}", "target_count": 1, "objective_type": kind,
             "target_id": objective_target}
        ],
        "currency_reward": 20,
    }
    if choices:
        body["choices"] = choices
        body.pop("currency_reward")
    return json.dumps(body, separators=(",", ":"))


def _choices() -> list[dict[str, Any]]:
    """Return the two choices of the fork: deliver to a different NPC for a different pay and faction."""
    return [
        {"choice_id": _CHOICE_ONE, "deliver_to_id": _NPC_ONE, "currency_reward": _PAY_ONE,
         "faction_id": _FACTION_ONE, "reputation_delta": _STANDING_DELTA},
        {"choice_id": _CHOICE_TWO, "deliver_to_id": _NPC_TWO, "currency_reward": _PAY_TWO,
         "faction_id": _FACTION_TWO, "reputation_delta": _STANDING_DELTA},
    ]


def _build_world(api: _Api, tag: str, player_suffix: str) -> _Fork:
    """Create one player, one item, the fork quest and two follow-ups; return their ids."""
    fork = _Fork(
        tag=tag, player=f"fk-p{player_suffix}-{tag}", item=f"fk-item-{tag}",
        quest=f"fk-q-{tag}", follow_one=f"fk-f1-{tag}", follow_two=f"fk-f2-{tag}",
    )
    now = datetime.now(timezone.utc).isoformat()
    api.node("Character", {
        "id": fork.player, "name": "Fork Tester", "archetype": "adventurer", "faction": "neutral",
        "biography": "Created by the quest fork test.", "is_player": True, "is_active": True,
        "gossipy": 50, "credulity": 50, "honesty": 60, "currency_balance": _START_GOLD,
        "created_at": now, "updated_at": now, "last_graph_updated_at": now,
    })
    api.node("Item", {"id": fork.item, "name": "Fork Relic", "type": "artifact", "value": 0,
                      "rarity": "unique", "is_unique": "true", "description": "A test relic."})
    for quest_id, title in ((fork.follow_one, "Follow-up one"), (fork.follow_two, "Follow-up two")):
        api.node("Quest", {"id": quest_id, "description": title, "quest_giver_id": _NPC_ONE, "created_at": now,
                           "success_condition": "visit the tavern", "status": "offered", "severity": 10,
                           "definition": _definition(title, "loc_tavern")})
    api.node("Quest", {"id": fork.quest, "description": "Return the relic.", "quest_giver_id": _NPC_ONE, "created_at": now,
                       "success_condition": f"player delivers {fork.item}", "status": "offered", "severity": 30,
                       "definition": _definition("Return the relic", fork.item, _choices())})
    api.edge("UNLOCKS", fork.quest, fork.follow_one, {"on_outcome": "choice", "on_choice_id": _CHOICE_ONE})
    api.edge("UNLOCKS", fork.quest, fork.follow_two, {"on_outcome": "choice", "on_choice_id": _CHOICE_TWO})
    return fork


def _cleanup(fork: _Fork) -> None:
    """Delete every node this test's world created, with the events the app wrote for it."""
    uri = os.getenv("NEO4J_URI", "")
    user = os.getenv("NEO4J_USER", "")
    password = os.getenv("NEO4J_PASSWORD", "")
    if not (uri and user and password):
        return
    ids = [fork.player, fork.item, fork.quest, fork.follow_one, fork.follow_two]
    driver = GraphDatabase.driver(uri, auth=(user, password))
    try:
        with driver.session() as session:
            session.run(_CYPHER_CLEANUP, ids=ids, state_suffix=f":{fork.player}").consume()
            session.run(_CYPHER_FOLLOW_UP_EVENTS, tag=fork.tag).consume()
    finally:
        driver.close()


@pytest.fixture
def api() -> Iterator[_Api]:
    """Yield an authenticated client on the eval API; skip when the stack or Neo4j is not set up."""
    if not (os.getenv("NEO4J_URI") and os.getenv("NEO4J_USER") and os.getenv("NEO4J_PASSWORD")):
        pytest.skip("NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD required to clean up after the test")
    client = httpx.Client(base_url=_BASE_URL, headers={"Authorization": f"Bearer {_API_KEY}"}, timeout=30.0)
    try:
        client.get("/health").raise_for_status()
    except httpx.HTTPError as exc:
        client.close()
        pytest.skip(f"eval stack not reachable at {_BASE_URL}: {exc}")
    try:
        yield _Api(client)
    finally:
        client.close()


@pytest.fixture
def world(api: _Api) -> Iterator[_Fork]:
    """Yield a fresh fork world for player 1 and delete it afterwards."""
    fork = _build_world(api, uuid4().hex[:8], "1")
    try:
        yield fork
    finally:
        _cleanup(fork)


@pytest.fixture
def second_world(api: _Api) -> Iterator[_Fork]:
    """Yield a second fork world, for the player who takes choice 2, and delete it afterwards."""
    fork = _build_world(api, uuid4().hex[:8], "2")
    try:
        yield fork
    finally:
        _cleanup(fork)


def test_quest_fork_choice_one_flow(api: _Api, world: _Fork) -> None:
    """Player 1 walks the whole fork over HTTP: refusals, completion with choice 1, replay, final choice."""
    quest, player = world.quest, world.player

    locked = api.accept(player, world.follow_one)
    assert locked.status_code == 409
    assert locked.json()["error"]["code"] == "QUEST_LOCKED"

    assert api.accept(player, quest).status_code == 200

    no_choice = api.complete(player, quest)
    assert no_choice.status_code == 409
    assert no_choice.json()["error"]["code"] == "QUEST_CHOICE_REQUIRED"

    no_item = api.complete(player, quest, _CHOICE_ONE)
    assert no_item.status_code == 409
    assert no_item.json()["error"]["code"] == "QUEST_OBJECTIVES_UNMET"
    assert [d["reason"] for d in no_item.json()["error"]["details"]] == [f"deliver_{world.item}"]
    assert api.balance(player) == _START_GOLD

    api.edge("OWNS", player, world.item, {"acquired_at": "2026-01-01T00:00:00+00:00"})

    done = api.complete(player, quest, _CHOICE_ONE)
    assert done.status_code == 200, done.text
    data = done.json()["data"]
    assert data["type"] == "complete_quest"
    assert data["next_quest_ids"] == [world.follow_one]
    assert api.balance(player) == _START_GOLD + _PAY_ONE
    assert api.standing(player, _FACTION_ONE) == _STANDING_DELTA
    assert api.standing(player, _FACTION_TWO) == 0
    assert api.owners(world.item) == {_NPC_ONE}

    again = api.complete(player, quest, _CHOICE_ONE)
    assert again.status_code == 200, again.text
    assert again.json()["data"]["next_quest_ids"] == [world.follow_one]
    assert api.balance(player) == _START_GOLD + _PAY_ONE
    assert api.standing(player, _FACTION_ONE) == _STANDING_DELTA

    final = api.complete(player, quest, _CHOICE_TWO)
    assert final.status_code == 409
    assert final.json()["error"]["code"] == "QUEST_CHOICE_FINAL"
    assert api.balance(player) == _START_GOLD + _PAY_ONE

    log = api.quest_log(player)
    assert log[quest] == "completed"
    assert world.follow_one in log
    assert world.follow_two not in log


def test_quest_fork_choice_two_unlocks_the_other_follow_up(api: _Api, second_world: _Fork) -> None:
    """Player 2 completing with choice 2 is offered follow-up two and not follow-up one."""
    world = second_world
    api.edge("OWNS", world.player, world.item, {"acquired_at": "2026-01-01T00:00:00+00:00"})
    assert api.accept(world.player, world.quest).status_code == 200

    done = api.complete(world.player, world.quest, _CHOICE_TWO)

    assert done.status_code == 200, done.text
    assert done.json()["data"]["next_quest_ids"] == [world.follow_two]
    assert api.balance(world.player) == _START_GOLD + _PAY_TWO
    assert api.standing(world.player, _FACTION_TWO) == _STANDING_DELTA
    assert api.owners(world.item) == {_NPC_TWO}
    log = api.quest_log(world.player)
    assert world.follow_two in log
    assert world.follow_one not in log
    locked = api.accept(world.player, world.follow_one)
    assert locked.status_code == 409
    assert locked.json()["error"]["code"] == "QUEST_LOCKED"
