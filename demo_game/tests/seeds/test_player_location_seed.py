"""
Layer: demo_game (tests)
Purpose: T47.6 / ISSUE-515 — seeding places player_demo at loc_tavern with arrived_at_tick,
         and seeding again never moves a player who already has a location.
Does NOT: touch a live engine; the client is an in-memory fake of the edge endpoints.
"""

from __future__ import annotations

from unittest.mock import MagicMock

from demo_game.seeds.seed import seed_all

_PLAYER = "player_demo"
_START = "loc_tavern"
_ELSEWHERE = "loc_market_square"


class _EdgeStore:
    """In-memory stand-in for the edge endpoints of EngineClient."""

    def __init__(self) -> None:
        self.edges: dict[tuple[str, str, str], dict] = {}
        self.client = MagicMock()
        self.client.get_node.return_value = None
        self.client.get_beliefs.return_value = []
        self.client.upsert_node.return_value = {"data": {}}
        self.client.post_belief.return_value = {"belief_id": "b_1"}
        self.client.post_goal.return_value = {"goal_id": "g_1"}
        self.client.post_memory.return_value = {"memory_id": "m_1"}
        self.client.post_secret.return_value = {"secret_id": "s_1"}
        self.client.post_quest_generate.return_value = {"quest_id": "q_mock_1"}
        self.client.get_pledges_for_npc.return_value = []
        self.client.get_edge.side_effect = self._get_edge
        self.client.upsert_edge.side_effect = self._upsert_edge
        self.client.get_graph_edges.side_effect = self._get_graph_edges
        self.upserts: list[tuple[str, str, str]] = []

    def _get_edge(self, edge_type: str, src: str, dst: str) -> dict | None:
        return self.edges.get((edge_type, src, dst))

    def _upsert_edge(self, edge_type: str, src: str, dst: str, props: dict | None = None) -> dict:
        self.edges[(edge_type, src, dst)] = dict(props or {})
        self.upserts.append((edge_type, src, dst))
        return {"data": {}}

    def _get_graph_edges(
        self,
        edge_type: str,
        limit: int = 100,
        offset: int = 0,
        src_id: str | None = None,
        dst_id: str | None = None,
    ) -> list[dict]:
        found = [
            {"src_id": s, "dst_id": d, **props}
            for (t, s, d), props in self.edges.items()
            if t == edge_type and src_id in (None, s) and dst_id in (None, d)
        ]
        return found[:limit]

    def player_locations(self) -> list[str]:
        return [d for (t, s, d) in self.edges if t == "LOCATED_AT" and s == _PLAYER]


def test_seed_places_player_at_the_tavern_with_arrival_tick() -> None:
    """A fresh seed writes one LOCATED_AT edge from player_demo to loc_tavern carrying arrived_at_tick."""
    store = _EdgeStore()

    seed_all(store.client)

    assert store.player_locations() == [_START]
    props = store.edges[("LOCATED_AT", _PLAYER, _START)]
    assert isinstance(props.get("arrived_at_tick"), int)
    assert props["arrived_at_tick"] >= 0


def test_reseed_does_not_move_a_player_who_has_moved() -> None:
    """Once the player stands elsewhere, seeding again leaves that one location alone."""
    store = _EdgeStore()
    seed_all(store.client)
    assert store.player_locations() == [_START]
    del store.edges[("LOCATED_AT", _PLAYER, _START)]
    store.edges[("LOCATED_AT", _PLAYER, _ELSEWHERE)] = {"arrived_at_tick": 9}
    store.upserts.clear()

    seed_all(store.client)

    assert store.player_locations() == [_ELSEWHERE]
    assert store.edges[("LOCATED_AT", _PLAYER, _ELSEWHERE)] == {"arrived_at_tick": 9}
    assert [u for u in store.upserts if u[0] == "LOCATED_AT" and u[1] == _PLAYER] == []


def test_reseed_keeps_the_start_edge_unchanged() -> None:
    """Seeding twice from scratch leaves exactly one location edge, with its first arrived_at_tick."""
    store = _EdgeStore()
    seed_all(store.client)
    assert store.player_locations() == [_START]
    first = dict(store.edges[("LOCATED_AT", _PLAYER, _START)])

    seed_all(store.client)

    assert store.player_locations() == [_START]
    assert store.edges[("LOCATED_AT", _PLAYER, _START)] == first
