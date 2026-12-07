"""
test_graph_reader.py - Unit tests for graph/graph_reader.py public readers.

Does NOT: connect to Neo4j. Uses the _mock_session pattern.

Dependencies injected: AsyncMock Neo4j sessions.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from npc_engine.graph.graph_reader import (
    get_character_with_relations,
    get_events_for_npc,
    get_known_event_ids_for_npc,
    get_location_context,
    get_npc_archetype,
    get_npc_location_id,
    get_npc_player_edge,
    get_npc_voice_descriptor,
)


# ---------------------------------------------------------------------------
# Mock helpers
# ---------------------------------------------------------------------------


def _mock_record(data: dict) -> MagicMock:
    """Return a mock Neo4j record supporting subscript access and .data()."""
    record = MagicMock()
    record.__getitem__ = MagicMock(side_effect=lambda k: data[k])
    record.data = MagicMock(return_value=data)
    return record


def _mock_session(record_dict: dict | None) -> MagicMock:
    """Return a mock session whose result.single() returns one record or None."""
    result = AsyncMock()
    result.single = AsyncMock(
        return_value=_mock_record(record_dict) if record_dict is not None else None
    )
    result.consume = AsyncMock()
    session = MagicMock()
    session.run = AsyncMock(return_value=result)
    return session


class _AsyncResult:
    """Async-iterable mock result for readers that iterate over rows."""

    def __init__(self, records: list[MagicMock]) -> None:
        self._records = records
        self._iter = iter(records)
        self.consume = AsyncMock()

    def __aiter__(self) -> "_AsyncResult":
        return self

    async def __anext__(self) -> MagicMock:
        try:
            return next(self._iter)
        except StopIteration:
            raise StopAsyncIteration


def _mock_session_iter(records: list[dict]) -> MagicMock:
    """Return a mock session whose result supports async iteration."""
    mock_records = [_mock_record(r) for r in records]
    result = _AsyncResult(mock_records)
    session = MagicMock()
    session.run = AsyncMock(return_value=result)
    return session


# ---------------------------------------------------------------------------
# get_character_with_relations
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_character_with_relations_returns_data() -> None:
    """Happy path: record with character and relations is returned."""
    char_props = {"id": "npc1", "name": "Alice"}
    relations = [{"relation": {"trust": 0.8}, "character": {"id": "npc2"}}]
    session = _mock_session({"character": char_props, "relations": relations})
    result = await get_character_with_relations(session, "npc1")
    assert result["character"]["id"] == "npc1"
    assert len(result["relations"]) == 1


@pytest.mark.asyncio
async def test_get_character_with_relations_no_result() -> None:
    """No-result path: missing character returns empty structure."""
    session = _mock_session(None)
    result = await get_character_with_relations(session, "unknown")
    assert result["character"] is None
    assert result["relations"] == []


# ---------------------------------------------------------------------------
# get_events_for_npc
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_events_for_npc_returns_events() -> None:
    """Happy path: events are returned as a list of dicts."""
    row = {"event": {"id": "evt1", "summary": "A fight"}, "knowledge_state": "active", "distorted_summary": None, "firsthand": True, "other_accounts": []}
    session = _mock_session_iter([row])
    result = await get_events_for_npc(session, "npc1")
    assert len(result) == 1
    assert result[0]["event"]["id"] == "evt1"


@pytest.mark.asyncio
async def test_get_events_for_npc_empty() -> None:
    """No-result path: empty record set returns empty list."""
    session = _mock_session_iter([])
    result = await get_events_for_npc(session, "npc1")
    assert result == []


@pytest.mark.asyncio
async def test_get_events_for_npc_returns_firsthand_and_other_accounts() -> None:
    """Happy path: firsthand flag and other_accounts list are passed through."""
    other = [{"told_by": "Alice", "account": "Alice's version"}]
    row = {
        "event": {"id": "evt2", "summary": "A fire"},
        "knowledge_state": "knows",
        "distorted_summary": None,
        "firsthand": True,
        "other_accounts": other,
    }
    session = _mock_session_iter([row])
    result = await get_events_for_npc(session, "npc1")
    assert result[0]["firsthand"] is True
    assert result[0]["other_accounts"] == other


@pytest.mark.asyncio
async def test_get_events_for_npc_listener_has_firsthand_false() -> None:
    """A listener row (firsthand=False) passes that value through unchanged."""
    row = {
        "event": {"id": "evt3", "summary": "A rumour"},
        "knowledge_state": "rumor",
        "distorted_summary": "garbled",
        "firsthand": False,
        "other_accounts": [],
    }
    session = _mock_session_iter([row])
    result = await get_events_for_npc(session, "npc1")
    assert result[0]["firsthand"] is False


# ---------------------------------------------------------------------------
# get_location_context
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_location_context_returns_data() -> None:
    """Happy path: location and present NPCs are returned."""
    session = _mock_session({"location": {"id": "market"}, "present_npcs": [{"id": "npc1"}]})
    result = await get_location_context(session, "market")
    assert result["location"]["id"] == "market"
    assert len(result["present_npcs"]) == 1


@pytest.mark.asyncio
async def test_get_location_context_no_result() -> None:
    """No-result path: unknown location returns empty structure."""
    session = _mock_session(None)
    result = await get_location_context(session, "unknown")
    assert result["location"] is None
    assert result["present_npcs"] == []


# ---------------------------------------------------------------------------
# get_npc_location_id
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_npc_location_id_returns_id() -> None:
    """Happy path: location id string is returned."""
    session = _mock_session({"location_id": "tavern"})
    result = await get_npc_location_id(session, "npc1")
    assert result == "tavern"


@pytest.mark.asyncio
async def test_get_npc_location_id_no_result() -> None:
    """No-result path: NPC without LOCATED_AT edge returns None."""
    session = _mock_session(None)
    result = await get_npc_location_id(session, "npc1")
    assert result is None


# ---------------------------------------------------------------------------
# get_known_event_ids_for_npc
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_known_event_ids_returns_set() -> None:
    """Happy path: event ids are collected into a set."""
    session = _mock_session_iter([{"id": "evt1"}, {"id": "evt2"}])
    result = await get_known_event_ids_for_npc(session, "npc1")
    assert result == {"evt1", "evt2"}


@pytest.mark.asyncio
async def test_get_known_event_ids_empty() -> None:
    """No-result path: NPC with no known events returns empty set."""
    session = _mock_session_iter([])
    result = await get_known_event_ids_for_npc(session, "npc1")
    assert result == set()


# ---------------------------------------------------------------------------
# get_npc_player_edge
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_npc_player_edge_returns_dict() -> None:
    """Happy path: relation properties dict is returned."""
    session = _mock_session({"relation": {"trust": 0.5, "familiarity": 0.3}})
    result = await get_npc_player_edge(session, "npc1", "player1")
    assert result is not None
    assert result["trust"] == 0.5


@pytest.mark.asyncio
async def test_get_npc_player_edge_no_result() -> None:
    """No-result path: missing edge returns None."""
    session = _mock_session(None)
    result = await get_npc_player_edge(session, "npc1", "player1")
    assert result is None


# ---------------------------------------------------------------------------
# get_npc_archetype
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_npc_archetype_returns_string() -> None:
    """Happy path: archetype string is returned."""
    session = _mock_session({"archetype": "merchant"})
    result = await get_npc_archetype(session, "npc1")
    assert result == "merchant"


@pytest.mark.asyncio
async def test_get_npc_archetype_no_result() -> None:
    """No-result path: missing NPC returns None."""
    session = _mock_session(None)
    result = await get_npc_archetype(session, "unknown")
    assert result is None


# ---------------------------------------------------------------------------
# get_npc_voice_descriptor
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_npc_voice_descriptor_returns_string() -> None:
    """Happy path: voice_descriptor string is returned."""
    session = _mock_session({"voice_descriptor": "gruff and low"})
    result = await get_npc_voice_descriptor(session, "npc1")
    assert result == "gruff and low"


@pytest.mark.asyncio
async def test_get_npc_voice_descriptor_no_result() -> None:
    """No-result path: missing NPC returns None."""
    session = _mock_session(None)
    result = await get_npc_voice_descriptor(session, "unknown")
    assert result is None
