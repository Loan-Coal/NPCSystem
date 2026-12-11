"""
Layer: engines
Purpose: Unit tests for the report_event handler: event fields, line-break folding, moderation, witness passthrough.
Does NOT: perform Neo4j I/O; the repository is mocked.
"""

from __future__ import annotations

from datetime import datetime
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest

from npc_engine.api.dependencies import get_type_registry
from npc_engine.engines.action.models import ActionResult, ReportEventAction
from npc_engine.engines.action.report_event_handler import ReportEventHandler
from npc_engine.graph.repositories.reported_event_repository import Neo4jReportedEventRepository
from npc_engine.utils.errors import ContentRatingViolationError, NodeNotFoundError

_ACTION_ID = UUID("44444444-4444-4444-8444-444444444444")
_PLAYER_ID = "player-report-1"


def _repo() -> MagicMock:
    repo = MagicMock(spec=Neo4jReportedEventRepository)
    repo.report_event = AsyncMock(return_value=f"action:{_ACTION_ID}")
    return repo


def _clock(tick: int = 12) -> MagicMock:
    clock = MagicMock()
    clock.current_tick = tick
    return clock


def _handler(repo: MagicMock | None = None, moderation: MagicMock | None = None) -> ReportEventHandler:
    return ReportEventHandler(
        repository=repo or _repo(),
        clock=_clock(),
        registry=get_type_registry(),
        moderation=moderation or MagicMock(),
    )


def _action(**overrides: object) -> ReportEventAction:
    fields: dict[str, object] = {
        "location_id": "loc-1",
        "summary": "The bridge collapsed.",
        "event_type": "disaster",
        "severity": 70,
    }
    fields.update(overrides)
    return ReportEventAction(**fields)


def _event(repo: MagicMock):
    return repo.report_event.await_args.kwargs["event"]


@pytest.mark.asyncio
async def test_builds_event_with_spec_fields() -> None:
    """The repository gets an action-produced, public, non-canonical event at the clock tick."""
    repo = _repo()
    await _handler(repo).handle(_ACTION_ID, _PLAYER_ID, _action())

    kwargs = repo.report_event.await_args.kwargs
    event = kwargs["event"]
    assert event.id == f"action:{_ACTION_ID}"
    assert event.src_character_id == _PLAYER_ID
    assert event.tick_id == 12
    assert event.location_id == "loc-1"
    assert event.event_type == "disaster"
    assert event.severity == 70
    assert event.summary == "The bridge collapsed."
    assert event.is_public is True
    assert event.is_canonical is False
    assert event.producer == "action"
    assert event.origin_engine == "action"
    assert datetime.fromisoformat(event.occurred_at).tzinfo is not None
    assert datetime.fromisoformat(event.last_graph_updated_at).tzinfo is not None
    assert kwargs["player_id"] == _PLAYER_ID
    assert kwargs["tick_id"] == 12


@pytest.mark.asyncio
async def test_returns_event_id() -> None:
    """The result carries type report_event and the repository's event id."""
    result = await _handler().handle(_ACTION_ID, _PLAYER_ID, _action())

    assert isinstance(result, ActionResult)
    assert result.action_id == _ACTION_ID
    assert result.type == "report_event"
    assert result.event_id == f"action:{_ACTION_ID}"


@pytest.mark.asyncio
async def test_summary_line_breaks_become_one_space() -> None:
    """Each line break in the summary is replaced with one space."""
    repo = _repo()
    await _handler(repo).handle(_ACTION_ID, _PLAYER_ID, _action(summary="Line one\nLine two\r\nLine three\rend"))

    assert _event(repo).summary == "Line one Line two Line three end"
    assert "\n" not in _event(repo).summary
    assert "\r" not in _event(repo).summary


@pytest.mark.asyncio
async def test_moderation_checks_summary_and_rejection_stops_the_write() -> None:
    """A rating violation propagates and nothing is stored."""
    repo = _repo()
    moderation = MagicMock()
    moderation.check = MagicMock(side_effect=ContentRatingViolationError(player_id=_PLAYER_ID, rating="everyone"))

    with pytest.raises(ContentRatingViolationError):
        await _handler(repo, moderation).handle(_ACTION_ID, _PLAYER_ID, _action(summary="bad words"))

    moderation.check.assert_called_once_with("bad words", _PLAYER_ID)
    repo.report_event.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("witness_ids", [None, [], ["npc-a", "npc-b"]])
async def test_witness_ids_pass_through_unchanged(witness_ids: list[str] | None) -> None:
    """None, an empty list and a list reach the repository as given."""
    repo = _repo()
    await _handler(repo).handle(_ACTION_ID, _PLAYER_ID, _action(witness_ids=witness_ids))

    assert repo.report_event.await_args.kwargs["witness_ids"] == witness_ids


@pytest.mark.asyncio
async def test_repository_errors_propagate() -> None:
    """An unknown location or witness error reaches ActionService unchanged."""
    repo = _repo()
    repo.report_event = AsyncMock(side_effect=NodeNotFoundError(node_type="Location", node_id="loc-1"))

    with pytest.raises(NodeNotFoundError):
        await _handler(repo).handle(_ACTION_ID, _PLAYER_ID, _action())
