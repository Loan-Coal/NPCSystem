"""
Tests for graph.treaty_service.
"""
from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from npc_engine.graph.political.treaty_queries import get_active_treaties
from npc_engine.graph.political.treaty_service import (
    TreatyCondition,
    break_treaty,
    create_treaty,
    expire_treaty,
)


# ---------------------------------------------------------------------------
# TreatyCondition model
# ---------------------------------------------------------------------------


def test_treaty_condition_model_valid() -> None:
    cond = TreatyCondition(type="no_attack")
    assert cond.type == "no_attack"
    assert cond.target_faction_id is None


def test_treaty_condition_model_tribute() -> None:
    cond = TreatyCondition(type="tribute", amount=100, interval_ticks=10)
    assert cond.amount == 100
    assert cond.interval_ticks == 10


# ---------------------------------------------------------------------------
# create_treaty
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_treaty_returns_uuid_string() -> None:
    session = AsyncMock()
    treaty_id = await create_treaty(
        session,
        parties=["faction-a", "faction-b"],
        terms_narrative="Peace treaty",
        terms_conditions=[],
        signed_at_tick=5,
    )
    assert isinstance(treaty_id, str)
    assert len(treaty_id) > 0


@pytest.mark.asyncio
async def test_create_treaty_calls_run_for_node_and_each_party() -> None:
    session = AsyncMock()
    await create_treaty(
        session,
        parties=["faction-a", "faction-b"],
        terms_narrative="Alliance",
        terms_conditions=[TreatyCondition(type="no_attack")],
        signed_at_tick=10,
    )
    # 1 call for the Treaty node + 2 calls for BOUND_BY edges
    assert session.run.call_count == 3


@pytest.mark.asyncio
async def test_create_treaty_serializes_conditions_as_json() -> None:
    session = AsyncMock()
    conditions = [TreatyCondition(type="tribute", amount=50, interval_ticks=5)]
    await create_treaty(
        session,
        parties=["faction-a", "faction-b"],
        terms_narrative="Tribute pact",
        terms_conditions=conditions,
        signed_at_tick=1,
    )
    first_call_kwargs = session.run.call_args_list[0][1]
    parsed = json.loads(first_call_kwargs["terms_conditions"])
    assert parsed[0]["type"] == "tribute"
    assert parsed[0]["amount"] == 50


@pytest.mark.asyncio
async def test_create_treaty_passes_optional_fields() -> None:
    session = AsyncMock()
    await create_treaty(
        session,
        parties=["faction-a", "faction-b"],
        terms_narrative="Expiring pact",
        terms_conditions=[],
        signed_at_tick=1,
        expires_at_tick=100,
        binding_event_id="evt-7",
    )
    first_call_kwargs = session.run.call_args_list[0][1]
    assert first_call_kwargs["expires_at_tick"] == 100
    assert first_call_kwargs["binding_event_id"] == "evt-7"


# ---------------------------------------------------------------------------
# get_active_treaties (query layer)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_active_treaties_returns_list() -> None:
    rows = [{"id": "t-1", "status": "active"}]

    async def _mock_run(*args: object, **kwargs: object) -> object:
        async def _records() -> object:
            for r in rows:
                yield r
        return _records()

    session = MagicMock()
    session.run = _mock_run
    result = await get_active_treaties(session, faction_id="faction-a")
    assert result[0]["id"] == "t-1"


# ---------------------------------------------------------------------------
# expire_treaty
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_expire_treaty_sets_status_expired() -> None:
    session = AsyncMock()
    await expire_treaty(session, "treaty-1", 99)
    session.run.assert_called_once()
    _, kwargs = session.run.call_args
    assert kwargs["treaty_id"] == "treaty-1"
    assert kwargs["status"] == "expired"


# ---------------------------------------------------------------------------
# break_treaty
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_break_treaty_sets_status_broken() -> None:
    session = AsyncMock()
    await break_treaty(session, treaty_id="treaty-1", breaking_faction_id="faction-a", tick=50)
    session.run.assert_called_once()
    _, kwargs = session.run.call_args
    assert kwargs["treaty_id"] == "treaty-1"
    assert kwargs["status"] == "broken"


