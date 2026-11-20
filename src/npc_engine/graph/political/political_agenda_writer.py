"""
Module: political_agenda_writer
Layer: graph
Purpose: Write operations for Agenda nodes and SUPPORTS_AGENDA / OPPOSES_AGENDA edges.
Does NOT: call LLMs or tally votes (tallying is in the engine layer).
Dependencies injected: None (pure Cypher, session passed per call).
Used by: npc_engine.engines.agenda.agenda_engine
"""

from __future__ import annotations

from neo4j import AsyncSession


_CYPHER_SET_AGENDA_STATUS = """
MATCH (a:Agenda {id: $agenda_id})
SET a.status = $status
"""


async def set_agenda_status(
    session: AsyncSession,
    *,
    agenda_id: str,
    status: str,
) -> None:
    """Update the status of an Agenda node.

    Args:
        session: Active Neo4j async session.
        agenda_id: ID of the Agenda node.
        status: New status — 'open', 'passed', or 'failed'.
    """
    await session.run(_CYPHER_SET_AGENDA_STATUS, agenda_id=agenda_id, status=status)
