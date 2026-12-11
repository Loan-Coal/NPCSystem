"""
Layer: graph
Purpose: Complete a quest in one transaction (DEC-384).
Does NOT: call LLMs or open transactions.
"""
from __future__ import annotations

from typing import Any

from neo4j import AsyncTransaction
from pydantic import BaseModel, ConfigDict

from npc_engine.config import Settings
from npc_engine.graph.economy.currency_writer import execute_currency_transfer_in_tx
from npc_engine.graph.economy.item_writer import execute_item_transfer_in_tx
from npc_engine.graph.event.event_writer import upsert_quest_lifecycle_event
from npc_engine.graph.quest.quest_objective_queries import ObjectiveCheck, find_unmet_objectives
from npc_engine.graph.quest.quest_writer import update_quest_node_status
from npc_engine.graph.reputation.reputation_writer import adjust_reputation
from npc_engine.utils.errors import QuestTransitionError


class QuestItemGrant(BaseModel):
    """One item reward: item id and quantity."""

    model_config = ConfigDict(frozen=True)

    item_id: str
    quantity: int


class QuestCompletionWrite(BaseModel):
    """Everything one quest completion needs."""

    model_config = ConfigDict(frozen=True)

    quest_id: str
    player_id: str
    objectives: tuple[ObjectiveCheck, ...]
    deliver_to_id: str | None
    item_rewards: tuple[QuestItemGrant, ...]
    currency_amount: int
    reward_source_id: str
    faction_id: str | None
    reputation_delta: int
    chosen_choice_id: str | None


class QuestCompletionOutcome(BaseModel):
    """Result of one completion call."""

    model_config = ConfigDict(frozen=True)

    already_completed: bool
    chosen_choice_id: str | None


_LOCK_READ = """
MATCH (s:QuestState {id: $state_id})
SET s.updated_at = datetime()
RETURN s.status AS status, s.chosen_choice_id AS chosen_choice_id
"""

_MARK_COMPLETED = """
MATCH (s:QuestState {id: $state_id})
SET s.status = 'completed', s.rewards_applied = true,
    s.chosen_choice_id = $chosen_choice_id, s.updated_at = datetime()
"""


async def _transfer_items_and_currency(tx: AsyncTransaction, settings: Settings, write: QuestCompletionWrite) -> None:
    """Run the delivery, item reward and currency reward transfers (steps 3 and 4)."""
    key = f"quest:{write.quest_id}:{write.player_id}"
    if write.deliver_to_id is not None:
        for obj in write.objectives:
            if obj.objective_type != "deliver":
                continue
            await execute_item_transfer_in_tx(
                tx, source_id=write.player_id, destination_id=write.deliver_to_id, item_id=obj.target_id,
                quantity=1, reason=f"quest delivery {write.quest_id}", request_id=f"{key}:{obj.objective_id}",
                idempotency_key=f"{key}:{obj.objective_id}", transfer_kind="quest_delivery",
            )
    for grant in write.item_rewards:
        await execute_item_transfer_in_tx(
            tx, source_id=write.reward_source_id, destination_id=write.player_id, item_id=grant.item_id,
            quantity=grant.quantity, reason=f"quest reward {write.quest_id}", request_id=f"{key}:{grant.item_id}",
            idempotency_key=f"{key}:{grant.item_id}", transfer_kind="quest_reward",
        )
    if write.currency_amount > 0:
        await execute_currency_transfer_in_tx(
            tx, settings=settings, source_id=write.reward_source_id, destination_id=write.player_id,
            amount=write.currency_amount, reason=f"quest reward {write.quest_id}", request_id=key,
            idempotency_key=key, session_scope=key, transfer_kind="quest_reward",
        )


async def complete_quest_in_tx(
    tx: AsyncTransaction, *, settings: Settings, write: QuestCompletionWrite, event_node: Any
) -> QuestCompletionOutcome:
    """Complete a quest inside an open transaction; any raise must roll the caller back."""
    state_id = f"{write.quest_id}:{write.player_id}"
    row = await (await tx.run(_LOCK_READ, state_id=state_id)).single()
    if row is None:
        raise QuestTransitionError(code="QUEST_NOT_FOUND", detail=f"No quest state {state_id}")
    if row["status"] == "completed":
        return QuestCompletionOutcome(already_completed=True, chosen_choice_id=row["chosen_choice_id"])
    if row["status"] not in ("accepted", "in_progress"):
        raise QuestTransitionError(
            code="QUEST_TRANSITION_INVALID", detail=f"Cannot complete a quest in status {row['status']}"
        )
    unmet = await find_unmet_objectives(
        tx, quest_id=write.quest_id, player_id=write.player_id, objectives=write.objectives
    )
    if unmet:
        raise QuestTransitionError(
            code="QUEST_OBJECTIVES_UNMET", detail="Objectives not met", unmet_objective_ids=tuple(unmet)
        )
    await _transfer_items_and_currency(tx, settings, write)
    if write.faction_id is not None:
        await adjust_reputation(
            tx, character_id=write.player_id, faction_id=write.faction_id, delta=write.reputation_delta
        )
    await tx.run(_MARK_COMPLETED, state_id=state_id, chosen_choice_id=write.chosen_choice_id)
    await update_quest_node_status(session=tx, quest_id=write.quest_id, status="completed")
    await upsert_quest_lifecycle_event(tx=tx, event=event_node)
    return QuestCompletionOutcome(already_completed=False, chosen_choice_id=write.chosen_choice_id)
