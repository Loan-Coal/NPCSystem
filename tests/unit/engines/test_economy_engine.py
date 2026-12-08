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
    ConditionModifier,
    LocationModifier,
    PricingRules,
    load_pricing_rules,
)
from npc_engine.engines.economy.trade_engine import TradeEngine
from npc_engine.graph.economy.pricing_queries import PriceContext

_RULES_PATH = (
    Path(__file__).resolve().parent.parent.parent.parent
    / "src" / "npc_engine" / "engines" / "economy" / "pricing_rules.yaml"
)

_NOWHERE = PriceContext()


def _engine(
    location_modifiers: tuple[LocationModifier, ...] = (), condition_modifiers: tuple[ConditionModifier, ...] = ()
) -> PricingEngine:
    return PricingEngine(PricingRules(
        opening_multipliers={"common": 1.5, "rare": 1.75, "unique": 2.0},
        lowest_multiplier=1.1,
        location_modifiers=location_modifiers,
        condition_modifiers=condition_modifiers,
        faction_discount=0.1,
    ))


@pytest.mark.parametrize(("rarity", "opening"), [
    ("common", 180), ("uncommon", 180), ("rare", 210), ("epic", 210), ("legendary", 240), ("unique", 240),
])
def test_shipped_rules_raise_only_the_opening_price_with_rarity(rarity: str, opening: int) -> None:
    """A rare item's value is already high, so its lowest price does not count rarity again."""
    engine = PricingEngine(load_pricing_rules(_RULES_PATH))
    prices = engine.price_range(value=120, item_type="spice", rarity=rarity, context=_NOWHERE)
    assert prices == PriceRange(opening=opening, lowest=132)


@pytest.mark.parametrize("rarity", [None, "shiny"])
def test_an_unknown_rarity_is_priced_as_common(rarity: str | None) -> None:
    prices = _engine().price_range(value=120, item_type="spice", rarity=rarity, context=_NOWHERE)
    assert prices == PriceRange(opening=180, lowest=132)


@pytest.mark.parametrize("value", [0, None, -5])
def test_an_item_without_value_is_not_for_sale(value: int | None) -> None:
    """The quest amulet has value 0; it must not be free."""
    assert _engine().price_range(value=value, item_type="artifact", rarity="unique", context=_NOWHERE) is None


def test_a_cheap_item_never_costs_nothing() -> None:
    prices = _engine().price_range(
        value=1, item_type="pin", rarity="common", context=PriceContext(shares_faction=True)
    )
    assert prices == PriceRange(opening=1, lowest=1)


_WAR_AT_THE_FRONTIER = PriceContext(
    location_tags=frozenset({"gate", "frontier"}), world_conditions=frozenset({"war"}), shares_faction=True
)


def test_location_war_and_faction_move_both_prices() -> None:
    """They change the value first: 100 x 1.5 x 2 x 0.9 = 270."""
    engine = _engine((LocationModifier("frontier", "sword", 1.5),), (ConditionModifier("war", "sword", 2.0),))
    prices = engine.price_range(value=100, item_type="sword", rarity="common", context=_WAR_AT_THE_FRONTIER)
    assert prices == PriceRange(opening=405, lowest=297)


def test_modifiers_for_other_items_do_not_apply() -> None:
    engine = _engine((LocationModifier("frontier", "sword", 1.5),), (ConditionModifier("war", "sword", 2.0),))
    context = _WAR_AT_THE_FRONTIER.model_copy(update={"shares_faction": False})
    prices = engine.price_range(value=100, item_type="map", rarity="common", context=context)
    assert prices == PriceRange(opening=150, lowest=110)


@pytest.mark.parametrize(("item_type", "tags", "conditions", "expected"), [
    ("spice", {"market", "city"}, {"age_of_peace"}, PriceRange(162, 118)),
    ("spice", {"market", "city"}, {"war", "northern_war"}, PriceRange(202, 148)),
    ("weapon", {"forge", "city"}, {"war"}, PriceRange(360, 264)),
    ("potion", {"temple", "city"}, {"plague"}, PriceRange(540, 396)),
    ("map", {"tavern", "city"}, {"war", "plague"}, PriceRange(180, 132)),
])
def test_shipped_rules_for_war_plague_and_market(
    item_type: str, tags: set[str], conditions: set[str], expected: PriceRange
) -> None:
    context = PriceContext(location_tags=frozenset(tags), world_conditions=frozenset(conditions))
    engine = PricingEngine(load_pricing_rules(_RULES_PATH))
    assert engine.price_range(value=120, item_type=item_type, rarity="common", context=context) == expected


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
    repo.get_price_context.return_value = PriceContext(shares_faction=True)
    return repo


_SPICE: dict[str, object] = {"id": "spice", "type": "spice", "value": 120, "rarity": "common"}


@pytest.mark.parametrize(("item", "offer", "accepted", "fair_price"), [
    (_SPICE, 162, True, 162),
    (_SPICE, 161, False, 162),
    ({**_SPICE, "value": 0}, 1000, False, None),
    (None, 1000, False, None),
])
async def test_an_offer_is_judged_by_the_stored_item(
    item: dict[str, object] | None, offer: int, accepted: bool, fair_price: int | None
) -> None:
    repo = _repo(item)
    result = await TradeEngine(_engine(), repo, "w").evaluate_offer(
        buyer_id="b", seller_id="s", item_id="spice", offered_price=offer
    )
    repo.get_item.assert_awaited_once_with(item_id="spice")
    if item is not None:
        repo.get_price_context.assert_awaited_once_with(seller_id="s", buyer_id="b", world_id="w")
    assert (result.accepted, result.fair_price) == (accepted, fair_price)
    assert result.final_price == (offer if accepted else None)
    assert (result.rejection_reason is None) == accepted
    assert repo.transfer_item_atomic.await_count == repo.transfer_currency_atomic.await_count == int(accepted)
