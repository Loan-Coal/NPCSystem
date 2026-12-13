"""
Layer: engines
Purpose: Handlers for the accept_quest and complete_quest actions.
Does NOT: open sessions or write Cypher; the repository and quest services do.
"""

from __future__ import annotations

import hashlib
from uuid import UUID

from npc_engine.engines.action.models import AcceptQuestAction, ActionResult, CompleteQuestAction
from npc_engine.engines.quest.models import QuestStateRecord, QuestTransitionMeta
from npc_engine.engines.quest.quest_completion_service import QuestCompletionService
from npc_engine.engines.quest.quest_lifecycle_engine import QuestLifecycleEngine
from npc_engine.engines.quest.quest_view import quest_view_from_state
from npc_engine.graph.repositories.player_action_repository import Neo4jPlayerActionRepository


class QuestHandlers:
    """Handlers for accept_quest and complete_quest."""

    def __init__(
        self,
        repository: Neo4jPlayerActionRepository,
        lifecycle: QuestLifecycleEngine,
        completion: QuestCompletionService,
    ) -> None:
        """Store collaborators."""
        self._repository = repository
        self._lifecycle = lifecycle
        self._completion = completion

    async def accept(self, action_id: UUID, player_id: str, action: AcceptQuestAction) -> ActionResult:
        """Accept the quest for the player."""
        await self._repository.check_player(player_id=player_id)
        payload = await self._lifecycle.accept_quest(
            quest_id=action.quest_id, player_id=player_id, meta=_meta(action_id, player_id, action)
        )
        state = QuestStateRecord.model_validate(payload)
        return ActionResult(action_id=action_id, type="accept_quest", quest=quest_view_from_state(state))

    async def complete(self, action_id: UUID, player_id: str, action: CompleteQuestAction) -> ActionResult:
        """Complete the quest for the player."""
        result = await self._completion.complete(
            quest_id=action.quest_id,
            player_id=player_id,
            choice_id=action.choice_id,
            meta=_meta(action_id, player_id, action),
        )
        return ActionResult(
            action_id=action_id,
            type="complete_quest",
            quest=quest_view_from_state(result.state),
            next_quest_ids=result.next_quest_ids,
        )


def _meta(action_id: UUID, player_id: str, action: AcceptQuestAction | CompleteQuestAction) -> QuestTransitionMeta:
    """Build the DEC-383 transition metadata for an action."""
    return QuestTransitionMeta(
        request_id=str(action_id),
        actor_id=player_id,
        reason=action.type,
        idempotency_key=str(action_id),
        idempotency_request_hash=hashlib.sha256(action.model_dump_json().encode()).hexdigest(),
    )
