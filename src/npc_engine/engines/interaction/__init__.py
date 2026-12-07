"""
Package: interaction
Layer: engines
Purpose: Interaction proposal models and negotiation session store — the building
         blocks for trade and quest handlers.
Does NOT: implement quest business logic (Phase 3 covers trade; Phase 4 covers quest).
Public surface: InteractionProposal, InteractionState, NegotiationSession, NegotiationStore
"""

from __future__ import annotations

from npc_engine.engines.interaction.models import InteractionProposal, InteractionState
from npc_engine.engines.interaction.negotiation_store import NegotiationSession, NegotiationStore

__all__ = [
    "InteractionProposal",
    "InteractionState",
    "NegotiationSession",
    "NegotiationStore",
]
