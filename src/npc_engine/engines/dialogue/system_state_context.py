"""
Layer: engines
Purpose: Engine-resolved live facts bag injected as Tier-0 dialogue context (ISSUE-071).
Does NOT: call graph or LLM services; holds no session.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ConfigDict, Field

from npc_engine.engines.dialogue.bargaining import SaleTerms

if TYPE_CHECKING:
    from npc_engine.engines.economy.pricing_engine import PriceRange
    from neo4j import AsyncSession
    from npc_engine.engines.economy.pricing_engine import PricingEngine

# This block is pinned into every prompt, so a large stock is shortened; the query returns the most valuable first.
MAX_ITEMS_SHOWN: int = 5


class SaleItem(BaseModel):
    """One item the NPC can sell, at the price a trade for it opens at."""

    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    type: str
    price: int


class SystemStateContext(BaseModel):
    """Engine-resolved live facts injected into dialogue context as Tier-0.

    Populated by the dialogue route before calling the handler so the NPC's
    generated response is grounded in live engine state rather than graph
    inferences that may be stale. Immutable: populated once per request.

    Attributes:
        npc_can_trade: True when the NPC has at least one tradeable item.
        npc_item_count: Count of NPC-owned tradeable items (0 when cannot trade).
        items_for_sale: The NPC's most valuable items, at most MAX_ITEMS_SHOWN.
        items_npc_would_buy: The player's items the NPC would buy, at its opening offer, at most MAX_ITEMS_SHOWN.
        player_quest_status: Player's active quest status or None if no active quest.
    """

    model_config = ConfigDict(frozen=True)

    npc_can_trade: bool = False
    npc_item_count: int = Field(default=0, ge=0)
    items_for_sale: tuple[SaleItem, ...] = ()
    items_npc_would_buy: tuple[SaleItem, ...] = ()
    player_quest_status: str | None = None
    sale_terms: Mapping[str, SaleTerms] = Field(default_factory=dict, exclude=True)


async def resolve_system_state(
    session: AsyncSession,
    npc_id: str,
    player_id: str | None,
    pricing_engine: PricingEngine,
    world_id: str,
) -> SystemStateContext:
    """Resolve live system state for one NPC+player pair using graph readers.

    Args:
        session: Active Neo4j async session (caller-managed).
        npc_id: NPC character node ID.
        player_id: Player character node ID; when None, quest state is skipped.
        pricing_engine: Turns an item's stored value into the price the NPC quotes.
        world_id: ID of the WorldState node.

    Returns:
        SystemStateContext populated with live engine facts.
    """
    from npc_engine.graph.economy.currency_writer import get_character_balance
    from npc_engine.graph.economy.item_queries import get_items_for_character
    from npc_engine.graph.economy.pricing_queries import get_price_context
    from npc_engine.graph.quest.quest_queries import get_active_quest_for_player

    items = await get_items_for_character(session=session, character_id=npc_id)
    context = await get_price_context(session, seller_id=npc_id, buyer_id=player_id, world_id=world_id)
    priced = [
        (item, prices)
        for item in items
        if (prices := pricing_engine.price_range(
            value=item["value"], item_type=item["type"], rarity=item["rarity"], context=context,
        ))
    ]
    for_sale = tuple(
        SaleItem(id=item["id"], name=item["name"], type=item["type"], price=prices.opening) for item, prices in priced
    )

    offers: list[tuple[dict[str, Any], PriceRange]] = []
    if player_id:
        balance = await get_character_balance(session, character_id=npc_id) or 0
        offers = [
            (item, offer)
            for item in await get_items_for_character(session=session, character_id=player_id)
            if (offer := pricing_engine.purchase_range(
                value=item["value"], item_type=item["type"], context=context, balance=balance,
            ))
        ]

    quest_status: str | None = None
    if player_id:
        active_quest = await get_active_quest_for_player(session=session, player_id=player_id)
        if active_quest:
            quest_status = str(active_quest.get("status", ""))

    return SystemStateContext(
        npc_can_trade=bool(for_sale),
        npc_item_count=len(for_sale),
        items_for_sale=for_sale[:MAX_ITEMS_SHOWN],
        items_npc_would_buy=tuple(
            SaleItem(id=item["id"], name=item["name"], type=item["type"], price=offer.opening)
            for item, offer in offers[:MAX_ITEMS_SHOWN]
        ),
        player_quest_status=quest_status or None,
        sale_terms={
            **{item["id"]: SaleTerms(item_type=item["type"], prices=prices) for item, prices in priced},
            **{
                item["id"]: SaleTerms(item_type=item["type"], prices=offer, direction="sell")
                for item, offer in offers
            },
        },
    )
