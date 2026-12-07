"""
Layer: retrieval
Purpose: Unit tests for warm_up_context — one build, no NPCs, adapter raises.
Does NOT: open real Neo4j sessions or import any engine-layer code.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from npc_engine.retrieval.dialogue_context.context_warmup import warm_up_context


def _make_context(*, raises: Exception | None = None) -> MagicMock:
    """Return a mock Neo4jDialogueContextAdapter with a configured build_context."""
    ctx = MagicMock()
    if raises is not None:
        ctx.build_context = AsyncMock(side_effect=raises)
    else:
        ctx.build_context = AsyncMock(return_value=("{}", [], None))
    return ctx


@pytest.mark.asyncio
async def test_warm_up_calls_build_context_with_first_npc() -> None:
    """warm_up_context calls build_context once using npc_ids[0] and fixed warm-up args."""
    context = _make_context()

    await warm_up_context(context, ["npc_marcus"])

    context.build_context.assert_called_once_with(
        npc_id="npc_marcus",
        player_message="warm-up",
        player_id="warm-up",
        session_turns=[],
        emotion_state=None,
        session_id=None,
        skip_rag=False,
        explicit_node_ids=frozenset(),
        context_cache=None,
    )


@pytest.mark.asyncio
async def test_warm_up_returns_immediately_when_no_npcs() -> None:
    """warm_up_context skips build_context when npc_ids is empty."""
    context = _make_context()

    await warm_up_context(context, [])

    context.build_context.assert_not_called()


@pytest.mark.asyncio
async def test_warm_up_swallows_adapter_exception() -> None:
    """warm_up_context catches any exception from build_context and does not re-raise."""
    context = _make_context(raises=RuntimeError("neo4j unreachable"))

    await warm_up_context(context, ["npc_elara"])

    context.build_context.assert_called_once()
