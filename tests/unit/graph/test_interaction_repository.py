"""Unit tests for Neo4jInteractionRepository (DEC-122 / SEV-24 interaction slice).

Covers the InteractionGraphPort adapter against a fake GraphDB (session-per-call seam):
each method opens one session and delegates to the matching graph query/writer function.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any, AsyncIterator
from unittest.mock import AsyncMock, patch

import pytest

from npc_engine.graph.repositories.interaction_repository import Neo4jInteractionRepository

_MOD = "npc_engine.graph.repositories.interaction_repository"


class _FakeGraphDB:
    def __init__(self, session: Any) -> None:
        self._session = session
        self.connect_calls = 0

    async def connect(self) -> None:
        self.connect_calls += 1

    @asynccontextmanager
    async def get_session(self) -> AsyncIterator[Any]:
        yield self._session


@pytest.mark.asyncio
async def test_get_quest_state_delegates_keyword_args():
    db = _FakeGraphDB(object())
    repo = Neo4jInteractionRepository(db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.get_quest_state", new=AsyncMock(return_value={"quest_id": "q1"})) as fn:
        result = await repo.get_quest_state(quest_id="q1", player_id="p1")

    assert result == {"quest_id": "q1"}
    assert db.connect_calls == 1
    fn.assert_awaited_once_with(session=db._session, quest_id="q1", player_id="p1")


@pytest.mark.asyncio
async def test_get_active_quest_for_player_delegates_positional():
    db = _FakeGraphDB(object())
    repo = Neo4jInteractionRepository(db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.get_active_quest_for_player", new=AsyncMock(return_value=None)) as fn:
        result = await repo.get_active_quest_for_player(player_id="p1")

    assert result is None
    fn.assert_awaited_once_with(db._session, "p1")
