"""
Layer: engines
Purpose: Handlers for the buy, sell and give_item actions.
Does NOT: open sessions or write Cypher; the repository does.
"""

from __future__ import annotations

from uuid import UUID

from npc_engine.engines.action.models import ActionResult, BalancePair, BuyAction, GiveItemAction, SellAction
from npc_engine.graph.repositories.player_trade_repository import (
    Neo4jPlayerTradeRepository,
    TradeKind,
)


class TradeHandlers:
    """Handlers for buy, sell and give_item."""

    def __init__(self, repository: Neo4jPlayerTradeRepository) -> None:
        """Store the repository."""
        self._repository = repository

    async def buy(self, action_id: UUID, player_id: str, action: BuyAction) -> ActionResult:
        """Player buys an item from the NPC at the action's price."""
        return await self._run("buy", action_id, player_id, action.npc_id, action.item_id, action.price)

    async def sell(self, action_id: UUID, player_id: str, action: SellAction) -> ActionResult:
        """Player sells an item to the NPC at the action's price."""
        return await self._run("sell", action_id, player_id, action.npc_id, action.item_id, action.price)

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
