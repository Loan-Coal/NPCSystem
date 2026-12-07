"""
Layer: retrieval
Purpose: Shared Protocol types and type aliases for the retrieval layer.
Does NOT: implement any retrieval logic; Protocol and alias definitions only.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Protocol

from neo4j import AsyncSession

from npc_engine.retrieval.embedding.vector_store_protocol import VectorSearchResult

SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]
"""One async-context-manager-returning callable per session open."""


class EmbeddingIndexProtocol(Protocol):
    """Minimal protocol required by context builder and dialogue handler."""

    async def search(
        self,
        query: str,
        top_k: int,
        filter_ids: set[str] | None = None,
    ) -> list[VectorSearchResult]:
        """Return top-k semantic retrieval rows.

        Args:
            query: Text query to embed and search.
            top_k: Maximum number of results to return.
            filter_ids: When provided, restrict results to items with these IDs.

        Returns:
            List of VectorSearchResult dicts sorted by descending score.
        """
