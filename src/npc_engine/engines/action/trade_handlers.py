"""
Layer: engines
Purpose: Handlers for the buy, sell and give_item actions; buy is priced by the game, not the request (DEC-403).
Does NOT: open sessions or write Cypher; the repository does.
"""

from __future__ import annotations

from uuid import UUID

from npc_engine.engines.action.models import ActionResult, BalancePair, BuyAction, GiveItemAction, SellAction
from npc_engine.engines.economy.pricing_engine import PricingEngine
from npc_engine.engines.interaction.negotiation_store import NegotiationStore
from npc_engine.graph.repositories.economy_repository import Neo4jEconomyRepository
from npc_engine.graph.repositories.player_trade_repository import (
    Neo4jPlayerTradeRepository,
    TradeKind,
)
from npc_engine.utils.errors import ItemTransferValidationError, NodeNotFoundError


class TradeHandlers:
    """Handlers for buy, sell and give_item."""

    def __init__(
        self,
        repository: Neo4jPlayerTradeRepository,
        negotiation_store: NegotiationStore,
        economy: Neo4jEconomyRepository,
        pricing_engine: PricingEngine,
        world_id: str,
    ) -> None:
        """Store the repository and what prices an item."""
        self._repository = repository
        self._negotiation_store = negotiation_store
        self._economy = economy
        self._pricing_engine = pricing_engine
        self._world_id = world_id

    async def buy(self, action_id: UUID, player_id: str, action: BuyAction) -> ActionResult:
        """Player buys an item from the NPC for at least the least price the NPC accepts.

        Raises:
            ItemTransferValidationError: NOT_FOR_SALE when the item has no price, PRICE_TOO_LOW below the least accepted.
        """
        least = await self._least_accepted_price(player_id, action)
        if action.price < least:
            raise ItemTransferValidationError(
                code="PRICE_TOO_LOW", detail=f"{action.item_id} costs at least {least}, offered {action.price}"
            )
        result = await self._run("buy", action_id, player_id, action.npc_id, action.item_id, action.price)
        self._clear_session(player_id, action.item_id, action.npc_id)
        return result

    async def _least_accepted_price(self, player_id: str, action: BuyAction) -> int:
        """Price the item as the quote does; a bargain for this player, NPC and item lowers it."""
        item = await self._economy.get_item(item_id=action.item_id)
        if item is None:
            raise NodeNotFoundError(node_type="Item", node_id=action.item_id)
        context = await self._economy.get_price_context(
            seller_id=action.npc_id, buyer_id=player_id, world_id=self._world_id
        )
        prices = self._pricing_engine.price_range(
            value=item.get("value"), item_type=item["type"], rarity=item.get("rarity"), context=context
        )
        if prices is None:
            raise ItemTransferValidationError(code="NOT_FOR_SALE", detail=f"{action.item_id} has no price")
        session = self._negotiation_store.get(player_id)
        if session is not None and (session.item_id, session.seller_id) == (action.item_id, action.npc_id):
            return session.threshold
        return prices.opening

    async def sell(self, action_id: UUID, player_id: str, action: SellAction) -> ActionResult:
        """Player sells an item to the NPC for at most the price the NPC offers.

        Raises:
            ItemTransferValidationError: NOT_FOR_SALE when the NPC will not buy the item, PRICE_TOO_HIGH above its offer.
        """
        most = await self._most_offered_price(player_id, action)
        if action.price > most:
            raise ItemTransferValidationError(
                code="PRICE_TOO_HIGH", detail=f"{action.npc_id} pays at most {most} for {action.item_id}, asked {action.price}"
            )
        result = await self._run("sell", action_id, player_id, action.npc_id, action.item_id, action.price)
        self._clear_session(player_id, action.item_id, action.npc_id)
        return result

    async def _most_offered_price(self, player_id: str, action: SellAction) -> int:
        """Price the item as the quote does; a selling bargain for this player, NPC and item raises it."""
        item = await self._economy.get_item(item_id=action.item_id)
        if item is None:
            raise NodeNotFoundError(node_type="Item", node_id=action.item_id)
        context = await self._economy.get_price_context(
            seller_id=action.npc_id, buyer_id=player_id, world_id=self._world_id
        )
        balance = await self._repository.get_balance(character_id=action.npc_id)
        offer = self._pricing_engine.purchase_range(
            value=item.get("value"), item_type=item["type"], context=context, balance=balance
        )
        if offer is None:
            raise ItemTransferValidationError(code="NOT_FOR_SALE", detail=f"{action.npc_id} will not buy {action.item_id}")
        session = self._negotiation_store.get(player_id)
        if session is not None and (session.item_id, session.seller_id, session.direction) == (
            action.item_id, action.npc_id, "sell"
        ):
            return min(session.threshold, balance)
        return offer.opening

    def _clear_session(self, player_id: str, item_id: str, npc_id: str) -> None:
        """Drop the player's bargain once the trade it was for has gone through."""
        session = self._negotiation_store.get(player_id)
        if session is not None and (session.item_id, session.seller_id) == (item_id, npc_id):
            self._negotiation_store.clear(player_id)

    async def give_item(self, action_id: UUID, player_id: str, action: GiveItemAction) -> ActionResult:
        """Player gives an item to the NPC for free."""
        return await self._run("give_item", action_id, player_id, action.npc_id, action.item_id, None)

    async def _run(
        self,
        kind: TradeKind,
        action_id: UUID,
        player_id: str,
        npc_id: str,
        item_id: str,
        price: int | None,
    ) -> ActionResult:
        balances = await self._repository.trade(
            action_id=action_id,
            kind=kind,
            player_id=player_id,
            npc_id=npc_id,
            item_id=item_id,
            price=price,
        )
        pair = None if balances is None else BalancePair(player=balances[0], npc=balances[1])
        return ActionResult(action_id=action_id, type=kind, balances=pair)
