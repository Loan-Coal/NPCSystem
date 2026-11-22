"""
Module: quest
Layer: api
Purpose: v1 quest offer and choice-based branching route handlers (EXP-218).
Does NOT: execute direct Cypher writes in route handlers or hold a Neo4j session (DEC-122).
Dependencies: fastapi, npc_engine.api.dependencies_engines, npc_engine.api.helpers,
              npc_engine.api.schemas, npc_engine.config,
              npc_engine.engines.quest.models, npc_engine.engines.quest.quest_chain_resolver,
              npc_engine.engines.quest.quest_offer_service, npc_engine.utils.errors
Dependencies injected: QuestChainResolver, QuestOfferService, Settings (via FastAPI Depends).
Used by: api.router
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from npc_engine.api.dependencies_engines import (
    get_quest_chain_resolver,
    get_quest_offer_service,
)
from npc_engine.api.helpers import (
    build_transition_meta,
    quest_error_to_http,
    to_objective_inputs,
)
from npc_engine.api.helpers import OkEnvelope, ok_response
from npc_engine.api.schemas import (
    QuestChooseRequest,
    QuestChooseResponse,
    QuestOfferRequest,
)
from npc_engine.config import Settings, get_settings
from npc_engine.engines.quest.models import QuestRewardCurrency, QuestRewardItem
from npc_engine.engines.quest.quest_chain_resolver import QuestChainResolver
from npc_engine.engines.quest.quest_offer_service import QuestOfferService
from npc_engine.utils.errors import QuestTransitionError


router = APIRouter(prefix="/quest")


@router.post("/offer", response_model=OkEnvelope[dict[str, Any]])
async def offer_quest(
    body: QuestOfferRequest,
    http_request: Request,
    offer_service: QuestOfferService = Depends(get_quest_offer_service),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Offer a quest and create the initial offered lifecycle state."""
    try:
        meta = build_transition_meta(
            request=http_request,
            settings=settings,
            actor_id=body.player_id,
            reason="quest_offer",
        )
        state = await offer_service.offer_quest(
            quest_id=body.quest_id,
            player_id=body.player_id,
            title=body.title,
            objectives=to_objective_inputs(body.objectives),
            item_rewards=[QuestRewardItem(item_id=item.item_id, quantity=item.quantity) for item in body.item_rewards],
            currency_reward=(
                QuestRewardCurrency(amount=body.currency_reward.amount)
                if body.currency_reward is not None
                else None
            ),
            meta=meta,
            reward_source_id=body.reward_source_id,
        )
    except QuestTransitionError as error:
        raise quest_error_to_http(error) from error
    return ok_response({"quest_state": state})


@router.post("/{quest_id}/choose", response_model=OkEnvelope[QuestChooseResponse])
async def choose_quest_branch(
    quest_id: str,
    body: QuestChooseRequest,
    resolver: QuestChainResolver = Depends(get_quest_chain_resolver),
) -> dict[str, Any]:
    """Select the quest branch that matches the player's choice.

    Finds the UNLOCKS edge whose ``on_choice_id`` equals ``body.choice_id`` and
    offers the successor quest to the player. If no matching edge exists (including
    all-null ``on_choice_id`` edges), ``next_quest_id`` is ``null`` and no quest is
    offered — preserving auto-unlock back-compat.

    Args:
        quest_id: Source quest node ID (from URL path).
        body: Validated request body containing ``player_id`` and ``choice_id``.
        resolver: Injected QuestChainResolver (singleton from composition root).

    Returns:
        OkEnvelope with QuestChooseResponse payload.
    """
    next_quest_id = await resolver.choose(
        quest_id=quest_id,
        player_id=body.player_id,
        choice_id=body.choice_id,
    )
    return ok_response(
        QuestChooseResponse(
            quest_id=quest_id,
            player_id=body.player_id,
            next_quest_id=next_quest_id,
        ).model_dump()
    )
