"""
Layer: engines
Purpose: Pure deterministic price range for an item, from its stored value, rarity and circumstances.
Does NOT: perform I/O, query the graph, or persist any state.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from npc_engine.engines.economy.pricing_rules_loader import DEFAULT_RARITY, PricingRules


@dataclass(frozen=True)
class PriceRange:
    """What an NPC asks for an item.

    Attributes:
        opening: The first price, in whole coins.
        lowest: The best price the player can bargain for.
    """

    opening: int
    lowest: int


class PricingEngine:
    """Computes item prices using a rule set loaded from pricing_rules.yaml.

    Location, event and faction modifiers change the item's value first, so they
    move the opening and the lowest price together.
    """

    def __init__(self, rules: PricingRules) -> None:
        """Initialise with a validated pricing rule set.

        Args:
            rules: Loaded and validated PricingRules instance.
        """
        self._rules = rules

    def price_range(
        self,
        *,
        value: int | None,
        item_type: str,
        rarity: str | None,
        location_type: str = "",
        active_event_types: Sequence[str] = (),
        is_faction_member: bool = False,
    ) -> PriceRange | None:
        """Compute what an NPC asks a player for an item.

        Args:
            value: The item's stored value.
            item_type: Classification of the item (e.g. "sword", "potion").
            rarity: The item's rarity; None or an unlisted one is priced as common.
            location_type: Classification of the current location (e.g. "frontier", "market").
            active_event_types: Event types currently active at the location.
            is_faction_member: True if buyer shares a faction with the seller.

        Returns:
            The opening and lowest price, each at least 1, or None when the item has no value and is not for sale.
        """
        if value is None or value <= 0:
            return None
        local_value = value * self._modifier(item_type, location_type, active_event_types)
        if is_faction_member:
            local_value *= 1.0 - self._rules.faction_discount
        multipliers = self._rules.opening_multipliers
        opening = multipliers.get(rarity or DEFAULT_RARITY, multipliers[DEFAULT_RARITY])
        return PriceRange(
            opening=max(1, math.floor(local_value * opening)),
            lowest=max(1, math.floor(local_value * self._rules.lowest_multiplier)),
        )

    def _modifier(self, item_type: str, location_type: str, active_event_types: Sequence[str]) -> float:
        """Multiply every location and event modifier that applies to the item type."""
        location_factors = [
            mod.multiplier for mod in self._rules.location_modifiers
            if mod.location_type == location_type and mod.item_type in ("any", item_type)
        ]
        event_factors = [
            mod.multiplier for event_type in active_event_types for mod in self._rules.event_modifiers
            if mod.event_type == event_type and mod.item_type == item_type
        ]
        return math.prod(location_factors + event_factors)
