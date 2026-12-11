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
from npc_engine.engines.dialogue.bargaining import SaleTerms
from npc_engine.engines.economy.pricing_engine import PriceRange, PricingEngine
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


@pytest.fixture(autouse=True)
def npc_balance(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    """The NPC has coins to spare unless a test says otherwise."""
    reader = AsyncMock(return_value=10_000)
    monkeypatch.setattr("npc_engine.graph.economy.currency_writer.get_character_balance", reader)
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


# ---------------------------------------------------------------------------
# items_npc_would_buy: what the NPC offers for the player's items (DEC-403)
# ---------------------------------------------------------------------------


def _owners(monkeypatch: pytest.MonkeyPatch, npc_items: list[dict[str, Any]], player_items: list[dict[str, Any]]) -> AsyncMock:
    """get_items_for_character answers per character: the NPC's stock and the player's pack."""

    async def reader(*, session: Any, character_id: str) -> list[dict[str, Any]]:
        return player_items if character_id == "player1" else npc_items

    mock = AsyncMock(side_effect=reader)
    monkeypatch.setattr("npc_engine.graph.economy.item_queries.get_items_for_character", mock)
    monkeypatch.setattr("npc_engine.graph.quest.quest_queries.get_active_quest_for_player", AsyncMock(return_value=None))
    return mock


async def _resolve(pricing: PricingEngine, player_id: str | None = "player1") -> SystemStateContext:
    return await resolve_system_state(
        session=AsyncMock(), npc_id="npc1", player_id=player_id, pricing_engine=pricing, world_id="w"
    )


def test_system_state_context_defaults_to_buying_nothing() -> None:
    assert SystemStateContext().items_npc_would_buy == ()


@pytest.mark.asyncio
async def test_the_players_items_are_listed_at_the_opening_offer(pricing: PricingEngine, monkeypatch: pytest.MonkeyPatch) -> None:
    """Spice at the market in wartime: 120 x 1.125 = 135 -> the NPC opens at 67; the faction discount plays no part."""
    _owners(monkeypatch, [_item("blade", "sword", value=900)], [_item("spice", "spice", value=120)])
    state = await _resolve(pricing)

    assert [item.model_dump() for item in state.items_npc_would_buy] == [
        {"id": "spice", "name": "The spice", "type": "spice", "price": 67},
    ]
    assert [item.id for item in state.items_for_sale] == ["blade"]


@pytest.mark.asyncio
async def test_the_highest_price_never_enters_the_prompt(pricing: PricingEngine, monkeypatch: pytest.MonkeyPatch) -> None:
    """The model sees 67 and never the 121 the NPC would go up to."""
    _owners(monkeypatch, [], [_item("spice", "spice", value=120)])
    dumped = (await _resolve(pricing)).model_dump_json()

    assert "67" in dumped
    assert "121" not in dumped
    assert "sale_terms" not in dumped


@pytest.mark.asyncio
async def test_the_players_items_are_bargainable_as_a_sale(pricing: PricingEngine, monkeypatch: pytest.MonkeyPatch) -> None:
    """propose_trade for the player's item opens a selling bargain from these terms, up to 121."""
    _owners(monkeypatch, [_item("blade", "sword", value=900)], [_item("spice", "spice", value=120)])
    state = await _resolve(pricing)

    assert state.sale_terms["spice"] == SaleTerms(
        item_type="spice", prices=PriceRange(opening=67, lowest=121), direction="sell"
    )
    assert state.sale_terms["blade"].direction == "buy"


@pytest.mark.asyncio
async def test_the_offer_is_capped_by_the_npcs_coins(
    pricing: PricingEngine, monkeypatch: pytest.MonkeyPatch, npc_balance: AsyncMock
) -> None:
    npc_balance.return_value = 50
    _owners(monkeypatch, [], [_item("ring", "ring", value=120)])
    state = await _resolve(pricing)

    assert [item.price for item in state.items_npc_would_buy] == [50]
    assert state.sale_terms["ring"].prices == PriceRange(opening=50, lowest=50)


@pytest.mark.asyncio
async def test_an_npc_with_no_coins_buys_nothing(
    pricing: PricingEngine, monkeypatch: pytest.MonkeyPatch, npc_balance: AsyncMock
) -> None:
    npc_balance.return_value = 0
    _owners(monkeypatch, [], [_item("ring", "ring", value=120)])
    state = await _resolve(pricing)

    assert state.items_npc_would_buy == ()
    assert "ring" not in state.sale_terms


@pytest.mark.asyncio
async def test_worthless_items_such_as_the_amulet_are_not_bought(pricing: PricingEngine, monkeypatch: pytest.MonkeyPatch) -> None:
    _owners(monkeypatch, [], [_item("amulet", "artifact", value=0), _item("gift", "x", value=None)])
    state = await _resolve(pricing)

    assert state.items_npc_would_buy == ()
    assert not {"amulet", "gift"} & set(state.sale_terms)


@pytest.mark.asyncio
async def test_at_most_five_of_the_players_items_are_listed(pricing: PricingEngine, monkeypatch: pytest.MonkeyPatch) -> None:
    _owners(monkeypatch, [], [_item(f"i{n}", "map", value=100 + n) for n in range(9)])
    state = await _resolve(pricing)

    assert len(state.items_npc_would_buy) == MAX_ITEMS_SHOWN == 5


@pytest.mark.asyncio
async def test_without_a_player_nothing_is_bought_and_the_pack_is_not_read(
    pricing: PricingEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    reader = _owners(monkeypatch, [_item("blade", "sword", value=900)], [_item("ring", "ring", value=120)])
    state = await _resolve(pricing, player_id=None)

    assert state.items_npc_would_buy == ()
    assert [call.kwargs["character_id"] for call in reader.await_args_list] == ["npc1"]
