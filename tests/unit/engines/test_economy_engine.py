"""
Unit tests for the economy engine: what an item costs, and whether an offer is enough.

Tests use fake repository doubles; no live DB required.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from npc_engine.engines.economy.pricing_engine import PriceRange, PricingEngine
from npc_engine.engines.economy.pricing_rules_loader import (
    EventModifier,
    LocationModifier,
    PricingRules,
    load_pricing_rules,
)
from npc_engine.engines.economy.trade_engine import TradeEngine

_RULES_PATH = (
    Path(__file__).resolve().parent.parent.parent.parent
    / "src" / "npc_engine" / "engines" / "economy" / "pricing_rules.yaml"
)


def _engine(
    location_modifiers: tuple[LocationModifier, ...] = (), event_modifiers: tuple[EventModifier, ...] = ()
) -> PricingEngine:
    return PricingEngine(PricingRules(
        opening_multipliers={"common": 1.5, "rare": 1.75, "unique": 2.0},
        lowest_multiplier=1.1,
        location_modifiers=location_modifiers,
        event_modifiers=event_modifiers,
        faction_discount=0.1,
    ))


@pytest.mark.parametrize(("rarity", "opening"), [
    ("common", 180), ("uncommon", 180), ("rare", 210), ("epic", 210), ("legendary", 240), ("unique", 240),
])
def test_shipped_rules_raise_only_the_opening_price_with_rarity(rarity: str, opening: int) -> None:
    """A rare item's value is already high, so its lowest price does not count rarity again."""
    prices = PricingEngine(load_pricing_rules(_RULES_PATH)).price_range(value=120, item_type="spice", rarity=rarity)
    assert prices == PriceRange(opening=opening, lowest=132)


@pytest.mark.parametrize("rarity", [None, "shiny"])
def test_an_unknown_rarity_is_priced_as_common(rarity: str | None) -> None:
    assert _engine().price_range(value=120, item_type="spice", rarity=rarity) == PriceRange(opening=180, lowest=132)


@pytest.mark.parametrize("value", [0, None, -5])
def test_an_item_without_value_is_not_for_sale(value: int | None) -> None:
    """The quest amulet has value 0; it must not be free."""
    assert _engine().price_range(value=value, item_type="artifact", rarity="unique") is None


def test_a_cheap_item_never_costs_nothing() -> None:
    prices = _engine().price_range(value=1, item_type="pin", rarity="common", is_faction_member=True)
    assert prices == PriceRange(opening=1, lowest=1)


def test_location_event_and_faction_move_both_prices() -> None:
    """They change the value first: 100 x 1.5 x 2 x 0.9 = 270."""
    engine = _engine((LocationModifier("frontier", "sword", 1.5),), (EventModifier("war", "sword", 2.0),))
    prices = engine.price_range(
        value=100, item_type="sword", rarity="common",
        location_type="frontier", active_event_types=["war"], is_faction_member=True,
    )
    assert prices == PriceRange(opening=405, lowest=297)


def test_modifiers_for_other_items_do_not_apply() -> None:
    engine = _engine((LocationModifier("frontier", "sword", 1.5),), (EventModifier("war", "sword", 2.0),))
    prices = engine.price_range(
        value=100, item_type="map", rarity="common", location_type="frontier", active_event_types=["war"]
    )
    assert prices == PriceRange(opening=150, lowest=110)


@pytest.mark.parametrize("text", [
    "faction_discount: 0.1",
    "{opening_multipliers: {rare: 2}, lowest_multiplier: 1.1, faction_discount: 0.1}",
    "{opening_multipliers: {common: 1.0}, lowest_multiplier: 1.1, faction_discount: 0.1}",
])
def test_rules_that_cannot_price_an_item_are_refused(text: str, tmp_path: Path) -> None:
    """Missing multipliers, no common fallback, and an opening price below the lowest."""
    path = tmp_path / "rules.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="pricing rules"):
        load_pricing_rules(path)


def _repo(item: dict[str, object] | None) -> AsyncMock:
    repo = AsyncMock()
    repo.get_item.return_value = item
    repo.get_character_location_type.return_value = None
    repo.get_character_location_id.return_value = None
    repo.check_faction_membership.return_value = False
    return repo


_SPICE: dict[str, object] = {"id": "spice", "type": "spice", "value": 120, "rarity": "common"}


@pytest.mark.parametrize(("item", "offer", "accepted", "fair_price"), [
    (_SPICE, 180, True, 180),
    (_SPICE, 179, False, 180),
    ({**_SPICE, "value": 0}, 1000, False, None),
    (None, 1000, False, None),
])
async def test_an_offer_is_judged_by_the_stored_item(
    item: dict[str, object] | None, offer: int, accepted: bool, fair_price: int | None
) -> None:
    repo = _repo(item)
    result = await TradeEngine(_engine(), repo).evaluate_offer(
        buyer_id="b", seller_id="s", item_id="spice", offered_price=offer, current_tick=1
    )
    repo.get_item.assert_awaited_once_with(item_id="spice")
    assert (result.accepted, result.fair_price) == (accepted, fair_price)
    assert result.final_price == (offer if accepted else None)
    assert (result.rejection_reason is None) == accepted
    assert repo.transfer_item_atomic.await_count == repo.transfer_currency_atomic.await_count == int(accepted)
