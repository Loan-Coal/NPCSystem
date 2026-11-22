"""
npc_state.py - Read endpoint for NPC emotion snapshots.
Layer: api
Purpose: Read endpoint for NPC emotion snapshots.

Does NOT: perform dialogue generation.

Dependencies injected: EmotionStore.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from npc_engine.api.dependencies import get_emotion_store
from npc_engine.api.schemas import EmotionResponse
from npc_engine.engines.emotion.emotion_store import EmotionStore


router = APIRouter()


@router.get("/npc/{npc_id}/emotion", response_model=EmotionResponse)
async def npc_emotion(npc_id: str, emotion_store: EmotionStore = Depends(get_emotion_store)) -> EmotionResponse:
    """Return current in-memory emotion snapshot for NPC."""

    state = await emotion_store.get(npc_id=npc_id)
    return EmotionResponse(
        npc_id=npc_id,
        label=state.label,
        valence=state.valence,
        arousal=state.arousal,
        updated_at=state.updated_at.isoformat(),
    )
