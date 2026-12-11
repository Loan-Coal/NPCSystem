"""
Layer: engines
Purpose: Loads and validates economy pricing rules from a YAML file at startup.
Does NOT: execute graph queries or compute prices.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from npc_engine.common.yaml_utils import load_yaml_mapping

DEFAULT_RARITY = "common"


@dataclass(frozen=True)
class LocationModifier:
    """A price multiplier applied when the seller is at, or inside, a location with a tag.

    Attributes:
        location_tag: The location tag this modifier applies to.
        item_type: Item classification this applies to; "any" matches all items.
        multiplier: Price multiplier (e.g. 1.5 = 50% more expensive).
    """

    location_tag: str
    item_type: str
    multiplier: float


@dataclass(frozen=True)
class ConditionModifier:
    """A price multiplier applied while the world is in a condition.

    Attributes:
        condition: World epoch or active condition, e.g. "war".
        item_type: Item classification this applies to.
        multiplier: Price multiplier (e.g. 2.0 = double price).
    """

    condition: str
    item_type: str
    multiplier: float


@dataclass(frozen=True)
class PricingRules:
    """Validated pricing rule set loaded from pricing_rules.yaml.

    Attributes:
        opening_multipliers: Rarity → opening price as a multiple of the item's value; always has "common".
        lowest_multiplier: Lowest price after bargaining, as a multiple of the item's value.
        location_modifiers: Ordered list of location-based price multipliers.
        condition_modifiers: Price multipliers for world conditions.
        faction_discount: Fractional discount (0–1) for faction members.
        buying_opening_multiplier: What an NPC first offers for a player's item, as a multiple of its value.
        buying_highest_multiplier: The most an NPC offers after bargaining; below what the player could buy it back for.
    """

    opening_multipliers: dict[str, float]
    lowest_multiplier: float
    location_modifiers: tuple[LocationModifier, ...]
    condition_modifiers: tuple[ConditionModifier, ...]
    faction_discount: float
    buying_opening_multiplier: float = 0.0
    buying_highest_multiplier: float = 0.0


def load_pricing_rules(path: Path) -> PricingRules:
    """Load and validate pricing rules from a YAML file.

    Args:
        path: Path to the pricing_rules.yaml file.

    Returns:
        Validated PricingRules instance.

    Raises:
        ValueError: If the YAML is malformed, a required field is missing, or an item could open below its lowest price.
        FileNotFoundError: If the file does not exist at path.
    """
    raw: dict[str, Any] = load_yaml_mapping(path, "pricing rules must have a mapping root")

    for field in (
        "opening_multipliers", "lowest_multiplier", "faction_discount",
        "buying_opening_multiplier", "buying_highest_multiplier",
    ):
        if field not in raw:
            raise ValueError(f"pricing rules missing required field: {field!r}")

    opening_multipliers = {str(rarity): float(factor) for rarity, factor in raw["opening_multipliers"].items()}
    lowest_multiplier = float(raw["lowest_multiplier"])
    if DEFAULT_RARITY not in opening_multipliers:
        raise ValueError(f"pricing rules need an opening multiplier for {DEFAULT_RARITY!r}")
    if min(opening_multipliers.values()) < lowest_multiplier:
        raise ValueError("pricing rules let an item open below its lowest price")

    faction_discount = float(raw["faction_discount"])
    buying_highest = float(raw["buying_highest_multiplier"])
    if buying_highest >= lowest_multiplier * (1.0 - faction_discount):
        raise ValueError("pricing rules let a player buy an item and resell it to the same NPC at a profit")

    location_modifiers = tuple(
        LocationModifier(
            location_tag=str(entry["location_tag"]),
            item_type=str(entry["item_type"]),
            multiplier=float(entry["multiplier"]),
        )
        for entry in raw.get("location_modifiers", [])
    )

    condition_modifiers = tuple(
        ConditionModifier(
            condition=str(entry["condition"]),
            item_type=str(entry["item_type"]),
            multiplier=float(entry["multiplier"]),
        )
        for entry in raw.get("condition_modifiers", [])
    )

    return PricingRules(
        opening_multipliers=opening_multipliers,
        lowest_multiplier=lowest_multiplier,
        location_modifiers=location_modifiers,
        condition_modifiers=condition_modifiers,
        faction_discount=faction_discount,
        buying_opening_multiplier=float(raw["buying_opening_multiplier"]),
        buying_highest_multiplier=buying_highest,
    )
