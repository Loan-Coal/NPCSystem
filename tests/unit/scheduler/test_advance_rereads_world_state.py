"""
test_advance_rereads_world_state.py - Guards the frozen-clock bug (L13-09, SEV-08).

A batched advance must re-read world state on every tick so engines observe
changing time_of_day, not a snapshot frozen from before the loop started.
Advancing N ticks must call get_world_state exactly N times; advancing zero
ticks must call it exactly once (post-loop fallback, D10-tick-007).

Does NOT: open Neo4j, call an LLM, or perform real graph I/O.
Dependencies injected: mock for get_world_state; AsyncMock session.
"""
from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from npc_engine.scheduler.engine_registry import EngineRegistry
from npc_engine.scheduler.game_clock import GameClock
from npc_engine.scheduler.tick_scheduler import TickScheduler
from npc_engine.world.world_state import WorldState


class _CapturingRoutineEngine:
    """RoutineTickEngine stub that records each time_of_day it is called with."""

    def __init__(self) -> None:
        self.seen_time_of_days: list[str] = []

    async def run_tick(self, *, time_of_day: str, tick_id: int) -> dict[str, Any]:
        self.seen_time_of_days.append(time_of_day)
        return {"moved": 1}


class _NoopIntervalHandler:
    """Minimal gossip/event stub — interval is set to 100 so it never fires."""

    async def run_tick(self, *, tick_id: int, **kwargs: Any) -> dict[str, Any]:
        return {}


def _make_scheduler(routine: _CapturingRoutineEngine | None = None) -> TickScheduler:
    """Return a minimal TickScheduler with large gossip/event intervals."""
    return TickScheduler(
        EngineRegistry(
            gossip_handler=_NoopIntervalHandler(),
            event_handler=_NoopIntervalHandler(),
            routine_engine=routine,
        ),
        GameClock(mode="game_driven"),
        100,
        100,
    )


@pytest.mark.asyncio
async def test_advance_n_ticks_calls_get_world_state_exactly_n_times() -> None:
    """Advancing N ticks must call get_world_state exactly N times (D10-tick-007).

    Failing today: _advance_ticks reads world_state once before the loop, so a
    3-tick advance makes 4 calls instead of 3.
    """
    scheduler = _make_scheduler()
    mock_ws = AsyncMock(return_value=WorldState())

    with patch("npc_engine.scheduler.tick_scheduler.get_world_state", new=mock_ws):
        await scheduler.advance(session=AsyncMock(), tick_delta=3, time_delta_seconds=3)

    assert mock_ws.call_count == 3, (
        f"Expected 3 get_world_state calls for a 3-tick advance, got {mock_ws.call_count}. "
        "Pre-loop read is an extra call that D10-tick-007 removes."
    )


@pytest.mark.asyncio
async def test_advance_zero_ticks_calls_get_world_state_exactly_once() -> None:
    """Zero-tick advance must call get_world_state once (post-loop fallback, D10-tick-007).

    Failing today: _advance_ticks reads world_state before the loop unconditionally,
    so the return value is covered — but only N+1 calls happen instead of N (for N>0).
    After the fix the pre-loop read is replaced by a post-loop fallback for empty range.
    """
    scheduler = _make_scheduler()
    mock_ws = AsyncMock(return_value=WorldState())

    with patch("npc_engine.scheduler.tick_scheduler.get_world_state", new=mock_ws):
        await scheduler.advance(session=AsyncMock(), tick_delta=0, time_delta_seconds=0)

    assert mock_ws.call_count == 1, (
        f"Expected 1 get_world_state call for a 0-tick advance, got {mock_ws.call_count}."
    )


@pytest.mark.asyncio
async def test_routine_engine_sees_changing_time_of_day_across_ticks() -> None:
    """2-tick advance across evening→night must deliver distinct time_of_day per tick.

    After the fix the pre-loop read is removed; each tick reads its own world state,
    so tick 1 sees 'evening' and tick 2 sees 'night'.
    """
    routine = _CapturingRoutineEngine()
    scheduler = _make_scheduler(routine)

    # One value per tick — no pre-loop read after D10-tick-007.
    world_states = [
        WorldState(time_of_day="evening"),  # tick 1 in-loop re-read
        WorldState(time_of_day="night"),    # tick 2 in-loop re-read
    ]

    with patch(
        "npc_engine.scheduler.tick_scheduler.get_world_state",
        new=AsyncMock(side_effect=world_states),
    ):
        await scheduler.advance(session=AsyncMock(), tick_delta=2, time_delta_seconds=2)

    assert routine.seen_time_of_days == ["evening", "night"], (
        f"got {routine.seen_time_of_days!r} — "
        "tick loop is still using a frozen world_state snapshot (L13-09)"
    )
