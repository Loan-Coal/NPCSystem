"""
Layer: engines
Purpose: Engine-resolved live facts bag injected as Tier-0 dialogue context (ISSUE-071).
Does NOT: call graph or LLM services; holds no session.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field

from npc_engine.engines.interaction.trade_handler_sync import opening_price

if TYPE_CHECKING:
    from neo4j import AsyncSession
    from npc_engine.engines.economy.pricing_engine import PricingEngine

# Minimum item count for an NPC to be considered able to trade.
_MIN_TRADE_ITEM_COUNT: int = 1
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
        player_quest_status: Player's active quest status or None if no active quest.
    """

    model_config = ConfigDict(frozen=True)

    npc_can_trade: bool = False
    npc_item_count: int = Field(default=0, ge=0)
    items_for_sale: tuple[SaleItem, ...] = ()
    player_quest_status: str | None = None


async def resolve_system_state(
    session: AsyncSession,
    npc_id: str,
    player_id: str | None,
    pricing_engine: PricingEngine,
) -> SystemStateContext:
    """Resolve live system state for one NPC+player pair using graph readers.

    Args:
        session: Active Neo4j async session (caller-managed).
        npc_id: NPC character node ID.
        player_id: Player character node ID; when None, quest state is skipped.
        pricing_engine: Engine that also prices the trade itself, so the NPC quotes the same number.

    Returns:
        SystemStateContext populated with live engine facts.
    """
    from npc_engine.graph.economy.item_queries import get_items_for_character
    from npc_engine.graph.quest.quest_queries import get_active_quest_for_player

    items = await get_items_for_character(session=session, character_id=npc_id)
    item_count = len(items) if isinstance(items, list) else 0
    can_trade = item_count >= _MIN_TRADE_ITEM_COUNT

    quest_status: str | None = None
    if player_id:
        active_quest = await get_active_quest_for_player(session=session, player_id=player_id)
        if active_quest:
            quest_status = str(active_quest.get("status", ""))

    return SystemStateContext(
        npc_can_trade=can_trade,
        npc_item_count=item_count,
        items_for_sale=tuple(
            SaleItem(
                id=item["id"], name=item["name"], type=item["type"],
                price=opening_price(pricing_engine, item["type"]),
            )
            for item in items[:MAX_ITEMS_SHOWN]
        ),
        player_quest_status=quest_status or None,
    )
