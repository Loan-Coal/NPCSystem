"""
Module: need_writer
Layer: graph
Purpose: Write operations for Need nodes (Phase 7.3 Social Simulation).
         Creates needs, updates their level (clamped to [0, 100]),
         and links satisfier relationships.
Does NOT: read graph state, call LLMs, or import engine-layer code.
Dependencies injected: None (pure Cypher, session passed per call).
Used by: npc_engine.engines.need.need_decay_engine
"""

from __future__ import annotations

from neo4j import AsyncSession


async def set_need_level(
    session: AsyncSession,
    *,
    need_id: str,
    level: int,
) -> None:
    """Update the level of a Need node, clamping to [0, 100].

    Args:
        session: Active Neo4j async session.
        need_id: ID of the need to update.
        level: New level (clamped to [0, 100] before write).
    """
    clamped = max(0, min(100, level))
    await session.run(
        "MATCH (n:Need {id: $need_id}) SET n.level = $level",
        need_id=need_id,
        level=clamped,
    )


