"""
Tests for causality_service and causality_queries.
"""
from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from npc_engine.graph.knowledge.causality_queries import (
    get_causes,
    get_consequence_chain,
)
from npc_engine.graph.knowledge.causality_service import record_causation


# ---------------------------------------------------------------------------
# record_causation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_record_causation_calls_run_with_correct_params() -> None:
    session = AsyncMock()
    await record_causation(
        session,
        effect_node_id="event-B",
        effect_node_type="event",
        cause_event_id="event-A",
        causation_strength=90,
        cause_type="direct",
        tick_lag=2,
    )
    session.run.assert_called_once()
    _, kwargs = session.run.call_args
    assert kwargs["effect_node_id"] == "event-B"
    assert kwargs["cause_event_id"] == "event-A"
    assert kwargs["causation_strength"] == 90
    assert kwargs["cause_type"] == "direct"
    assert kwargs["tick_lag"] == 2


@pytest.mark.asyncio
async def test_record_causation_accepts_quest_node_type() -> None:
    session = AsyncMock()
    await record_causation(
        session,
        effect_node_id="quest-X",
        effect_node_type="quest",
        cause_event_id="event-A",
        causation_strength=80,
        cause_type="narrative",
        tick_lag=0,
    )
    session.run.assert_called_once()


# ---------------------------------------------------------------------------
# get_consequence_chain (query layer)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_consequence_chain_returns_chain() -> None:
    rows = [{"node_id": "event-B", "depth": 1}]

    async def _mock_run(*args: object, **kwargs: object) -> object:
        async def _records() -> object:
            for r in rows:
                yield r
        return _records()

    session = AsyncMock()
    session.run = _mock_run
    result = await get_consequence_chain(session, root_event_id="event-A", max_depth=3)
    assert result[0]["node_id"] == "event-B"


@pytest.mark.asyncio
async def test_get_consequence_chain_empty() -> None:
    async def _mock_run(*args: object, **kwargs: object) -> object:
        async def _records() -> object:
            return
            yield  # noqa: unreachable
        return _records()

    session = AsyncMock()
    session.run = _mock_run
    result = await get_consequence_chain(session, root_event_id="event-A")
    assert result == []


# ---------------------------------------------------------------------------
# get_causes (query layer)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_causes_returns_cause_list() -> None:
    rows = [{"cause_id": "event-A"}]

    async def _mock_run(*args: object, **kwargs: object) -> object:
        async def _records() -> object:
            for r in rows:
                yield r
        return _records()

    session = AsyncMock()
    session.run = _mock_run
    result = await get_causes(session, node_id="event-B", node_type="event")
    assert result[0]["cause_id"] == "event-A"


# ---------------------------------------------------------------------------
# Event chain A→B→C integration test (mocked)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_consequence_chain_returns_b_and_c_for_root_a() -> None:
    chain = [
        {"node_id": "event-B", "depth": 1, "causation": {"cause_id": "event-A"}},
        {"node_id": "event-C", "depth": 2, "causation": {"cause_id": "event-B"}},
    ]

    async def _mock_run(*args: object, **kwargs: object) -> object:
        async def _records() -> object:
            for r in chain:
                yield r
        return _records()

    session = AsyncMock()
    session.run = _mock_run
    result = await get_consequence_chain(session, root_event_id="event-A")
    node_ids = [r["node_id"] for r in result]
    assert "event-B" in node_ids
    assert "event-C" in node_ids
    assert result[0]["depth"] < result[1]["depth"]
