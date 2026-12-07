"""Unit tests for Neo4jRepositoryBase._session context manager."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

import pytest

from npc_engine.graph.repositories.repository_base import Neo4jRepositoryBase


class _FakeGraphDB:
    def __init__(self, session: Any) -> None:
        self._session_obj = session
        self.connect_calls = 0

    async def connect(self) -> None:
        self.connect_calls += 1

    @asynccontextmanager
    async def get_session(self) -> AsyncIterator[Any]:
        yield self._session_obj


@pytest.mark.asyncio
async def test_session_calls_connect_and_yields_session():
    """_session() calls connect() exactly once and yields the graph session."""
    session_obj = object()
    db = _FakeGraphDB(session_obj)
    base = Neo4jRepositoryBase(db)  # type: ignore[arg-type]

    async with base._session() as s:
        assert s is session_obj

    assert db.connect_calls == 1


@pytest.mark.asyncio
async def test_session_called_twice_connects_twice():
    """Each _session() call invokes connect(); idempotency is GraphDB's concern."""
    session_obj = object()
    db = _FakeGraphDB(session_obj)
    base = Neo4jRepositoryBase(db)  # type: ignore[arg-type]

    async with base._session() as _:
        pass
    async with base._session() as _:
        pass

    assert db.connect_calls == 2


@pytest.mark.asyncio
async def test_session_propagates_exception():
    """An exception raised inside _session() propagates to the caller."""
    db = _FakeGraphDB(object())
    base = Neo4jRepositoryBase(db)  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="boom"):
        async with base._session() as _:
            raise ValueError("boom")
