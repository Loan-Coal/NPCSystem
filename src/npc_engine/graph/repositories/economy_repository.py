"""
Layer: graph
Purpose: Neo4j adapter for the economy graph domain. Opens a session per call from the
         injected GraphDB and delegates to pricing_queries / item_writer / currency_writer,
         so the trade engine depends on the EconomyGraphPort abstraction and holds no
         session. Swap seam for cache/alternate DB/microservice backends (DEC-122 / SEV-24).
Does NOT: compute fair prices, contain engine logic, call LLMs, or import the engines layer.
"""

from __future__ import annotations

from typing import Any

from npc_engine.graph.economy.currency_writer import transfer_currency_atomic
from npc_engine.graph.infra.db import GraphDB
from npc_engine.graph.economy.item_queries import get_item_by_id, list_inventory
from npc_engine.graph.economy.item_writer import transfer_item_atomic
from npc_engine.graph.economy.pricing_queries import PriceContext, get_price_context
from npc_engine.graph.repositories.repository_base import Neo4jRepositoryBase


class Neo4jEconomyRepository(Neo4jRepositoryBase):
    """Session-per-call Neo4j adapter for the economy domain (EconomyGraphPort)."""

    def __init__(self, graph_db: GraphDB) -> None:
        """Store the injected driver holder.

        Args:
            graph_db: Neo4j driver holder providing connect() + get_session().
        """
        super().__init__(graph_db)

    async def get_item(self, *, item_id: str) -> dict[str, Any] | None:
        """Open a session and return the stored item's properties, or None."""
        async with self._session() as session:
            return await get_item_by_id(session, item_id=item_id)

    async def list_inventory(self, *, character_id: str) -> list[dict[str, Any]] | None:
        """Open a session and return every item the character owns, or None when it does not exist."""
        async with self._session() as session:
            return await list_inventory(session, character_id=character_id)

    async def get_price_context(self, *, seller_id: str, buyer_id: str, world_id: str) -> PriceContext:
        """Open a session and return the circumstances that change an item's value."""
        async with self._session() as session:
            return await get_price_context(session, seller_id=seller_id, buyer_id=buyer_id, world_id=world_id)

    async def transfer_item_atomic(
        self,
        *,
        source_id: str,
        destination_id: str,
        item_id: str,
        quantity: int,
        reason: str,
        request_id: str,
        idempotency_key: str,
        transfer_kind: str,
    ) -> None:
        """Open a session and transfer an item atomically."""
        async with self._session() as session:
            await transfer_item_atomic(
                session,
                source_id=source_id,
                destination_id=destination_id,
                item_id=item_id,
                quantity=quantity,
                reason=reason,
                request_id=request_id,
                idempotency_key=idempotency_key,
                transfer_kind=transfer_kind,
            )

    async def transfer_currency_atomic(
        self,
        *,
        source_id: str,
        destination_id: str,
        amount: int,
        reason: str,
        request_id: str,
        idempotency_key: str,
        session_scope: str,
        transfer_kind: str,
    ) -> None:
        """Open a session and transfer currency atomically."""
        async with self._session() as session:
            await transfer_currency_atomic(
                session,
                source_id=source_id,
                destination_id=destination_id,
                amount=amount,
                reason=reason,
                request_id=request_id,
                idempotency_key=idempotency_key,
                session_scope=session_scope,
                transfer_kind=transfer_kind,
            )
