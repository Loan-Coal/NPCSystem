"""
test_neo4j_isolation.py — Tests for the neo4j_rollback snapshot/restore fixture.

Verifies that the fixture prevents state leakage between integration tests: nodes
created by one test are deleted after it completes, so the next test starts from
the same baseline.

Does NOT: test domain logic or repository methods.

Dependencies injected: Neo4j via neo4j_rollback fixture (tests/integration/conftest.py).
"""

from __future__ import annotations

import pytest

_MARKER_LABEL = "_T33IsolationProbe"
_MARKER_PROP = "isolation_tag"
_MARKER_VALUE = "t33_rollback_probe"


async def test_isolation_first_creates_node(neo4j_rollback) -> None:
    """First test creates a marker node; the fixture must delete it after this test.

    Without the rollback fixture this node persists into the next test and causes
    test_isolation_second_sees_no_leaked_node to fail.
    """
    driver = neo4j_rollback
    async with driver.session() as session:
        await session.run(
            f"CREATE (n:{_MARKER_LABEL} {{{_MARKER_PROP}: $val}})",
            val=_MARKER_VALUE,
        )
        result = await session.run(
            f"MATCH (n:{_MARKER_LABEL} {{{_MARKER_PROP}: $val}}) RETURN count(n) AS cnt",
            val=_MARKER_VALUE,
        )
        record = await result.single()
        assert record["cnt"] == 1, "Marker node was not created in the graph"


async def test_isolation_second_sees_no_leaked_node(neo4j_rollback) -> None:
    """Second test asserts the fixture cleaned up the node from the first test.

    If the fixture is absent or broken the marker node created by the first test
    is still present, and this assertion fails, proving isolation was not maintained.
    """
    driver = neo4j_rollback
    async with driver.session() as session:
        result = await session.run(
            f"MATCH (n:{_MARKER_LABEL} {{{_MARKER_PROP}: $val}}) RETURN count(n) AS cnt",
            val=_MARKER_VALUE,
        )
        record = await result.single()
        assert record["cnt"] == 0, (
            "Marker node from previous test leaked into this test: "
            "neo4j_rollback fixture is absent or not cleaning up correctly."
        )
