"""
Layer: engines
Purpose: Evaluates trade offers and executes atomic item+currency transfers on acceptance.
Does NOT: apply business-policy caps, run Cypher, hold a session, or call LLMs.
"""

from __future__ import annotations

import uuid

from npc_engine.engines.economy.pricing_engine import PriceRange, PricingEngine
from npc_engine.engines.economy.trade_models import TradeResult
from npc_engine.graph.repositories.economy_repository import Neo4jEconomyRepository


class TradeEngine:
    """Evaluates trade offers and executes transfers when a fair price is met.

    Accepts an offer if offered_price >= fair_price. On acceptance, the item
    is transferred atomically from seller to buyer, and currency from buyer to
    seller, in two separate graph transactions.
    """

    def __init__(self, pricing_engine: PricingEngine, economy_repo: Neo4jEconomyRepository, world_id: str) -> None:
        """Initialise with a pre-constructed PricingEngine and economy repository.

        Args:
            pricing_engine: Configured PricingEngine used for fair-price calculation.
            economy_repo: Neo4jEconomyRepository for pricing-context reads + atomic transfers.
            world_id: ID of the WorldState node.
        """
        self._pricing_engine = pricing_engine
        self._economy: Neo4jEconomyRepository = economy_repo
        self._world_id = world_id

    async def evaluate_offer(
        self,
        buyer_id: str,
        seller_id: str,
        item_id: str,
        offered_price: int,
    ) -> TradeResult:
        """Evaluate a trade offer and execute transfers if accepted.

        Computes the fair price from the stored item, the seller's location, the state of
        the world, and whether buyer and seller share a faction. Accepts if offered_price >=
        fair_price; rejects otherwise. On acceptance, transfers item seller→buyer
        and currency buyer→seller atomically.

        Args:
            buyer_id: ID of the character making the offer.
            seller_id: ID of the character selling the item.
            item_id: ID of the Item node being traded.
            offered_price: Currency amount the buyer is offering.

        Returns:
            TradeResult with accepted flag, fair_price, final_price, and rejection_reason.
        """
        prices = await self._price_range(seller_id, buyer_id, item_id)
        if prices is None:
            return TradeResult(
                accepted=False, fair_price=None, final_price=None, rejection_reason=f"Item {item_id} is not for sale."
            )
        fair_price = prices.opening

        if offered_price < fair_price:
            return TradeResult(
                accepted=False,
                fair_price=fair_price,
                final_price=None,
                rejection_reason=f"Offered {offered_price} is below fair price {fair_price}.",
            )

        await self._execute_transfers(buyer_id, seller_id, item_id, offered_price)
        return TradeResult(
            accepted=True,
            fair_price=fair_price,
            final_price=offered_price,
            rejection_reason=None,
        )

    async def _price_range(self, seller_id: str, buyer_id: str, item_id: str) -> PriceRange | None:
        """Read the item and the seller's pricing context, and price the item; None when it is not for sale."""
        item = await self._economy.get_item(item_id=item_id)
        if item is None:
            return None
        context = await self._economy.get_price_context(
            seller_id=seller_id, buyer_id=buyer_id, world_id=self._world_id
        )
        return self._pricing_engine.price_range(
            value=item["value"],
            item_type=item["type"],
            rarity=item["rarity"],
            context=context,
        )

    async def _execute_transfers(
        self, buyer_id: str, seller_id: str, item_id: str, offered_price: int
    ) -> None:
        """Atomically transfer the item seller→buyer and currency buyer→seller."""
        trade_key = str(uuid.uuid4())
        await self._economy.transfer_item_atomic(
            source_id=seller_id,
            destination_id=buyer_id,
            item_id=item_id,
            quantity=1,
            reason="trade",
            request_id=trade_key,
            idempotency_key=f"item-{trade_key}",
            transfer_kind="trade",
        )
        await self._economy.transfer_currency_atomic(
            source_id=buyer_id,
            destination_id=seller_id,
            amount=offered_price,
            reason="trade",
            request_id=trade_key,
            idempotency_key=f"currency-{trade_key}",
            session_scope=trade_key,
            transfer_kind="trade",
        )
