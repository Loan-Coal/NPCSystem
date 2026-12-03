"""
Module: memories
Layer: api
Purpose: Admin HTTP routes for creating and consolidating Memory nodes on characters.
Does NOT: perform authentication or validate auth scopes directly.
Dependencies: graph.memory_service, engines.memory_consolidation, api.dependencies.get_db_session
Dependencies injected: AsyncSession (via FastAPI Depends).
Used by: npc_engine.main (registered at admin_prefix)
"""

from __future__ import annotations

from typing import Any

from neo4j import AsyncSession
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from npc_engine.api.dependencies import get_db_session
from npc_engine.api.dependencies_advanced import get_memory_consolidation_engine
from npc_engine.api.helpers import OkEnvelope, ok_response
from npc_engine.engines.memory_consolidation.memory_consolidation_engine import (
    ConsolidationStatus,
    MemoryConsolidationEngine,
)
from npc_engine.graph.memory.memory_service import create_memory
from npc_engine.world.time_utils import TimePoint

# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------


class CreateMemoryRequest(BaseModel):
    """Request body for creating a memory on a character."""

    content: str = Field(..., min_length=1, max_length=1024)
    vividness: int = Field(..., ge=0, le=100)
    emotional_charge: int = Field(..., ge=-100, le=100)
    game_time: dict[str, Any] = Field(
        default_factory=lambda: {"year": 1, "season": "spring", "day": 1, "time_of_day": "morning"}
    )
    id: str | None = Field(
        default=None,
        description=(
            "Caller-supplied stable ID. When provided the node is merged (idempotent). "
            "When omitted a UUID is auto-generated."
        ),
    )
    occurred_at_game_time: dict[str, Any] | None = Field(
        default=None,
        description=(
            "When the remembered event actually happened (distinct from game_time, the "
            "record time). When omitted it defaults to game_time (S26.3, DEC-094)."
        ),
    )
    is_historical: bool = Field(
        default=False,
        description="True when the memory is of a prior era / long-past event.",
    )

    model_config = ConfigDict(frozen=True)


class ConsolidateRequest(BaseModel):
    """Request body for triggering memory consolidation from a dialogue session."""

    player_id: str = Field(..., min_length=1)
    game_time: dict[str, Any] = Field(
        default_factory=lambda: {"year": 1, "season": "spring", "day": 1, "time_of_day": "morning"}
    )
    turn_threshold: int | None = Field(default=None, ge=1)

    model_config = ConfigDict(frozen=True)


# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------


class ConsolidatePayload(BaseModel):
    """Typed payload for POST /memories/consolidate/{npc_id} (SEV-16).

    ``memory_id`` is null when consolidation did not produce a node.
    ``status`` distinguishes the reason: 'created', 'threshold_not_met', or 'llm_failed'.
    """

    memory_id: str | None = None
    status: ConsolidationStatus

    model_config = ConfigDict(frozen=True)


# ---------------------------------------------------------------------------
# Router
# ---------------------------------------------------------------------------

router = APIRouter(prefix="/memories", tags=["memories"])


@router.post("/{character_id}", response_model=OkEnvelope[dict[str, Any]])
async def seed_memory(
    character_id: str,
    body: CreateMemoryRequest,
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Create a Memory node and link it to a character.

    Args:
        character_id: ID of the character forming the memory.
        body: Memory content, vividness, emotional_charge, and optional game-time.

    Returns:
        Envelope with the new memory_id.
    """
    game_time = _time_point_from_dict(body.game_time)
    occurred = _time_point_from_dict(body.occurred_at_game_time) if body.occurred_at_game_time else None
    memory_id = await create_memory(
        session,
        character_id=character_id,
        content=body.content,
        vividness=body.vividness,
        emotional_charge=body.emotional_charge,
        game_time=game_time,
        node_id=body.id,
        occurred_at_game_time=occurred,
        is_historical=body.is_historical,
    )
    return ok_response({"memory_id": memory_id})


def _time_point_from_dict(gt: dict[str, Any]) -> TimePoint:
    """Build a TimePoint from a partial game-time dict with safe defaults."""
    return TimePoint(
        year=int(gt.get("year", 1)),
        season=str(gt.get("season", "spring")),
        day=int(gt.get("day", 1)),
        time_of_day=str(gt.get("time_of_day", "morning")),
    )



@router.post("/consolidate/{npc_id}", response_model=OkEnvelope[ConsolidatePayload])
async def consolidate_memories(
    npc_id: str,
    body: ConsolidateRequest,
    engine: MemoryConsolidationEngine = Depends(get_memory_consolidation_engine),
) -> dict[str, Any]:
    """Consolidate recent dialogue turns into a memory via the MemoryConsolidationEngine.

    Reads recent turns from the shared session store for the given npc_id + player_id
    session. If the turn count meets the threshold a new Memory node is created.

    Args:
        npc_id: ID of the NPC whose dialogue session should be consolidated.
        body: player_id, game_time, and optional turn_threshold (None uses
            CONSOLIDATION_TURN_THRESHOLD via the engine).
        engine: MemoryConsolidationEngine singleton (injected).

    Returns:
        Envelope with memory_id (null unless created) and the consolidation status.
    """
    gt = body.game_time
    game_time = TimePoint(
        year=int(gt.get("year", 1)),
        season=str(gt.get("season", "spring")),
        day=int(gt.get("day", 1)),
        time_of_day=str(gt.get("time_of_day", "morning")),
    )
    result = await engine.consolidate(
        npc_id=npc_id,
        game_time=game_time,
        turn_threshold=body.turn_threshold,
    )
    return ok_response(
        ConsolidatePayload(memory_id=result.memory_id, status=result.status).model_dump()
    )
