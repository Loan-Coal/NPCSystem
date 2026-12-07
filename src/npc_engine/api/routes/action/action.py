"""
Layer: api
Purpose: POST /v1/action route — dispatches player actions through ActionService.
Does NOT: execute graph I/O, hold sessions, or contain prompt strings.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from npc_engine.api.dependencies_engines.action import get_action_service
from npc_engine.api.helpers.route_helpers import OkEnvelope, ok_response
from npc_engine.engines.action.action_service import ActionService
from npc_engine.engines.action.models import ActionRequest


router = APIRouter()


@router.post("/action", response_model=OkEnvelope[dict[str, Any]])
async def post_action(
    body: ActionRequest,
    service: ActionService = Depends(get_action_service),
) -> dict[str, Any]:
    """Dispatch a player action through the idempotent ActionService.

    Args:
        body: Validated action request with action_id, player_id, and action payload.
        service: Injected ActionService singleton.

    Returns:
        OkEnvelope wrapping the ActionResult.
    """
    result = await service.execute(body)
    return ok_response(result.model_dump())
