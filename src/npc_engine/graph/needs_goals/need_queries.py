"""
Layer: graph
Purpose: Read-only Cypher queries for Need nodes (Phase 7.3 Social Simulation).
         Returns dicts suitable for engine processing.
Does NOT: write to the graph, call LLMs, or import engine-layer code.
"""

from __future__ import annotations

from typing import Any

from neo4j import AsyncSession


async def get_needs_for_character(
    session: AsyncSession,
    character_id: str,
    below: int | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """Fetch Need nodes owned by a character, optionally filtered and limited.

    Args:
        session: Active Neo4j async session.
        character_id: The character whose needs to retrieve.
        below: When set, return only needs whose level is strictly less than this value,
            ordered by level ascending (most urgent first).
        limit: When set together with below, cap the result to this many rows.

    Returns:
        List of dicts with keys: need_id, kind, level, decay_rate, character_id.
    """
    if below is not None:
        limit_clause = f"LIMIT {int(limit)}" if limit is not None else ""
        result = await session.run(
            f"""
            MATCH (c:Character {{id: $character_id}})-[:HAS_NEED]->(n:Need)
            WHERE n.level < $below
            RETURN n.id AS need_id,
                   n.kind AS kind,
                   n.level AS level,
                   n.decay_rate AS decay_rate,
                   $character_id AS character_id
            ORDER BY n.level ASC
            {limit_clause}
            """,
            character_id=character_id,
            below=below,
        )
    else:
        result = await session.run(
            """
            MATCH (c:Character {id: $character_id})-[:HAS_NEED]->(n:Need)
            RETURN n.id AS need_id,
                   n.kind AS kind,
                   n.level AS level,
                   n.decay_rate AS decay_rate,
                   $character_id AS character_id
            """,
            character_id=character_id,
        )
    return [dict(r) async for r in result]


async def get_all_needs_below_threshold(
    session: AsyncSession,
    *,
    threshold: int,
) -> list[dict[str, Any]]:
    """Fetch all Need nodes whose level is at or below threshold.

    Args:
        session: Active Neo4j async session.
        threshold: Maximum level to include (inclusive).

    Returns:
        List of dicts with keys: need_id, kind, level, decay_rate, character_id.
    """
    result = await session.run(
        """
        MATCH (c:Character)-[:HAS_NEED]->(n:Need)
        WHERE n.level <= $threshold
        RETURN n.id AS need_id,
               n.kind AS kind,
               n.level AS level,
               n.decay_rate AS decay_rate,
               c.id AS character_id
        """,
        threshold=threshold,
    )
    return [dict(r) async for r in result]


async def get_all_needs_with_location(
    session: AsyncSession,
) -> list[dict[str, Any]]:
    """Fetch all Need nodes joined with the character's current location and any satisfiers.

    This is the primary query for NeedDecayEngine — one round-trip to compute
    net decay for all characters simultaneously.

    The query uses OPTIONAL MATCH for satisfiers so that needs without a satisfier
    at the character's location still appear in the result.

    Args:
        session: Active Neo4j async session.

    Returns:
        List of dicts with keys:
            need_id, kind, level, decay_rate, character_id,
            location_id (nullable), satisfaction_magnitude (0 if no satisfier).
    """
    result = await session.run(
        """
        MATCH (c:Character)-[:HAS_NEED]->(n:Need)
        OPTIONAL MATCH (c)-[:LOCATED_AT]->(loc:Location)
        OPTIONAL MATCH (loc)-[sat:SATISFIES_NEED]->(n)
        RETURN n.id AS need_id,
               n.kind AS kind,
               n.level AS level,
               n.decay_rate AS decay_rate,
               c.id AS character_id,
               loc.id AS location_id,
               coalesce(sat.magnitude, 0) AS satisfaction_magnitude
        """
    )
    return [dict(r) async for r in result]


async def get_satisfying_location_for_need(
    session: AsyncSession,
    character_id: str,
    need_kind: str,
) -> str | None:
    """Return the ID of a location that satisfies a need of the given kind for this character.

    Scopes the query to the character's own Need nodes so that different NPCs
    with different SATISFIES_NEED wiring get different results. Ordered by
    location id for determinism.

    Args:
        session: Active Neo4j async session.
        character_id: ID of the character whose needs are being satisfied.
        need_kind: The need kind to satisfy (e.g. 'hunger', 'social').

    Returns:
        Location node ID string, or None if no satisfying location is found.
    """
    result = await session.run(
        """
        MATCH (c:Character {id: $character_id})-[:HAS_NEED]->(n:Need)
        WHERE n.kind = $need_kind
        MATCH (loc:Location)-[:SATISFIES_NEED]->(n)
        RETURN loc.id AS location_id
        ORDER BY loc.id
        LIMIT 1
        """,
        character_id=character_id,
        need_kind=need_kind,
    )
    record = await result.single()
    if record is None:
        return None
    return str(record["location_id"])


