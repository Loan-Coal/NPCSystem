"""
test_context_metrics_observability_v14.py - Tests context pipeline metrics emission.

Does NOT: execute real Neo4j queries.

Dependencies injected: Monkeypatched readers and embedding index.
"""

from __future__ import annotations

from collections.abc import Callable

import pytest

from npc_engine.config import Settings
from npc_engine.retrieval.context import build_serialized_context_with_receipt
from npc_engine.retrieval.context import ContextItem
from npc_engine.schema.context_config_models import LLMConfig, RelevanceWeights, TierBudgetTokens
from npc_engine.utils.metrics import get_counter_value, reset_metrics_registry
from tests.unit.conftest import null_session_factory


class FakeEmbeddingIndex:
    """Simple fake embedding index for context metric tests."""

    async def search(self, query: str, top_k: int, filter_ids=None):
        return [{"id": "r1", "score": 0.9, "payload": {"summary": "rumor", "severity": 75}}]


def _llm_config() -> LLMConfig:
    return LLMConfig(
        prompt_schema_version="v1.4",
        compression_prompt_version="v1.4",
        tier_budget_tokens=TierBudgetTokens(tier_a=500, tier_b=300, tier_c=200),
        session_turns_budget_tokens=200,
        compression_trigger_ratio=0.9,
        max_proximity_hops=2,
        relevance_weights=RelevanceWeights(
            recency=0.30,
            severity=0.2,
            proximity=0.2,
            relation=0.2,
            quest=0.1,
        ),
    )


def setup_function() -> None:
    reset_metrics_registry()


@pytest.mark.asyncio
async def test_context_builder_emits_tier_item_count_metric(
    patch_graph_calls: Callable,
) -> None:
    """Context build emits context_items_selected_total for tier A."""
    patch_graph_calls(tier_a_items=[
        ContextItem(key="character:npc_1", text='{"id":"npc_1"}', tier="tierA", priority=80)
    ])
    settings = Settings(API_KEY_SECRET="npc_dev_secret_2026_alpha")
    await build_serialized_context_with_receipt(
        session_factory=null_session_factory,
        settings=settings,
        llm_config=_llm_config(),
        embedding_index=FakeEmbeddingIndex(),
        npc_id="npc_1",
        player_message="hello",
        session_turns=["player: hi"],
    )
    tier_a_items = get_counter_value("context_items_selected_total", labels={"tier": "tiera"})
    assert tier_a_items >= 1.0


@pytest.mark.asyncio
async def test_context_builder_emits_tier_token_metric(
    patch_graph_calls: Callable,
) -> None:
    """Context build emits context_tier_tokens for tier B."""
    patch_graph_calls(tier_a_items=[
        ContextItem(key="character:npc_1", text='{"id":"npc_1"}', tier="tierA", priority=80)
    ])
    settings = Settings(API_KEY_SECRET="npc_dev_secret_2026_alpha")
    await build_serialized_context_with_receipt(
        session_factory=null_session_factory,
        settings=settings,
        llm_config=_llm_config(),
        embedding_index=FakeEmbeddingIndex(),
        npc_id="npc_1",
        player_message="hello",
        session_turns=["player: hi"],
    )
    tier_b_tokens = get_counter_value("context_tier_tokens", labels={"tier": "tierb"})
    assert tier_b_tokens > 0.0
