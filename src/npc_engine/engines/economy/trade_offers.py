"""
Layer: engines
Purpose: The one price rule for buy and sell, and the lists of what an NPC sells and would buy (T47.4).
Does NOT: open sessions or write Cypher; the repositories do.
"""

from __future__ import annotations

from typing import Any, NamedTuple

from pydantic import BaseModel

from npc_engine.engines.economy.pricing_engine import PricingEngine
from npc_engine.engines.interaction.negotiation_store import NegotiationSession, NegotiationStore
from npc_engine.graph.economy.pricing_queries import PriceContext
from npc_engine.graph.repositories.economy_repository import Neo4jEconomyRepository
from npc_engine.graph.repositories.player_trade_repository import Neo4jPlayerTradeRepository
from npc_engine.utils.errors import ItemTransferValidationError, NodeNotFoundError


class TradeOffer(BaseModel):
    """One priced item as the game sees it."""

    item_id: str
    name: str
    type: str
    opening_price: int
    price: int
    bargaining: bool


class TradeOfferLists(BaseModel):
    """What an NPC sells to a player and what it would buy from them."""

    for_sale: list[TradeOffer]
    would_buy: list[TradeOffer]


class _Quote(NamedTuple):
    opening: int
    price: int
    bargaining: bool


class TradeOffers:
    """Prices every item an NPC trades with a player; buy and sell use the same rule."""

    def __init__(
        self,
        *,
        economy: Neo4jEconomyRepository,
        repository: Neo4jPlayerTradeRepository,
        negotiation_store: NegotiationStore,
        pricing_engine: PricingEngine,
        world_id: str,
    ) -> None:
        """Store what reads items and balances, the open bargains and the pricing rules."""
        self._economy = economy
        self._repository = repository
        self._negotiation_store = negotiation_store
        self._pricing_engine = pricing_engine
        self._world_id = world_id

    async def for_player(self, *, npc_id: str, player_id: str) -> TradeOfferLists:
        """List every priced item the NPC sells to the player and every priced item it would buy from them.

        Raises:
            NodeNotFoundError: the NPC or the player does not exist.
        """
        selling = await self._inventory(npc_id)
        buying = await self._inventory(player_id)
        context = await self._economy.get_price_context(seller_id=npc_id, buyer_id=player_id, world_id=self._world_id)
        balance = await self._repository.get_balance(character_id=npc_id)
        sale = (_listed(i, self._asking(player_id, npc_id, i["id"], i, context)) for i in selling)
        wanted = (_listed(i, self._offering(player_id, npc_id, i["id"], i, context, balance)) for i in buying)
        return TradeOfferLists(
            for_sale=[o for o in sale if o is not None], would_buy=[o for o in wanted if o is not None]
        )

    async def least_accepted_price(self, *, player_id: str, npc_id: str, item_id: str) -> int:
        """The least the NPC takes for the item: an open bargain's threshold, else its opening price.

        Raises:
            NodeNotFoundError: the item does not exist.
            ItemTransferValidationError: NOT_FOR_SALE when the item has no price.
        """
        item = await self._item(item_id)
        context = await self._economy.get_price_context(seller_id=npc_id, buyer_id=player_id, world_id=self._world_id)
        offer = self._asking(player_id, npc_id, item_id, item, context)
        if offer is None:
            raise ItemTransferValidationError(code="NOT_FOR_SALE", detail=f"{item_id} has no price")
        return offer.price

    async def most_offered_price(self, *, player_id: str, npc_id: str, item_id: str) -> int:
        """The most the NPC pays for the item: an open bargain's threshold, else its opening offer, capped by its coins.

        Raises:
            NodeNotFoundError: the item does not exist.
            ItemTransferValidationError: NOT_FOR_SALE when the NPC will not buy the item.
        """
        item = await self._item(item_id)
        context = await self._economy.get_price_context(seller_id=npc_id, buyer_id=player_id, world_id=self._world_id)
        balance = await self._repository.get_balance(character_id=npc_id)
        offer = self._offering(player_id, npc_id, item_id, item, context, balance)
        if offer is None:
            raise ItemTransferValidationError(code="NOT_FOR_SALE", detail=f"{npc_id} will not buy {item_id}")
        return offer.price

    async def _inventory(self, character_id: str) -> list[dict[str, Any]]:
        items = await self._economy.list_inventory(character_id=character_id)
        if items is None:
            raise NodeNotFoundError(node_type="Character", node_id=character_id)
        return items

    async def _item(self, item_id: str) -> dict[str, Any]:
        item = await self._economy.get_item(item_id=item_id)
        if item is None:
            raise NodeNotFoundError(node_type="Item", node_id=item_id)
        return item

    def _bargain(self, player_id: str, npc_id: str, item_id: str, direction: str) -> NegotiationSession | None:
        session = self._negotiation_store.get(player_id)
        if session is not None and (session.item_id, session.seller_id, session.direction) == (
            item_id, npc_id, direction
        ):
            return session
        return None

    def _asking(
        self, player_id: str, npc_id: str, item_id: str, item: dict[str, Any], context: PriceContext
    ) -> _Quote | None:
        prices = self._pricing_engine.price_range(
            value=item.get("value"), item_type=item["type"], rarity=item.get("rarity"), context=context
        )
        if prices is None:
            return None
        session = self._bargain(player_id, npc_id, item_id, "buy")
        price = prices.opening if session is None else session.threshold
        return _Quote(prices.opening, price, session is not None)

    def _offering(
        self, player_id: str, npc_id: str, item_id: str, item: dict[str, Any], context: PriceContext, balance: int
    ) -> _Quote | None:
        prices = self._pricing_engine.purchase_range(
            value=item.get("value"), item_type=item["type"], context=context, balance=balance
        )
        if prices is None:
            return None
        session = self._bargain(player_id, npc_id, item_id, "sell")
        price = prices.opening if session is None else min(session.threshold, balance)
        return _Quote(prices.opening, price, session is not None)


def _listed(item: dict[str, Any], quote: _Quote | None) -> TradeOffer | None:
    if quote is None:
        return None
    return TradeOffer(
        item_id=item["id"], name=item["name"], type=item["type"],
        opening_price=quote.opening, price=quote.price, bargaining=quote.bargaining,
    )
