"""
Layer: retrieval
Purpose: One-shot graph-read warm-up for the Neo4j dialogue context adapter.
Does NOT: write to the graph, call LLMs, or modify application state.
"""

from __future__ import annotations

import logging
import time

from npc_engine.retrieval.dialogue_context.dialogue_context_adapter import Neo4jDialogueContextAdapter

_logger = logging.getLogger(__name__)


async def warm_up_context(context: Neo4jDialogueContextAdapter, npc_ids: list[str]) -> None:
    """Execute one graph-read to prime Neo4j's query plan cache.

    Fails soft: any exception is logged as a warning and swallowed so a failure
    never blocks boot.

    Args:
        context: Configured dialogue context adapter to warm up.
        npc_ids: Roster of NPC IDs; returns immediately when empty.
    """
    if not npc_ids:
        return
    start = time.monotonic()
    try:
        await context.build_context(
            npc_id=npc_ids[0],
            player_message="warm-up",
            player_id="warm-up",
            session_turns=[],
            emotion_state=None,
            session_id=None,
            skip_rag=False,
            explicit_node_ids=frozenset(),
            context_cache=None,
        )
        duration_ms = (time.monotonic() - start) * 1000
        _logger.info("context.warmup_complete duration_ms=%.0f", duration_ms)
    except Exception:
        _logger.warning("context.warmup_failed — continuing without pre-warmed graph queries")
