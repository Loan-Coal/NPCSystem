"""
conftest.py — Neo4j integration test fixtures.

Provides neo4j_credentials: session-scoped credentials fixture that skips when
env vars are absent, and neo4j_rollback: a per-test snapshot/restore fixture that
ensures each integration test starts from a consistent Neo4j baseline.

Mechanism: snapshot
  Before the test: collect all node internal IDs present in the graph.
  After the test:  DETACH DELETE every node whose internal ID was not in
  the snapshot, restoring the graph to its pre-test state.

Transaction rollback cannot wrap these tests because every repository opens
its own auto-commit session (graph/infra/db.py:63), so a fixture-owned
transaction never sees their writes. Snapshot/restore is therefore the only
isolation mechanism that works without modifying repositories or test files.

Does NOT: seed data, run engines, or touch the app stack.

Dependencies injected: Neo4j via NEO4J_URI / NEO4J_USER / NEO4J_PASSWORD env
vars, or skips the test if they are absent.
"""

from __future__ import annotations

import os
from typing import AsyncIterator

import pytest
import pytest_asyncio
from neo4j import AsyncDriver, AsyncGraphDatabase


@pytest.fixture(scope="session")
def neo4j_credentials() -> tuple[str, str, str]:
    """Return (uri, user, password) from env vars; skip the test if any is missing."""
    uri = os.getenv("NEO4J_URI", "")
    user = os.getenv("NEO4J_USER", "")
    password = os.getenv("NEO4J_PASSWORD", "")
    if not uri or not user or not password:
        pytest.skip("NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD required for integration tests")
    return uri, user, password


def _neo4j_credentials() -> tuple[str, str, str] | None:
    """Return (uri, user, password) from env, or None if any is missing."""
    uri = os.getenv("NEO4J_URI", "")
    user = os.getenv("NEO4J_USER", "")
    password = os.getenv("NEO4J_PASSWORD", "")
    if uri and user and password:
        return uri, user, password
    return None


@pytest_asyncio.fixture
async def neo4j_rollback() -> AsyncIterator[AsyncDriver]:
    """Yield a Neo4j driver and restore the graph to its pre-test state on teardown.

    Mechanism: snapshot
      Pre-test: ``MATCH (n) RETURN id(n)`` captures every node's internal ID.
      Post-test: ``MATCH (n) WHERE NOT id(n) IN $pre_ids DETACH DELETE n`` removes
      every node created during the test, together with any relationships that hung
      off them.

    Why not transaction rollback: every repository calls
    ``async with self._graph_db.get_session()`` which opens an auto-commit session
    (graph/infra/db.py:63). A fixture-owned transaction is a different session and
    never sees those commits; wrapping the test body in a transaction and rolling
    back is therefore impossible without rewriting every repository.

    Skips the test if NEO4J_URI / NEO4J_USER / NEO4J_PASSWORD are not set,
    matching the convention used throughout the integration suite.
    """
    creds = _neo4j_credentials()
    if creds is None:
        pytest.skip("NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD required for integration tests")

    uri, user, password = creds
    driver = AsyncGraphDatabase.driver(uri, auth=(user, password))
    try:
        async with driver.session() as session:
            result = await session.run("MATCH (n) RETURN id(n) AS nid")
            pre_ids: list[int] = [record["nid"] async for record in result]

        yield driver
    finally:
        async with driver.session() as session:
            await session.run(
                "MATCH (n) WHERE NOT id(n) IN $pre_ids DETACH DELETE n",
                pre_ids=pre_ids,
            )
        await driver.close()
