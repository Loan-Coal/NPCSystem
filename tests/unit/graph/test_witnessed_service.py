"""
Tests for witnessed_service and witnessed_queries.
"""
from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from npc_engine.graph.knowledge.witnessed_queries import (
    get_witnessed_by,
    get_witnesses_of_event,
)
from npc_engine.graph.knowledge.witnessed_service import (
    mark_disclosed,
    record_witness,
)


class _AsyncRows:
    """Minimal async-iterable with consume() for mocking Neo4j results."""

    def __init__(self, rows: list) -> None:
        self._rows = list(rows)
        self._idx = 0

    def __aiter__(self) -> "_AsyncRows":
        return self

    async def __anext__(self) -> dict:
        if self._idx >= len(self._rows):
            raise StopAsyncIteration
        row = self._rows[self._idx]
        self._idx += 1
        return row

    async def consume(self) -> None:
        pass


# ---------------------------------------------------------------------------
# record_witness
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_record_witness_calls_run_with_correct_params() -> None:
    session = AsyncMock()
    await record_witness(
        session,
        witness_id="char-A",
        subject_id="char-B",
        event_id="event-1",
        action_type="stole",
        tick=42,
        clarity=80,
        interpretation="Char B was clearly stealing",
    )
    session.run.assert_called_once()
    _, kwargs = session.run.call_args
    assert kwargs["witness_id"] == "char-A"
    assert kwargs["subject_id"] == "char-B"
    assert kwargs["event_id"] == "event-1"
    assert kwargs["action_type"] == "stole"
    assert kwargs["witnessed_at_tick"] == 42
    assert kwargs["clarity"] == 80
    assert kwargs["interpretation"] == "Char B was clearly stealing"


@pytest.mark.asyncio
async def test_record_witness_two_witnesses_for_same_event() -> None:
    """Two NPCs at the same location should each get a WITNESSED edge."""
    session = AsyncMock()
    for witness_id in ("char-A", "char-C"):
        await record_witness(
            session,
            witness_id=witness_id,
            subject_id="char-B",
            event_id="event-1",
            action_type="attacked",
            tick=10,
            clarity=70,
            interpretation="Unprovoked attack",
        )
    assert session.run.call_count == 2


# ---------------------------------------------------------------------------
# get_witnesses_of_event (query layer)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_witnesses_of_event_returns_list() -> None:
    rows = [{"witness_id": "char-A"}]
    session = AsyncMock()
    session.run = AsyncMock(return_value=_AsyncRows(rows))
    result = await get_witnesses_of_event(session, event_id="ev-1")
    assert result[0]["witness_id"] == "char-A"


@pytest.mark.asyncio
async def test_get_witnesses_of_event_empty() -> None:
    session = AsyncMock()
    session.run = AsyncMock(return_value=_AsyncRows([]))
    result = await get_witnesses_of_event(session, event_id="ev-1")
    assert result == []


# ---------------------------------------------------------------------------
# get_witnessed_by (query layer)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_witnessed_by_returns_list() -> None:
    rows = [{"witness_id": "char-X", "subject_id": "char-B"}]
    session = AsyncMock()
    session.run = AsyncMock(return_value=_AsyncRows(rows))
    result = await get_witnessed_by(session, subject_id="char-B", limit=5)
    assert result[0]["subject_id"] == "char-B"


# ---------------------------------------------------------------------------
# mark_disclosed
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_mark_disclosed_calls_run_with_correct_params() -> None:
    session = AsyncMock()
    await mark_disclosed(
        session,
        witness_id="char-A",
        subject_id="char-B",
        event_id="event-1",
    )
    session.run.assert_called_once()
    _, kwargs = session.run.call_args
    assert kwargs["witness_id"] == "char-A"
    assert kwargs["subject_id"] == "char-B"
    assert kwargs["event_id"] == "event-1"
