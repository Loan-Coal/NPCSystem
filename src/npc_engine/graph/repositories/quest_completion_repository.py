"""
Layer: graph
Purpose: Neo4j adapter that completes a quest in one transaction (DEC-384).
Does NOT: call LLMs or hold quest policy.
"""
from __future__ import annotations

from typing import Any

from neo4j import AsyncTransaction

from npc_engine.config import Settings
from npc_engine.graph.infra.db import GraphDB
from npc_engine.graph.infra.transaction_coordinator import run_in_tx
from npc_engine.graph.quest.quest_completion_writer import (
    QuestCompletionOutcome,
    QuestCompletionWrite,
    complete_quest_in_tx,
)
from npc_engine.graph.repositories.repository_base import Neo4jRepositoryBase


class Neo4jQuestCompletionRepository(Neo4jRepositoryBase):
    """Session-per-call adapter around complete_quest_in_tx."""

    def __init__(self, graph_db: GraphDB, settings: Settings) -> None:
        """Store the driver holder and settings."""
        super().__init__(graph_db)
        self._settings = settings

    async def complete(self, write: QuestCompletionWrite, event_node: Any) -> QuestCompletionOutcome:
        """Complete the quest in one transaction; any error rolls back everything."""
        async with self._session() as session:

            async def _work(tx: AsyncTransaction) -> QuestCompletionOutcome:
                return await complete_quest_in_tx(
                    tx, settings=self._settings, write=write, event_node=event_node
                )

            return await run_in_tx(session, _work)
