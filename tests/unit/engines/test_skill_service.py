"""
Tests for graph.skill_service and graph.skill_queries.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from npc_engine.graph.character.skill_service import add_skill, increment_xp
from npc_engine.graph.character.skill_queries import (
    check_skill_threshold,
    get_characters_with_skill,
    get_skills,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _async_iter(rows: list[dict]):
    """Return an async iterable over a list of dicts."""
    class _Iter:
        def __init__(self):
            self._rows = iter(rows)

        def __aiter__(self):
            return self

        async def __anext__(self):
            try:
                return next(self._rows)
            except StopIteration:
                raise StopAsyncIteration

    return _Iter()


# ---------------------------------------------------------------------------
# add_skill
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_add_skill_calls_session_run() -> None:
    session = AsyncMock()
    await add_skill(session, character_id="char-1", skill_id="skill-sword", level=10, xp=50)
    session.run.assert_called_once()
    _, kwargs = session.run.call_args
    assert kwargs["character_id"] == "char-1"
    assert kwargs["skill_id"] == "skill-sword"
    assert kwargs["level"] == 10
    assert kwargs["xp"] == 50


@pytest.mark.asyncio
async def test_add_skill_defaults_xp_to_zero() -> None:
    session = AsyncMock()
    await add_skill(session, character_id="char-1", skill_id="skill-bow", level=5)
    _, kwargs = session.run.call_args
    assert kwargs["xp"] == 0


# ---------------------------------------------------------------------------
# get_skills (query layer)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_skills_returns_all_skills() -> None:
    rows = [{"skill_id": "skill-sword", "level": 10, "xp": 50}]

    async def _mock_run(*args, **kwargs):
        async def _records():
            for r in rows:
                yield r
        return _records()

    session = MagicMock()
    session.run = _mock_run
    result = await get_skills(session, character_id="char-1")
    assert result == rows


@pytest.mark.asyncio
async def test_get_skills_returns_empty_list_when_no_skills() -> None:
    async def _mock_run(*args, **kwargs):
        async def _records():
            return
            yield  # noqa: unreachable
        return _records()

    session = MagicMock()
    session.run = _mock_run
    result = await get_skills(session, character_id="char-nobody")
    assert result == []


# ---------------------------------------------------------------------------
# increment_xp
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_increment_xp_returns_new_level() -> None:
    session = AsyncMock()
    record = MagicMock()
    record.__getitem__ = MagicMock(side_effect=lambda k: 5 if k == "new_level" else None)
    session.run.return_value.single = AsyncMock(return_value=record)
    result = await increment_xp(session, character_id="char-1", skill_id="skill-sword", xp_delta=50, tick=1)
    assert result == 5


@pytest.mark.asyncio
async def test_increment_xp_returns_zero_when_no_record() -> None:
    session = AsyncMock()
    session.run.return_value.single = AsyncMock(return_value=None)
    result = await increment_xp(session, character_id="char-1", skill_id="skill-missing", xp_delta=10, tick=1)
    assert result == 0


@pytest.mark.asyncio
async def test_increment_xp_passes_tick() -> None:
    session = AsyncMock()
    record = MagicMock()
    record.__getitem__ = MagicMock(side_effect=lambda k: 1 if k == "new_level" else None)
    session.run.return_value.single = AsyncMock(return_value=record)
    await increment_xp(session, character_id="char-1", skill_id="skill-bow", xp_delta=30, tick=99)
    _, kwargs = session.run.call_args
    assert kwargs["tick"] == 99
    assert kwargs["xp_delta"] == 30


# ---------------------------------------------------------------------------
# get_characters_with_skill (query layer)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_characters_with_skill_returns_results() -> None:
    rows = [{"character_id": "char-1", "character_name": "Alice", "level": 20}]

    async def _mock_run(*args, **kwargs):
        async def _records():
            for r in rows:
                yield r
        return _records()

    session = MagicMock()
    session.run = _mock_run
    result = await get_characters_with_skill(session, skill_id="skill-sword", min_level=15)
    assert result[0]["character_id"] == "char-1"


# ---------------------------------------------------------------------------
# check_skill_threshold (query layer) — no record → False
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_check_skill_threshold_query_no_record_returns_false() -> None:
    session = AsyncMock()
    session.run.return_value.single = AsyncMock(return_value=None)
    result = await check_skill_threshold(
        session, character_id="char-x", skill_id="skill-x", min_level=1
    )
    assert result is False


@pytest.mark.asyncio
async def test_check_skill_threshold_query_record_true() -> None:
    session = AsyncMock()
    record = MagicMock()
    record.__getitem__ = MagicMock(side_effect=lambda k: True if k == "meets_threshold" else None)
    session.run.return_value.single = AsyncMock(return_value=record)
    result = await check_skill_threshold(
        session, character_id="char-1", skill_id="skill-sword", min_level=5
    )
    assert result is True
