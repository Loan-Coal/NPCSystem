"""
Layer: test (unit)
Purpose: RED anchor for T41.8 — context reads run concurrently through one session factory.
Does NOT: execute real Neo4j queries.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import AsyncMock

import pytest

from npc_engine.config import Settings
from npc_engine.retrieval.context import context_builder, context_graph_readers
from npc_engine.schema.context_config_models import LLMConfig, RelevanceWeights, TierBudgetTokens


class _ConcurrencyProbe:
    """Fake session factory that tracks peak concurrent open sessions."""

    def __init__(self) -> None:
        self.peak: int = 0
        self._current: int = 0

    @asynccontextmanager
    async def _session_ctx(self) -> AsyncIterator[object]:
        self._current += 1
        self.peak = max(self.peak, self._current)
        await asyncio.sleep(0)
        try:
            yield object()
        finally:
            self._current -= 1

    def factory(self) -> Any:
        """Return one async context manager per call — the SessionFactory interface."""
        return self._session_ctx()


class _FakeEmbeddingIndex:
    async def search(self, query: str, top_k: int, filter_ids: Any = None) -> list:
        return []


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
            recency=0.30, severity=0.20, proximity=0.20, relation=0.20, quest=0.10,
        ),
    )


@pytest.mark.asyncio
async def test_cold_build_opens_sessions_concurrently(
    patch_graph_calls: Callable,
) -> None:
    """Cold-build (no cache) must open more than one session concurrently.

    Before T41.8: builder takes session: AsyncSession, never calls the probe as a
    factory → peak stays 0 → assertion fails with the right reason.
    After T41.8: builder takes session_factory, concurrent reads each open their
    own session → peak > 1 → passes.
    """
    from npc_engine.retrieval.context.context_builder import build_serialized_context_with_receipt

    probe = _ConcurrencyProbe()
    patch_graph_calls()

    _ctx, _receipt = await build_serialized_context_with_receipt(
        session_factory=probe.factory,
        settings=_settings(),
        llm_config=_llm_config(),
        embedding_index=_FakeEmbeddingIndex(),
        npc_id="npc_1",
        player_message="hello",
        session_turns=[],
    )

    assert probe.peak > 1, (
        f"Expected concurrent session opens (peak > 1) but got peak={probe.peak}. "
        "The builder must open independent reads concurrently via asyncio.gather."
    )


async def _cold_build(probe: _ConcurrencyProbe) -> None:
    await context_builder.build_serialized_context_with_receipt(
        session_factory=probe.factory,
        settings=_settings(),
        llm_config=_llm_config(),
        embedding_index=_FakeEmbeddingIndex(),
        npc_id="npc_1",
        player_message="hello",
        session_turns=[],
        player_id="player_1",
    )


@pytest.mark.asyncio
async def test_every_read_opens_its_own_session(patch_graph_calls: Callable) -> None:
    """DEC-367: no two graph reads share a session, so any independent pair can overlap."""
    patch_graph_calls()
    await _cold_build(_ConcurrencyProbe())

    readers = {
        id(reader): reader
        for module in (context_graph_readers, context_builder)
        for reader in vars(module).values()
        if isinstance(reader, AsyncMock)
    }
    sessions = [
        call.kwargs["session"] if "session" in call.kwargs else call.args[0]
        for reader in readers.values()
        for call in reader.await_args_list
    ]
    assert len(sessions) > 15
    assert len({id(session) for session in sessions}) == len(sessions)


@pytest.mark.asyncio
async def test_concurrent_reads_fill_but_never_exceed_the_bound(patch_graph_calls: Callable) -> None:
    """The 13 profile and belief reads are independent: they reach the cap and stop there."""
    patch_graph_calls()
    probe = _ConcurrencyProbe()
    await _cold_build(probe)
    assert probe.peak == context_builder._CONTEXT_READ_CONCURRENCY


@pytest.mark.asyncio
async def test_a_failed_read_raises_its_own_error(
    patch_graph_calls: Callable, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A reader's exception reaches the caller unwrapped, as it did when reads were serial."""
    patch_graph_calls()
    monkeypatch.setattr(context_graph_readers, "get_traits", AsyncMock(side_effect=RuntimeError("graph down")))
    with pytest.raises(RuntimeError, match="graph down"):
        await _cold_build(_ConcurrencyProbe())
