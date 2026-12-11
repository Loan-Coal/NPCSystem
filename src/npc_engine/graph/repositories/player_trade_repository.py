"""
Layer: graph
Purpose: Neo4j writes for the buy, sell and give_item player actions .
Does NOT: call LLMs, or decide prices.
"""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from neo4j import AsyncTransaction

from npc_engine.config import Settings
from npc_engine.graph.character.action_participants import require_participants
from npc_engine.graph.economy.currency_writer import execute_currency_transfer_in_tx, get_character_balance
from npc_engine.graph.economy.item_queries import check_item_possession_in_tx
from npc_engine.graph.economy.item_writer import execute_item_transfer_in_tx
from npc_engine.graph.infra.db import GraphDB
from npc_engine.graph.repositories.repository_base import Neo4jRepositoryBase
from npc_engine.utils.errors import ItemTransferValidationError, NodeNotFoundError

_CYPHER_ITEM_EXISTS = "MATCH (i:Item {id: $id}) RETURN i.id AS id"

TradeKind = Literal["buy", "sell", "give_item"]

__all__ = [
    "Neo4jPlayerTradeRepository",
    "TradeKind",
    "check_item_possession_in_tx",
    "execute_currency_transfer_in_tx",
    "execute_item_transfer_in_tx",
    "require_participants",
]


class Neo4jPlayerTradeRepository(Neo4jRepositoryBase):
    """Player trade writes."""

    def __init__(self, graph_db: GraphDB, settings: Settings) -> None:
        """Store the driver holder and the settings the currency writer needs."""
        super().__init__(graph_db)
        self._settings = settings

    async def get_balance(self, *, character_id: str) -> int:
        """The character's current currency balance; 0 when the character does not exist."""
        async with self._session() as session:
            return await get_character_balance(session, character_id=character_id) or 0

    async def trade(
        self,
        *,
        action_id: UUID,
        kind: TradeKind,
        player_id: str,
        npc_id: str,
        item_id: str,
        price: int | None,
    ) -> tuple[int, int] | None:
        """Move one item (and the price, for buy and sell) in one transaction.

        Returns:
            (player_balance, npc_balance) after a buy or sell; None for give_item.
        """
        async with self._session() as session:
            tx = await session.begin_transaction()
            try:
                balances = await self._trade(tx, action_id, kind, player_id, npc_id, item_id, price)
                await tx.commit()
                return balances
            finally:
                await tx.close()

    async def _trade(
        self,
        tx: AsyncTransaction,
        action_id: UUID,
        kind: TradeKind,
        player_id: str,
        npc_id: str,
        item_id: str,
        price: int | None,
    ) -> tuple[int, int] | None:
        await require_participants(tx, player_id=player_id, npc_ids=[npc_id])
        result = await tx.run(_CYPHER_ITEM_EXISTS, id=item_id)
        if await result.single() is None:
            raise NodeNotFoundError(node_type="Item", node_id=item_id)
        giver, receiver = (npc_id, player_id) if kind == "buy" else (player_id, npc_id)
        if not await check_item_possession_in_tx(
            tx, player_id=giver, item_id=item_id, min_quantity=1
        ):
            raise ItemTransferValidationError(
                code="ITEM_NOT_OWNED", detail=f"{giver} does not own {item_id}"
            )
        key = str(action_id)
        balances: tuple[int, int] | None = None
        if kind != "give_item" and price is not None:
            paid = await execute_currency_transfer_in_tx(
                tx,
                settings=self._settings,
                source_id=receiver,
                destination_id=giver,
                amount=price,
                reason=f"player {kind}",
                request_id=key,
                idempotency_key=key,
                session_scope=f"action:{action_id}",
                transfer_kind=kind,
            )
            if receiver == player_id:
                balances = (paid.source_balance, paid.destination_balance)
            else:
                balances = (paid.destination_balance, paid.source_balance)
        await execute_item_transfer_in_tx(
            tx,
            source_id=giver,
            destination_id=receiver,
            item_id=item_id,
            quantity=1,
            reason=f"player {kind}",
            request_id=key,
            idempotency_key=key,
            transfer_kind=kind,
        )
        return balances
