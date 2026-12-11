"""
Layer: engines
Purpose: Bargaining during dialogue (DEC-403): friendly turns lower the asking price; propose_trade opens a bargain.
Does NOT: read the model's action parameters, the graph or the LLM.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from npc_engine.engines.dialogue.dialogue_models import ActionModel
from npc_engine.engines.economy.pricing_engine import PriceRange
from npc_engine.engines.interaction.models import InteractionProposal
from npc_engine.engines.interaction.negotiation_store import NegotiationStore
from npc_engine.engines.interaction.trade_handler import apply_band_update, open_or_resume_trade


@dataclass(frozen=True)
class SaleTerms:
    """What the graph says about one item the NPC sells."""

    item_type: str
    prices: PriceRange
    direction: Literal["buy", "sell"] = "buy"


def update_bargain(
    *,
    store: NegotiationStore,
    player_id: str,
    npc_id: str,
    action: ActionModel,
    trust: int,
    affection: int,
    sale_terms: Mapping[str, SaleTerms],
) -> None:
    """Shift an open bargain by the turn's deltas, or open one for propose_trade."""
    session = store.get(player_id)
    if session is not None and session.seller_id == npc_id:
        apply_band_update(player_id, trust, affection, store)
        return
    terms = sale_terms.get(action.target_id) if action.type == "propose_trade" and action.target_id else None
    if terms is None:
        return
    proposal = InteractionProposal(
        kind="propose_trade", target_id=action.target_id, payload={"item_type": terms.item_type},
    )
    open_or_resume_trade(proposal, player_id, npc_id, terms.prices, store, terms.direction)
