"""
Layer: engines
Purpose: Pure deterministic price range for an item, from its stored value, rarity and circumstances.
Does NOT: perform I/O, query the graph, or persist any state.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from npc_engine.engines.economy.pricing_rules_loader import DEFAULT_RARITY, PricingRules
from npc_engine.graph.economy.pricing_queries import PriceContext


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

    Location, world and faction modifiers change the item's value first, so they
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
        context: PriceContext,
    ) -> PriceRange | None:
        """Compute what an NPC asks a player for an item.

        Args:
            value: The item's stored value.
            item_type: Classification of the item (e.g. "sword", "potion").
            rarity: The item's rarity; None or an unlisted one is priced as common.
            context: Where the seller is, the state of the world, and whether the two share a faction.

        Returns:
            The opening and lowest price, each at least 1, or None when the item has no value and is not for sale.
        """
        if value is None or value <= 0:
            return None
        local_value = value * self._modifier(item_type, context)
        if context.shares_faction:
            local_value *= 1.0 - self._rules.faction_discount
        multipliers = self._rules.opening_multipliers
        opening = multipliers.get(rarity or DEFAULT_RARITY, multipliers[DEFAULT_RARITY])
        return PriceRange(
            opening=max(1, math.floor(local_value * opening)),
            lowest=max(1, math.floor(local_value * self._rules.lowest_multiplier)),
        )

    def purchase_range(
        self, *, value: int | None, item_type: str, context: PriceContext, balance: int
    ) -> PriceRange | None:
        """Compute what an NPC offers a player for an item (DEC-403).

        Args:
            value: The item's stored value.
            item_type: Classification of the item.
            context: Location and world modifiers apply; the faction discount does not.
            balance: The NPC's coins; neither price exceeds it.

        Returns:
            ``opening`` is the first offer and ``lowest`` holds the highest offer the bargain reaches
            (the field keeps its name so PriceRange stays one type); None when the NPC will not buy.
        """
        if value is None or value <= 0 or balance <= 0:
            return None
        local_value = value * self._modifier(item_type, context)
        highest = min(balance, math.floor(local_value * self._rules.buying_highest_multiplier))
        if highest < 1:
            return None
        opening = min(highest, max(1, math.floor(local_value * self._rules.buying_opening_multiplier)))
        return PriceRange(opening=opening, lowest=highest)

    def _modifier(self, item_type: str, context: PriceContext) -> float:
        """Multiply every location and world modifier that applies to the item type."""
        location_factors = [
            mod.multiplier for mod in self._rules.location_modifiers
            if mod.location_tag in context.location_tags and mod.item_type in ("any", item_type)
        ]
        condition_factors = [
            mod.multiplier for mod in self._rules.condition_modifiers
            if mod.condition in context.world_conditions and mod.item_type == item_type
        ]
        return math.prod(location_factors + condition_factors)
