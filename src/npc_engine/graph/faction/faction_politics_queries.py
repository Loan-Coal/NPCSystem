"""
Module: faction_politics_queries
Layer: graph
Purpose: Cypher read queries for faction politics engine — recent events,
         character faction membership, and all faction standings.
Does NOT: write to the graph, open transactions, or call LLMs.
Dependencies injected: AsyncSession.
Used by: npc_engine.api.routes.faction_politics (read path only; writer engine removed T3.2)
"""

from __future__ import annotations

from neo4j import AsyncSession

# ---------------------------------------------------------------------------
# Cypher constants
# ---------------------------------------------------------------------------

_DEFAULT_EVENT_LIMIT = 20

CYPHER_GET_RECENT_EVENTS = """
MATCH (e:Event)
WHERE e.src_character_id IS NOT NULL
  AND e.event_type IS NOT NULL
RETURN e.id AS event_id, e.event_type AS event_type, e.src_character_id AS src_character_id
ORDER BY e.tick_id DESC
LIMIT $limit
"""


# ---------------------------------------------------------------------------
# Public functions
# ---------------------------------------------------------------------------


async def get_recent_events(
    session: AsyncSession,
    limit: int = _DEFAULT_EVENT_LIMIT,
) -> list[dict[str, str]]:
    """Return the most recent events that have a src_character_id and event_type.

    Args:
        session: Active Neo4j async session.
        limit: Maximum number of events to return (default 20).

    Returns:
        List of dicts with keys event_id, event_type, src_character_id.
    """
    result = await session.run(CYPHER_GET_RECENT_EVENTS, limit=limit)
    return [
        {
            "event_id": r["event_id"],
            "event_type": r["event_type"],
            "src_character_id": r["src_character_id"],
        }
        async for r in result
    ]
