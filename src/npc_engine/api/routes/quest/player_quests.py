"""
Layer: api
Purpose: GET /v1/player/{player_id}/quests, the player's quest log (T45.12).
Does NOT: hold a Neo4j session.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from npc_engine.api.dependencies_infra import get_graph_db
from npc_engine.api.helpers import OkEnvelope, ok_response
from npc_engine.engines.quest.models import QuestStateRecord
from npc_engine.engines.quest.quest_view import QuestView, quest_view_from_state
from npc_engine.graph.repositories.quest_repository import Neo4jQuestLifecycleRepository

router = APIRouter(prefix="/player")

_MAX_QUESTS = 100


def get_player_quest_repo() -> Neo4jQuestLifecycleRepository:
    """Return the quest repository used to list a player's quest states."""
    return Neo4jQuestLifecycleRepository(get_graph_db())


@router.get("/{player_id}/quests", response_model=OkEnvelope[list[QuestView]])
async def list_player_quests(
    player_id: str,
    repo: Neo4jQuestLifecycleRepository = Depends(get_player_quest_repo),
) -> dict[str, Any]:
    """Return every quest state of the player as QuestViews, newest first."""
    states = await repo.list_player_quest_states(player_id=player_id, limit=_MAX_QUESTS)
    views = [quest_view_from_state(QuestStateRecord.model_validate(s)) for s in states]
    return ok_response([v.model_dump(mode="json") for v in views])
