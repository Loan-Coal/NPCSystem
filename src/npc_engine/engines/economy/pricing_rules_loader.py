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
    """A price multiplier applied when item is sold at a specific location type.

    Attributes:
        location_type: The location classification this modifier applies to.
        item_type: Item classification this applies to; "any" matches all items.
        multiplier: Price multiplier (e.g. 1.5 = 50% more expensive).
    """

    location_type: str
    item_type: str
    multiplier: float


@dataclass(frozen=True)
class EventModifier:
    """A price multiplier applied when a specific event type is active at the location.

    Attributes:
        event_type: The event classification this modifier applies to.
        item_type: Item classification this applies to.
        multiplier: Price multiplier (e.g. 2.0 = double price).
    """

    event_type: str
    item_type: str
    multiplier: float


@dataclass(frozen=True)
class PricingRules:
    """Validated pricing rule set loaded from pricing_rules.yaml.

    Attributes:
        opening_multipliers: Rarity → opening price as a multiple of the item's value; always has "common".
        lowest_multiplier: Lowest price after bargaining, as a multiple of the item's value.
        location_modifiers: Ordered list of location-based price multipliers.
        event_modifiers: Ordered list of event-based price multipliers.
        faction_discount: Fractional discount (0–1) for faction members.
    """

    opening_multipliers: dict[str, float]
    lowest_multiplier: float
    location_modifiers: tuple[LocationModifier, ...]
    event_modifiers: tuple[EventModifier, ...]
    faction_discount: float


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

    for field in ("opening_multipliers", "lowest_multiplier", "faction_discount"):
        if field not in raw:
            raise ValueError(f"pricing rules missing required field: {field!r}")

    opening_multipliers = {str(rarity): float(factor) for rarity, factor in raw["opening_multipliers"].items()}
    lowest_multiplier = float(raw["lowest_multiplier"])
    if DEFAULT_RARITY not in opening_multipliers:
        raise ValueError(f"pricing rules need an opening multiplier for {DEFAULT_RARITY!r}")
    if min(opening_multipliers.values()) < lowest_multiplier:
        raise ValueError("pricing rules let an item open below its lowest price")

    location_modifiers = tuple(
        LocationModifier(
            location_type=str(entry["location_type"]),
            item_type=str(entry["item_type"]),
            multiplier=float(entry["multiplier"]),
        )
        for entry in raw.get("location_modifiers", [])
    )

    event_modifiers = tuple(
        EventModifier(
            event_type=str(entry["event_type"]),
            item_type=str(entry["item_type"]),
            multiplier=float(entry["multiplier"]),
        )
        for entry in raw.get("event_modifiers", [])
    )

    return PricingRules(
        opening_multipliers=opening_multipliers,
        lowest_multiplier=lowest_multiplier,
        location_modifiers=location_modifiers,
        event_modifiers=event_modifiers,
        faction_discount=float(raw["faction_discount"]),
    )
