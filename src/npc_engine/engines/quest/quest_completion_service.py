"""
Layer: engines
Purpose: Complete a quest for a player: resolve the choice, pay in one transaction, offer the next quests.
Does NOT: call the LLM or hold a Neo4j session.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from npc_engine.engines.quest.models import (
    QuestChoice,
    QuestStateRecord,
    QuestStatus,
    QuestTransitionMeta,
)
from npc_engine.engines.quest.quest_chain_resolver import QuestChainResolver
from npc_engine.engines.quest.quest_engine_helpers import build_lifecycle_event
from npc_engine.graph.quest.quest_completion_writer import QuestCompletionWrite, QuestItemGrant
from npc_engine.graph.quest.quest_objective_queries import ObjectiveCheck
from npc_engine.graph.repositories.quest_completion_repository import Neo4jQuestCompletionRepository
from npc_engine.graph.repositories.quest_repository import Neo4jQuestLifecycleRepository
from npc_engine.scheduler.game_clock import GameClock
from npc_engine.type_registry.contracts import TypeRegistry
from npc_engine.utils.errors import QuestTransitionError


class QuestCompletionResult(BaseModel):
    """The completed quest state and the quest ids offered next."""

    model_config = ConfigDict(frozen=True)

    state: QuestStateRecord
    next_quest_ids: list[str]


def _resolve_choice(state: QuestStateRecord, choice_id: str | None) -> QuestChoice | None:
    """Pick the chosen choice, or raise the DEC-384 choice error."""
    if not state.choices:
        if choice_id is not None:
            raise QuestTransitionError(code="QUEST_CHOICE_UNKNOWN", detail=f"Quest {state.quest_id} has no choices")
        return None
    if choice_id is None:
        raise QuestTransitionError(code="QUEST_CHOICE_REQUIRED", detail=f"Quest {state.quest_id} requires a choice")
    for choice in state.choices:
        if choice.choice_id == choice_id:
            return choice
    raise QuestTransitionError(code="QUEST_CHOICE_UNKNOWN", detail=f"Unknown choice {choice_id}")


def _build_write(state: QuestStateRecord, choice: QuestChoice | None) -> QuestCompletionWrite:
    """Build the completion write; a choice's non-null fields override the quest's."""
    currency = state.currency_reward.amount if state.currency_reward else 0
    deliver_to, source = state.deliver_to_id, state.reward_source_id
    faction, delta = None, 0
    if choice is not None:
        deliver_to = choice.deliver_to_id or deliver_to
        source = choice.reward_source_id or source
        currency = choice.currency_reward if choice.currency_reward is not None else currency
        faction, delta = choice.faction_id, choice.reputation_delta
    return QuestCompletionWrite(
        quest_id=state.quest_id,
        player_id=state.player_id,
        objectives=tuple(
            ObjectiveCheck(objective_id=o.objective_id, objective_type=o.objective_type, target_id=o.target_id or "")
            for o in state.objectives
        ),
        deliver_to_id=deliver_to,
        item_rewards=tuple(QuestItemGrant(item_id=g.item_id, quantity=g.quantity) for g in state.item_rewards),
        currency_amount=currency,
        reward_source_id=source,
        faction_id=faction,
        reputation_delta=delta,
        chosen_choice_id=choice.choice_id if choice else None,
    )


class QuestCompletionService:
    """Orchestrates quest completion (DEC-384)."""

    def __init__(
        self,
        *,
        quest_repo: Neo4jQuestLifecycleRepository,
        completion_repo: Neo4jQuestCompletionRepository,
        chain_resolver: QuestChainResolver,
        registry: TypeRegistry,
        clock: GameClock,
    ) -> None:
        """Store the injected collaborators."""
        self._quest_repo = quest_repo
        self._completion_repo = completion_repo
        self._chain_resolver = chain_resolver
        self._registry = registry
        self._clock = clock

    async def complete(
        self, *, quest_id: str, player_id: str, choice_id: str | None, meta: QuestTransitionMeta
    ) -> QuestCompletionResult:
        """Complete the quest and offer the next ones."""
        payload = await self._quest_repo.get_quest_state(quest_id=quest_id, player_id=player_id)
        if payload is None:
            raise QuestTransitionError(code="QUEST_NOT_FOUND", detail=f"No quest state {quest_id}")
        state = QuestStateRecord.model_validate(payload)
        if state.status == QuestStatus.COMPLETED:
            if choice_id is not None and choice_id != state.chosen_choice_id:
                raise QuestTransitionError(
                    code="QUEST_CHOICE_FINAL", detail="The quest is already completed with another choice"
                )
            chosen = state.chosen_choice_id
        else:
            chosen = await self._pay(state, choice_id, meta)
        next_ids = await self._chain_resolver.offer_next(quest_id=quest_id, player_id=player_id, choice_id=chosen)
        final = await self._quest_repo.get_quest_state(quest_id=quest_id, player_id=player_id)
        return QuestCompletionResult(state=QuestStateRecord.model_validate(final), next_quest_ids=next_ids)

    async def _pay(self, state: QuestStateRecord, choice_id: str | None, meta: QuestTransitionMeta) -> str | None:
        """Write the completion and return the choice that is now stored."""
        choice = _resolve_choice(state, choice_id)
        event = build_lifecycle_event(
            registry=self._registry,
            quest_id=state.quest_id,
            player_id=state.player_id,
            event_type="quest_completed",
            summary=f"Quest {state.quest_id} completed",
            meta=meta,
            tick_id=self._clock.current_tick,
        )
        outcome = await self._completion_repo.complete(_build_write(state, choice), event)
        if not outcome.already_completed:
            return choice_id
        if choice_id is not None and outcome.chosen_choice_id != choice_id:
            raise QuestTransitionError(
                code="QUEST_CHOICE_FINAL", detail="The quest is already completed with another choice"
            )
        return outcome.chosen_choice_id
