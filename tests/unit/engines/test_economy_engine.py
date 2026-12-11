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
        buying_opening_multiplier=0.5,
        buying_highest_multiplier=0.9,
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


# ---------------------------------------------------------------------------
# What an NPC pays when the player sells (DEC-403): opens at 0.5 x value, goes up to 0.9 x value
# ---------------------------------------------------------------------------

_RICH = 10_000


def _shipped() -> PricingEngine:
    return PricingEngine(load_pricing_rules(_RULES_PATH))


@pytest.mark.parametrize("shares_faction", [False, True])
def test_an_item_of_value_120_is_bought_from_60_up_to_108_and_the_faction_discount_does_not_apply(
    shares_faction: bool,
) -> None:
    offer = _shipped().purchase_range(
        value=120, item_type="spice", context=PriceContext(shares_faction=shares_faction), balance=_RICH
    )
    assert offer == PriceRange(opening=60, lowest=108)


def test_the_shipped_rules_carry_both_buying_numbers() -> None:
    rules = load_pricing_rules(_RULES_PATH)
    assert (rules.buying_opening_multiplier, rules.buying_highest_multiplier) == (0.5, 0.9)


def test_the_buying_price_does_not_depend_on_rarity() -> None:
    """purchase_range takes no rarity: a legendary item is bought like a common one."""
    engine = _shipped()
    assert engine.purchase_range(value=120, item_type="relic", context=_NOWHERE, balance=_RICH) == PriceRange(60, 108)


def test_location_and_world_modifiers_change_the_value_before_buying() -> None:
    """Market 0.9 x war on weapons 2.0 = 1.8: 100 x 1.8 = 180 -> 90 to 162, rounded down."""
    engine = _shipped()
    context = PriceContext(location_tags=frozenset({"market"}), world_conditions=frozenset({"war"}))
    assert engine.purchase_range(value=100, item_type="weapon", context=context, balance=_RICH) == PriceRange(90, 162)
    assert engine.purchase_range(value=101, item_type="spice", context=context, balance=_RICH) == PriceRange(56, 102)


@pytest.mark.parametrize(("balance", "expected"), [
    (50, PriceRange(opening=50, lowest=50)),
    (60, PriceRange(opening=60, lowest=60)),
    (100, PriceRange(opening=60, lowest=100)),
    (108, PriceRange(opening=60, lowest=108)),
    (30, PriceRange(opening=30, lowest=30)),
])
def test_the_npc_never_offers_more_than_it_has(balance: int, expected: PriceRange) -> None:
    assert _shipped().purchase_range(value=120, item_type="spice", context=_NOWHERE, balance=balance) == expected


def test_an_npc_with_no_coins_buys_nothing() -> None:
    assert _shipped().purchase_range(value=120, item_type="spice", context=_NOWHERE, balance=0) is None


@pytest.mark.parametrize("value", [0, None, -5])
def test_an_item_without_value_is_not_bought(value: int | None) -> None:
    """The quest amulet has value 0: the NPC will not pay for it."""
    assert _shipped().purchase_range(value=value, item_type="artifact", context=_NOWHERE, balance=_RICH) is None


def test_an_item_whose_highest_price_is_below_one_coin_is_not_bought() -> None:
    engine = _shipped()
    assert engine.purchase_range(value=1, item_type="pin", context=_NOWHERE, balance=_RICH) is None
    assert engine.purchase_range(value=2, item_type="pin", context=_NOWHERE, balance=_RICH) == PriceRange(1, 1)


@pytest.mark.parametrize("shares_faction", [False, True])
def test_buying_an_item_and_selling_it_back_to_the_same_npc_never_makes_a_profit(shares_faction: bool) -> None:
    """The best the player can pay to buy is never below the most the NPC pays to buy it back (a cheap item may break even)."""
    engine = _shipped()
    context = PriceContext(
        location_tags=frozenset({"market"}), world_conditions=frozenset({"war"}), shares_faction=shares_faction
    )
    for item_type in ("spice", "weapon", "potion"):
        for value in range(1, 201):
            sale = engine.price_range(value=value, item_type=item_type, rarity="common", context=context)
            offer = engine.purchase_range(value=value, item_type=item_type, context=context, balance=_RICH)
            if sale is None or offer is None:
                continue
            assert offer.lowest <= sale.lowest, (item_type, value, shares_faction)


@pytest.mark.parametrize("shares_faction", [False, True])
def test_the_same_holds_with_no_modifier_for_every_value_from_1_to_200(shares_faction: bool) -> None:
    engine = _shipped()
    context = PriceContext(shares_faction=shares_faction)
    bought = 0
    for value in range(1, 201):
        sale = engine.price_range(value=value, item_type="spice", rarity="common", context=context)
        offer = engine.purchase_range(value=value, item_type="spice", context=context, balance=_RICH)
        if offer is not None:
            bought += 1
            assert offer.lowest <= sale.lowest, (value, shares_faction)
    assert bought == 199


def _rules_file(tmp_path: Path, **changes: float) -> Path:
    text = _RULES_PATH.read_text(encoding="utf-8")
    for key, value in changes.items():
        lines = [f"{key}: {value}" if line.startswith(f"{key}:") else line for line in text.splitlines()]
        text = chr(10).join(lines)
    path = tmp_path / "rules.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_the_loader_reads_the_buying_numbers(tmp_path: Path) -> None:
    rules = load_pricing_rules(_rules_file(tmp_path, buying_opening_multiplier=0.4, buying_highest_multiplier=0.8))
    assert (rules.buying_opening_multiplier, rules.buying_highest_multiplier) == (0.4, 0.8)


@pytest.mark.parametrize("highest", [0.995, 1.0, 1.2])
def test_the_loader_refuses_a_highest_buying_price_that_allows_a_profit(tmp_path: Path, highest: float) -> None:
    """1.1 x (1 - 0.1) = 0.99: a highest buying price at or above it lets a player buy and resell at a profit."""
    with pytest.raises(ValueError):
        load_pricing_rules(_rules_file(tmp_path, buying_highest_multiplier=highest))


def test_the_loader_accepts_a_highest_buying_price_just_below_the_limit(tmp_path: Path) -> None:
    rules = load_pricing_rules(_rules_file(tmp_path, buying_highest_multiplier=0.98))
    assert rules.buying_highest_multiplier == 0.98


def test_the_loader_limit_follows_the_faction_discount(tmp_path: Path) -> None:
    """With a 50% faction discount the limit is 0.55: 0.6 is refused."""
    with pytest.raises(ValueError):
        load_pricing_rules(_rules_file(tmp_path, faction_discount=0.5, buying_highest_multiplier=0.6))
