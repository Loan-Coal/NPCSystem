"""
Module: test_gossip_pair_selector_concurrency
Layer: tests/unit
Purpose: Verify that _build_goal_alignment_map issues both graph fetches concurrently
         (depth-3 refactor, T37.7).
Dependencies: npc_engine.engines.gossip.pair_selector
Used by: pytest
"""

from __future__ import annotations

import asyncio

import pytest
from unittest.mock import AsyncMock, MagicMock


@pytest.mark.asyncio
async def test_goal_alignment_fetches_overlap() -> None:
    """Both fetches for a single NPC must run concurrently inside _build_goal_alignment_map.

    Uses cross-wait asyncio.Events: each stub signals 'I started' and waits for the
    other's 'started' signal.  Serial execution deadlocks; concurrent execution completes.
    """
    from npc_engine.engines.gossip.pair_selector import _build_goal_alignment_map

    goal_started = asyncio.Event()
    known_started = asyncio.Event()

    repo = MagicMock()

    async def _fake_goal(character_id: str, *, k: int, status_filter: str) -> list[dict]:
        goal_started.set()
        await asyncio.wait_for(known_started.wait(), timeout=1.0)
        return [{"target_id": "some_target"}]

    async def _fake_known(character_id: str) -> set[str]:
        known_started.set()
        await asyncio.wait_for(goal_started.wait(), timeout=1.0)
        return {"some_target"}

    repo.get_goals_for_character = AsyncMock(side_effect=_fake_goal)
    repo.fetch_known_node_ids = AsyncMock(side_effect=_fake_known)

    rows = [{"a": {"id": "npc-1"}, "b": {"id": "npc-2"}}]
    unique_ids = {"npc-1", "npc-2"}

    result = await asyncio.wait_for(
        _build_goal_alignment_map(repo, unique_ids, rows),
        timeout=2.0,
    )
    assert isinstance(result, dict)
