"""
test_dialogue_archetype_fallback.py - Unit tests for archetype-keyed dialogue
fallbacks (ISSUE-081): the canned/degradation tier must use the NPC's real
archetype line instead of the hardcoded "default".

Does NOT: hit Neo4j or a real LLM (adapter + session are mocked).
"""

from __future__ import annotations

from typing import cast

import pytest
from neo4j import AsyncSession

from npc_engine.graph.graph_reader import get_npc_archetype


# ---------------------------------------------------------------------------
# get_npc_archetype graph reader
# ---------------------------------------------------------------------------


class _Result:
    def __init__(self, record: dict | None) -> None:
        self._record = record

    async def single(self) -> dict | None:
        return self._record

    async def consume(self) -> None:
        return None


class _Session:
    def __init__(self, record: dict | None) -> None:
        self._record = record
        self.run_args: tuple | None = None

    async def run(self, query: str, params: dict) -> _Result:
        self.run_args = (query, params)
        return _Result(self._record)


@pytest.mark.asyncio
async def test_get_npc_archetype_returns_field() -> None:
    session = _Session({"archetype": "innkeeper"})
    result = await get_npc_archetype(cast(AsyncSession, session), "mira_innkeeper")
    assert result == "innkeeper"


@pytest.mark.asyncio
async def test_get_npc_archetype_none_when_missing() -> None:
    session = _Session(None)
    result = await get_npc_archetype(cast(AsyncSession, session), "ghost")
    assert result is None
