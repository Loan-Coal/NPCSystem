"""
Module: repository_base
Layer: graph
Purpose: Shared base class for Neo4j repository adapters. Provides one private
         async context manager that calls connect() and yields a session, so each
         subclass method does not repeat the connect-then-session boilerplate.
Does NOT: execute domain queries, contain engine logic, call LLMs, or import engines.
Dependencies injected: GraphDB (Neo4j driver holder), passed to __init__.
Used by: Neo4j repository adapters in graph/repositories/.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from neo4j import AsyncSession

from npc_engine.graph.infra.db import GraphDB


class Neo4jRepositoryBase:
    """Base class for session-per-call Neo4j repository adapters.

    Subclasses inherit ``_session()``, which calls ``connect()`` then opens a
    session via ``get_session()``. Public method signatures on subclasses are
    unchanged.
    """

    def __init__(self, graph_db: GraphDB) -> None:
        """Store the injected driver holder.

        Args:
            graph_db: Neo4j driver holder providing connect() + get_session().
        """
        self._graph_db = graph_db

    @asynccontextmanager
    async def _session(self) -> AsyncIterator[AsyncSession]:
        """Connect (idempotent) and yield one Neo4j session for a single operation."""
        await self._graph_db.connect()
        async with self._graph_db.get_session() as session:
            yield session
