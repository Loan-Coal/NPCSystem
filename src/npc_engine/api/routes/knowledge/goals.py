"""
Module: goals
Layer: api
Purpose: Admin HTTP routes for seeding Goal nodes on characters.
Does NOT: perform authentication or validate auth scopes directly.
Dependencies: graph.goal_service, api.dependencies.get_db_session
Dependencies injected: AsyncSession (via FastAPI Depends).
Used by: npc_engine.main (registered at admin_prefix)
"""

from __future__ import annotations

from typing import Any

from neo4j import AsyncSession
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from npc_engine.api.dependencies import get_db_session
from npc_engine.api.helpers import OkEnvelope, ok_response
from npc_engine.graph.needs_goals.goal_service import create_goal
from npc_engine.world.time_utils import TimePoint

# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------


class CreateGoalRequest(BaseModel):
    """Request body for seeding a goal on a character."""

    description: str = Field(..., min_length=1, max_length=512)
    urgency: int = Field(..., ge=0, le=100)
    target_id: str | None = Field(default=None)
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

    model_config = ConfigDict(frozen=True)


# ---------------------------------------------------------------------------
# Router
# ---------------------------------------------------------------------------

router = APIRouter(prefix="/goals", tags=["goals"])


@router.post("/{character_id}", response_model=OkEnvelope[dict[str, Any]])
async def seed_goal(
    character_id: str,
    body: CreateGoalRequest,
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Seed a new goal on a character.

    Args:
        character_id: ID of the character to attach the goal to.
        body: Goal description, urgency, optional target_id, and game-time.

    Returns:
        Envelope with the new goal_id.
    """
    gt = body.game_time
    game_time = TimePoint(
        year=int(gt.get("year", 1)),
        season=str(gt.get("season", "spring")),
        day=int(gt.get("day", 1)),
        time_of_day=str(gt.get("time_of_day", "morning")),
    )
    goal_id = await create_goal(
        session,
        character_id=character_id,
        description=body.description,
        urgency=body.urgency,
        game_time=game_time,
        target_id=body.target_id,
        node_id=body.id,
    )
    return ok_response({"goal_id": goal_id})


