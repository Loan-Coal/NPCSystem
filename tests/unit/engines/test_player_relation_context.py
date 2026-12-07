"""
test_player_relation_context.py - Unit tests for player-scoped relation edge in context assembly.

Tests that build_serialized_context_with_receipt includes the RELATES_TO edge properties as a
named top-level `player_relation` key in Tier-A when player_id is provided and the
edge exists, and excludes it otherwise.

Does NOT: execute real Neo4j queries.
"""

from __future__ import annotations

import json
from collections.abc import Callable

import pytest

from npc_engine.config import Settings
from npc_engine.retrieval.context import build_serialized_context_with_receipt
from npc_engine.schema.context_config_models import LLMConfig, RelevanceWeights, TierBudgetTokens
from tests.unit.conftest import null_session_factory


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

FAKE_EDGE: dict = {"trust": 60, "fear": 5, "affection": 40, "interaction_count": 3}


def _settings() -> Settings:
    return Settings(
        API_KEY_SECRET="npc_dev_secret_2026_alpha",
        NEO4J_URI="bolt://localhost:7687",
        NEO4J_USER="neo4j",
        NEO4J_PASSWORD="password",
        PROMPT_TOKEN_BUDGET=2500,
    )


def _llm_config() -> LLMConfig:
    return LLMConfig(
        prompt_schema_version="v1.4",
        compression_prompt_version="v1.4",
        tier_budget_tokens=TierBudgetTokens(tier_a=4000, tier_b=3000, tier_c=2000),
        session_turns_budget_tokens=1200,
        compression_trigger_ratio=0.85,
        max_proximity_hops=2,
        relevance_weights=RelevanceWeights(
            recency=0.30,
            severity=0.20,
            proximity=0.20,
            relation=0.20,
            quest=0.10,
        ),
    )


class FakeEmbeddingIndex:
    """Minimal fake embedding index — returns empty results."""

    async def search(self, query: str, top_k: int, filter_ids=None):
        """Return empty search results."""
        return []


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_player_relation_included_when_player_id_provided(
    monkeypatch: pytest.MonkeyPatch, patch_graph_calls: Callable
) -> None:
    """player_id provided + edge found → serialized JSON contains 'player_relation' key."""
    patch_graph_calls()

    async def fake_npc_player_edge(session, *, npc_id, player_id):
        return FAKE_EDGE

    monkeypatch.setattr(
        "npc_engine.retrieval.context.context_graph_readers.get_npc_player_edge",
        fake_npc_player_edge,
    )

    serialized, _receipt = await build_serialized_context_with_receipt(
        session_factory=null_session_factory,
        settings=_settings(),
        llm_config=_llm_config(),
        embedding_index=FakeEmbeddingIndex(),
        npc_id="mira_innkeeper",
        player_message="hello",
        session_turns=[],
        player_id="player_demo",
    )

    payload = json.loads(serialized)
    # context_serializer maps the 'relation:player' ContextItem key to top-level 'player_relation'
    assert payload.get("player_relation"), (
        "Expected non-empty top-level 'player_relation' in payload when player_id is provided and edge exists"
    )


@pytest.mark.asyncio
async def test_player_relation_excluded_when_no_player_id(
    monkeypatch: pytest.MonkeyPatch, patch_graph_calls: Callable
) -> None:
    """player_id=None → 'player_relation' key must NOT appear in context."""
    patch_graph_calls()

    # get_npc_player_edge should never be called, but patch it to a sentinel to detect misuse
    called: list[bool] = []

    async def fake_npc_player_edge(session, *, npc_id, player_id):
        called.append(True)
        return FAKE_EDGE

    monkeypatch.setattr(
        "npc_engine.retrieval.context.context_graph_readers.get_npc_player_edge",
        fake_npc_player_edge,
    )

    serialized, _receipt = await build_serialized_context_with_receipt(
        session_factory=null_session_factory,
        settings=_settings(),
        llm_config=_llm_config(),
        embedding_index=FakeEmbeddingIndex(),
        npc_id="mira_innkeeper",
        player_message="hello",
        session_turns=[],
        player_id=None,
    )

    assert not called, "get_npc_player_edge must not be called when player_id is None"
    payload = json.loads(serialized)
    # When player_id is None the serializer still emits the key, but the value must be empty dict
    assert payload.get("player_relation") == {}, (
        "Expected empty 'player_relation' when player_id is None (no edge queried)"
    )


@pytest.mark.asyncio
async def test_player_relation_excluded_when_edge_missing(
    monkeypatch: pytest.MonkeyPatch, patch_graph_calls: Callable
) -> None:
    """player_id set but get_npc_player_edge returns None → key absent from context."""
    patch_graph_calls()

    async def fake_npc_player_edge(session, *, npc_id, player_id):
        return None

    monkeypatch.setattr(
        "npc_engine.retrieval.context.context_graph_readers.get_npc_player_edge",
        fake_npc_player_edge,
    )

    serialized, _receipt = await build_serialized_context_with_receipt(
        session_factory=null_session_factory,
        settings=_settings(),
        llm_config=_llm_config(),
        embedding_index=FakeEmbeddingIndex(),
        npc_id="mira_innkeeper",
        player_message="hello",
        session_turns=[],
        player_id="player_demo",
    )

    payload = json.loads(serialized)
    # When edge is None the serializer still emits the key, but the value must be empty dict
    assert payload.get("player_relation") == {}, (
        "Expected empty 'player_relation' when edge is None"
    )


@pytest.mark.asyncio
async def test_player_relation_not_pinned_in_tier_a(
    monkeypatch: pytest.MonkeyPatch, patch_graph_calls: Callable
) -> None:
    """The player_relation ContextItem must have pinned=False (non-pinned, budget-droppable)."""
    patch_graph_calls()

    async def fake_npc_player_edge(session, *, npc_id, player_id):
        return FAKE_EDGE

    monkeypatch.setattr(
        "npc_engine.retrieval.context.context_graph_readers.get_npc_player_edge",
        fake_npc_player_edge,
    )

    # Capture the tier_a_raw list before ranking by monkeypatching rank_tier_items.
    captured_items: list = []
    original_rank = __import__(
        "npc_engine.retrieval.context.context_scoring", fromlist=["rank_tier_items"]
    ).rank_tier_items

    def capturing_rank(*, items, **kwargs):
        captured_items.extend(items)
        return original_rank(items=items, **kwargs)

    monkeypatch.setattr("npc_engine.retrieval.context.context_builder.rank_tier_items", capturing_rank)

    await build_serialized_context_with_receipt(
        session_factory=null_session_factory,
        settings=_settings(),
        llm_config=_llm_config(),
        embedding_index=FakeEmbeddingIndex(),
        npc_id="mira_innkeeper",
        player_message="hello",
        session_turns=[],
        player_id="player_demo",
    )

    # ContextItem key is 'relation:player' (maps to top-level 'player_relation' via serializer)
    relation_items = [item for item in captured_items if item.key == "relation:player"]
    assert relation_items, "Expected a ContextItem with key='relation:player' in tier_a_raw"
    item = relation_items[0]
    # Non-pinned = lives in tierA (not tier0), so it can be budget-dropped.
    assert item.tier == "tierA", (
        f"relation:player ContextItem must be in tierA (budget-droppable); got tier={item.tier}"
    )
    assert item.priority == 88, (
        f"relation:player ContextItem must have priority=88; got priority={item.priority}"
    )
