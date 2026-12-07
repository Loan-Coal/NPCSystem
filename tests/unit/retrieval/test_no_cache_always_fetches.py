"""
Layer: test (unit)
Purpose: RED anchor for T42.5 — without a cache, every build_context call reaches the
         graph reader, so a new event appears in the second context.

Does NOT: connect to Neo4j or any external service.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import pytest

from npc_engine.config import Settings
from npc_engine.retrieval.context.context_merger import ContextItem
from npc_engine.retrieval.dialogue_context.dialogue_context_adapter import (
    Neo4jDialogueContextAdapter,
)
from npc_engine.schema.context_config_models import LLMConfig, RelevanceWeights, TierBudgetTokens
from tests.unit.conftest import null_session_factory


class _FakeGraphDB:
    """Fake GraphDB that opens null sessions."""

    async def connect(self) -> None:
        pass

    def get_session(self) -> Any:
        return null_session_factory()


class _FakeEmbeddingIndex:
    async def search(self, query: str, top_k: int, filter_ids: Any = None) -> list[Any]:
        return []


def _settings() -> Settings:
    return Settings(NEO4J_PASSWORD="not_the_default_pw", RAG_TOP_K=5)


def _llm_config() -> LLMConfig:
    return LLMConfig(
        prompt_schema_version="v1.4",
        compression_prompt_version="v1.4",
        tier_budget_tokens=TierBudgetTokens(tier_a=4000, tier_b=3000, tier_c=2000),
        session_turns_budget_tokens=1200,
        compression_trigger_ratio=0.85,
        max_proximity_hops=2,
        relevance_weights=RelevanceWeights(
            recency=0.30, severity=0.20, proximity=0.20, relation=0.20, quest=0.10,
        ),
    )


@pytest.mark.asyncio
async def test_second_build_sees_new_event(
    monkeypatch: pytest.MonkeyPatch,
    patch_graph_calls: Callable,
) -> None:
    """With no cache, every build goes to the reader; the second context carries the new event.

    RED today: the cache serves stale profile data on the second call, so evt_new never
    appears. After T42.5 removes the cache, both calls reach the reader and the second
    context contains the new event.
    """
    call_count = [0]

    async def _events_reader(session: Any, *, npc_id: str, limit: int = 5) -> list[Any]:
        call_count[0] += 1
        if call_count[0] == 1:
            return []
        return [{"id": "evt_new", "summary": "new event happened", "type": "rumor"}]

    patch_graph_calls()

    monkeypatch.setattr(
        "npc_engine.retrieval.context.context_graph_readers.get_events_for_npc",
        _events_reader,
    )

    def _fake_assemble(
        npc_id: str,
        character_bundle: Any,
        events: list[Any],
        **kwargs: Any,
    ) -> list[ContextItem]:
        items: list[ContextItem] = [
            ContextItem(
                key=f"character:{npc_id}",
                text=json.dumps({"id": npc_id}),
                tier="tierA",
                priority=100,
            )
        ]
        for ev in events:
            items.append(
                ContextItem(
                    key=f"event:{ev.get('id', '?')}",
                    text=json.dumps(ev),
                    tier="tierA",
                    priority=70,
                )
            )
        return items

    monkeypatch.setattr(
        "npc_engine.retrieval.context.context_tier_builders.assemble_tier_a_context",
        _fake_assemble,
    )

    adapter = Neo4jDialogueContextAdapter(
        graph_db=_FakeGraphDB(),
        settings=_settings(),
        llm_config=_llm_config(),
        embedding_index=_FakeEmbeddingIndex(),
    )

    await adapter.build_context(
        npc_id="npc_1",
        player_message="hello",
        session_turns=[],
        emotion_state=None,
        session_id=None,
        skip_rag=True,
        player_id=None,
        explicit_node_ids=frozenset(),
    )

    ctx2, _, _ = await adapter.build_context(
        npc_id="npc_1",
        player_message="hello",
        session_turns=[],
        emotion_state=None,
        session_id=None,
        skip_rag=True,
        player_id=None,
        explicit_node_ids=frozenset(),
    )

    assert "evt_new" in ctx2, (
        f"second context must contain evt_new after cache removal; got:\n{ctx2[:300]}"
    )
