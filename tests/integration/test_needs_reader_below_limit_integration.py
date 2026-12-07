"""
Layer: test (integration)
Purpose: Verify get_needs_for_character with below= and limit= parameters against a live Neo4j instance.
Does NOT: test engine logic or context assembly — graph query correctness only.
"""

from __future__ import annotations

import pytest
from neo4j import AsyncDriver

from npc_engine.graph.needs_goals.need_queries import get_needs_for_character


_CHARACTER_ID = "_test_needs_reader_char_"
_NEED_HIGH = {"id": "_test_need_high_", "kind": "social", "level": 80, "decay_rate": 1}
_NEED_MED = {"id": "_test_need_med_", "kind": "hunger", "level": 40, "decay_rate": 2}
_NEED_LOW = {"id": "_test_need_low_", "kind": "rest", "level": 10, "decay_rate": 3}


async def _seed(driver: AsyncDriver) -> None:
    """Create character and three needs at different levels."""
    async with driver.session() as session:
        await session.run(
            "CREATE (:Character {id: $cid})",
            cid=_CHARACTER_ID,
        )
        for need in (_NEED_HIGH, _NEED_MED, _NEED_LOW):
            await session.run(
                """
                MATCH (c:Character {id: $cid})
                CREATE (c)-[:HAS_NEED]->(:Need {
                    id: $id, kind: $kind, level: $level, decay_rate: $decay_rate
                })
                """,
                cid=_CHARACTER_ID,
                **need,
            )


@pytest.mark.asyncio
async def test_get_needs_no_filter_returns_all(neo4j_rollback: AsyncDriver) -> None:
    """Without below/limit, all three needs are returned."""
    await _seed(neo4j_rollback)
    async with neo4j_rollback.session() as session:
        rows = await get_needs_for_character(session=session, character_id=_CHARACTER_ID)
    assert len(rows) == 3


@pytest.mark.asyncio
async def test_get_needs_below_filters_strictly(neo4j_rollback: AsyncDriver) -> None:
    """below=50 returns only needs with level < 50 (med=40, low=10), not high=80."""
    await _seed(neo4j_rollback)
    async with neo4j_rollback.session() as session:
        rows = await get_needs_for_character(
            session=session, character_id=_CHARACTER_ID, below=50
        )
    levels = {r["level"] for r in rows}
    assert 80 not in levels, "high-level need must be excluded by below=50"
    assert 40 in levels
    assert 10 in levels


@pytest.mark.asyncio
async def test_get_needs_below_with_limit_1_returns_most_urgent(neo4j_rollback: AsyncDriver) -> None:
    """below=50, limit=1 returns exactly one row: the most urgent (level=10)."""
    await _seed(neo4j_rollback)
    async with neo4j_rollback.session() as session:
        rows = await get_needs_for_character(
            session=session, character_id=_CHARACTER_ID, below=50, limit=1
        )
    assert len(rows) == 1, f"Expected exactly 1 row, got {len(rows)}"
    assert rows[0]["level"] == 10, (
        f"Expected the most urgent need (level=10), got level={rows[0]['level']}"
    )


@pytest.mark.asyncio
async def test_get_needs_below_threshold_above_all_returns_empty(neo4j_rollback: AsyncDriver) -> None:
    """below=5 matches no need; result is empty."""
    await _seed(neo4j_rollback)
    async with neo4j_rollback.session() as session:
        rows = await get_needs_for_character(
            session=session, character_id=_CHARACTER_ID, below=5
        )
    assert rows == [], f"Expected empty result, got {rows}"
