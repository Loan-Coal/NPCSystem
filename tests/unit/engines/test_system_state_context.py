"""
test_system_state_context.py — Unit tests for SystemStateContext and resolve_system_state.

Does NOT: open real Neo4j sessions or call live services.
"""
from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import ValidationError

from npc_engine.api.dependencies_engines import get_pricing_engine
from npc_engine.engines.economy.pricing_engine import PricingEngine
from npc_engine.graph.economy.pricing_queries import PriceContext
from npc_engine.engines.dialogue.system_state_context import (
    MAX_ITEMS_SHOWN,
    SystemStateContext,
    resolve_system_state,
)


# ---------------------------------------------------------------------------
# SystemStateContext model tests
# ---------------------------------------------------------------------------

def test_system_state_context_defaults() -> None:
    ctx = SystemStateContext()
    assert ctx.npc_can_trade is False
    assert ctx.npc_item_count == 0
    assert ctx.player_quest_status is None


def test_system_state_context_with_items() -> None:
    ctx = SystemStateContext(npc_can_trade=True, npc_item_count=3)
    assert ctx.npc_can_trade is True
    assert ctx.npc_item_count == 3


def test_system_state_context_immutable() -> None:
    ctx = SystemStateContext(npc_can_trade=True, npc_item_count=2)
    with pytest.raises(ValidationError, match="Instance is frozen"):
        ctx.npc_can_trade = False  # type: ignore[misc]


def test_system_state_context_serializes_to_json() -> None:
    ctx = SystemStateContext(npc_can_trade=False, npc_item_count=0, player_quest_status="in_progress")
    data = ctx.model_dump()
    assert data["npc_can_trade"] is False
    assert data["player_quest_status"] == "in_progress"


# ---------------------------------------------------------------------------
# resolve_system_state integration-style unit tests (mocked graph)
# ---------------------------------------------------------------------------

def _item(item_id: str, item_type: str, *, value: int | None, rarity: str = "common") -> dict[str, Any]:
    """One row as get_items_for_character returns it."""
    return {"id": item_id, "name": f"The {item_id}", "type": item_type, "value": value, "rarity": rarity, "description": "d"}


def _make_session(items: list[Any], quest: dict[str, Any] | None) -> AsyncMock:
    """Build a mock AsyncSession where item/quest queries return the given data."""
    session = AsyncMock()
    return session


@pytest.fixture()
def pricing() -> PricingEngine:
    return get_pricing_engine()


@pytest.fixture(autouse=True)
def price_context(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    """Wartime at the market, the way the demo world starts."""
    context = PriceContext(location_tags=frozenset({"market", "city"}), world_conditions=frozenset({"war"}))
    reader = AsyncMock(return_value=context)
    monkeypatch.setattr("npc_engine.graph.economy.pricing_queries.get_price_context", reader)
    return reader


@pytest.mark.asyncio
async def test_resolve_system_state_no_items_no_quest(pricing: PricingEngine, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "npc_engine.graph.economy.item_queries.get_items_for_character",
        AsyncMock(return_value=[]),
    )
    monkeypatch.setattr(
        "npc_engine.graph.quest.quest_queries.get_active_quest_for_player",
        AsyncMock(return_value=None),
    )
    session = AsyncMock()
    result = await resolve_system_state(session=session, npc_id="npc1", player_id="player1", pricing_engine=pricing, world_id="w")
    assert result.npc_can_trade is False
    assert result.npc_item_count == 0
    assert result.player_quest_status is None


@pytest.mark.asyncio
async def test_resolve_system_state_with_items(
    pricing: PricingEngine, monkeypatch: pytest.MonkeyPatch, price_context: AsyncMock
) -> None:
    monkeypatch.setattr(
        "npc_engine.graph.economy.item_queries.get_items_for_character",
        AsyncMock(return_value=[_item("blade", "sword", value=900, rarity="rare"), _item("spice", "spice", value=120)]),
    )
    monkeypatch.setattr(
        "npc_engine.graph.quest.quest_queries.get_active_quest_for_player",
        AsyncMock(return_value=None),
    )
    session = AsyncMock()
    result = await resolve_system_state(session=session, npc_id="npc1", player_id="player1", pricing_engine=pricing, world_id="w")
    assert result.npc_can_trade is True
    assert result.npc_item_count == 2
    assert [item.model_dump() for item in result.items_for_sale] == [
        {"id": "blade", "name": "The blade", "type": "sword", "price": 1417},
        {"id": "spice", "name": "The spice", "type": "spice", "price": 202},
    ]
    price_context.assert_awaited_once_with(session, seller_id="npc1", buyer_id="player1", world_id="w")


@pytest.mark.asyncio
async def test_an_npc_with_only_worthless_items_cannot_trade(pricing: PricingEngine, monkeypatch: pytest.MonkeyPatch) -> None:
    """A quest item has value 0, and a granted reward has no value or type at all."""
    monkeypatch.setattr(
        "npc_engine.graph.economy.item_queries.get_items_for_character",
        AsyncMock(return_value=[_item("amulet", "artifact", value=0), {**_item("gift", "", value=None), "type": None}]),
    )
    state = await resolve_system_state(session=AsyncMock(), npc_id="n", player_id=None, pricing_engine=pricing, world_id="w")
    assert (state.npc_can_trade, state.npc_item_count, state.items_for_sale) == (False, 0, ())


@pytest.mark.asyncio
async def test_a_large_stock_is_shortened_and_counted_in_full(pricing: PricingEngine, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "npc_engine.graph.economy.item_queries.get_items_for_character",
        AsyncMock(return_value=[_item(f"i{n}", "map", value=1) for n in range(9)]),
    )
    state = await resolve_system_state(session=AsyncMock(), npc_id="n", player_id=None, pricing_engine=pricing, world_id="w")
    assert (len(state.items_for_sale), state.npc_item_count) == (MAX_ITEMS_SHOWN, 9)


@pytest.mark.asyncio
async def test_resolve_system_state_with_active_quest(pricing: PricingEngine, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "npc_engine.graph.economy.item_queries.get_items_for_character",
        AsyncMock(return_value=[]),
    )
    monkeypatch.setattr(
        "npc_engine.graph.quest.quest_queries.get_active_quest_for_player",
        AsyncMock(return_value={"quest_id": "q1", "status": "in_progress"}),
    )
    session = AsyncMock()
    result = await resolve_system_state(session=session, npc_id="npc1", player_id="player1", pricing_engine=pricing, world_id="w")
    assert result.player_quest_status == "in_progress"


@pytest.mark.asyncio
async def test_resolve_system_state_no_player_skips_quest(pricing: PricingEngine, monkeypatch: pytest.MonkeyPatch) -> None:
    items_mock = AsyncMock(return_value=[])
    quest_mock = AsyncMock(return_value=None)
    monkeypatch.setattr(
        "npc_engine.graph.economy.item_queries.get_items_for_character",
        items_mock,
    )
    monkeypatch.setattr(
        "npc_engine.graph.quest.quest_queries.get_active_quest_for_player",
        quest_mock,
    )
    session = AsyncMock()
    result = await resolve_system_state(session=session, npc_id="npc1", player_id=None, pricing_engine=pricing, world_id="w")
    assert result.player_quest_status is None
    quest_mock.assert_not_awaited()
