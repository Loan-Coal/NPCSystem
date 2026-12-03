"""
Module: dialogue
Layer: api
Purpose: REST endpoints for dialogue — full-turn response and pending intent delivery.
Does NOT: implement dialogue orchestration logic or intent scoring.
Dependencies: engines.dialogue.dialogue_handler, engines.dialogue.system_state_context,
              graph.intent_queue_reader, graph.intent_queue_writer, api.schemas
Dependencies injected: DialogueHandler, AsyncSession, Settings.
Used by: api.main (router registration)
"""
from __future__ import annotations

from typing import Any

from neo4j import AsyncSession
from fastapi import APIRouter, Depends, HTTPException

from npc_engine.api.dependencies import get_db_session, get_dialogue_handler, get_settings
from npc_engine.api.helpers.route_helpers import OkEnvelope, ok_response
from npc_engine.api.schemas import ConversationIntentResponse, DialogueRequest, DialogueResponse
from npc_engine.config import Settings
from npc_engine.engines.dialogue.dialogue_handler import DialogueHandler
from npc_engine.engines.dialogue.system_state_context import resolve_system_state
from npc_engine.graph.intent.intent_queue_reader import get_pending_intents as get_pending_intents_from_queue
from npc_engine.graph.intent.intent_queue_writer import mark_delivered as mark_intent_delivered
from npc_engine.utils.errors import NodeNotFoundError, RetrievalProfileNotFoundError
from npc_engine.utils.logging import get_logger

_logger = get_logger(__name__)

# HTTP status for a dialogue referencing a Character node that does not exist (ISSUE-118).
_CHARACTER_NOT_FOUND_STATUS: int = 422

# HTTP status for a request naming a retrieval profile nobody declared. 400, not 422:
# the value is well-formed, it just does not exist in this deployment's registry.
_RETRIEVAL_PROFILE_NOT_FOUND_STATUS: int = 400

router = APIRouter()


def _character_not_found(exc: NodeNotFoundError) -> HTTPException:
    """Map a missing Character node to 422, without echoing the internal node id.

    Redacted per L8-02: the id is logged server-side, never returned to the caller.
    """
    _logger.info("dialogue_character_not_found", extra={"node_id": exc.node_id})
    return HTTPException(
        status_code=_CHARACTER_NOT_FOUND_STATUS,
        detail={"code": "CHARACTER_NOT_FOUND", "message": "Character not found."},
    )


def _retrieval_profile_not_found(exc: RetrievalProfileNotFoundError) -> HTTPException:
    """Map an undeclared retrieval profile to 400, echoing the valid names.

    The available names ARE returned, unlike the redacted node id above: profile names are
    deployment configuration the caller is entitled to know, and an eval harness that gets
    a bare 400 cannot tell a typo from a missing config file.
    """
    _logger.info(
        "dialogue_retrieval_profile_not_found",
        extra={"requested": exc.requested, "available": exc.available},
    )
    return HTTPException(
        status_code=_RETRIEVAL_PROFILE_NOT_FOUND_STATUS,
        detail={
            "code": "RETRIEVAL_PROFILE_NOT_FOUND",
            "message": f"Unknown retrieval_profile {exc.requested!r}. Available: {exc.available}.",
        },
    )


@router.post("/dialogue", response_model=OkEnvelope[DialogueResponse])
async def dialogue(
    request: DialogueRequest,
    handler: DialogueHandler = Depends(get_dialogue_handler),
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Run one dialogue turn and return final structured response.

    Resolves live system state (trade availability, quest status) before calling
    the handler so the NPC's response is grounded in engine reality (ISSUE-071).
    """
    system_ctx = await resolve_system_state(
        session=session,
        npc_id=request.npc_id,
        player_id=request.player_id,
        settings=settings,
    )
    try:
        result = await handler.handle(request=request, system_state_context=system_ctx)
        return ok_response(result)
    except NodeNotFoundError as exc:
        raise _character_not_found(exc) from exc
    except RetrievalProfileNotFoundError as exc:
        raise _retrieval_profile_not_found(exc) from exc


@router.get("/dialogue/pending", response_model=OkEnvelope[list[ConversationIntentResponse]])
async def get_pending_intents(
    player_id: str,
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Fetch and consume pending NPC-initiated dialogue intents for a player.

    Returns intents ordered by score DESC. Each returned intent is immediately
    marked delivered — this endpoint is destructive; call it once per poll cycle.

    Args (query params):
        player_id: Character ID of the player to fetch intents for.

    Returns:
        OkEnvelope wrapping a list of ConversationIntentResponse (may be empty).
    """
    intents = await get_pending_intents_from_queue(session, player_id, settings=settings)
    responses: list[ConversationIntentResponse] = []
    for intent in intents:
        intent_id = f"{intent.npc_id}:{intent.player_id}:{intent.tick}:{intent.trigger_type}"
        await mark_intent_delivered(session, intent_id)
        responses.append(ConversationIntentResponse(
            intent_id=intent_id,
            npc_id=intent.npc_id,
            tick=intent.tick,
            score=intent.score,
            reason=intent.reason,
            trigger_type=intent.trigger_type,
            trigger_ref=intent.trigger_ref,
        ))
    return ok_response(responses)


