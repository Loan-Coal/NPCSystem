"""
Layer: api
Purpose: GET /v1/npc/{npc_id}/trade/{player_id}, what an NPC sells and buys, and at what price (T47.4).
Does NOT: hold a Neo4j session, or return the bargaining limit.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from fastapi import APIRouter, Depends

from npc_engine.api.dependencies_engines.core import get_pricing_engine
from npc_engine.api.dependencies_infra import get_graph_db
from npc_engine.api.helpers.route_helpers import OkEnvelope, graph_error_to_http, ok_response
from npc_engine.config import get_settings
from npc_engine.engines.economy.trade_offers import TradeOfferLists, TradeOffers
from npc_engine.graph.repositories.economy_repository import Neo4jEconomyRepository
from npc_engine.graph.repositories.player_trade_repository import Neo4jPlayerTradeRepository
from npc_engine.utils.errors import NodeNotFoundError

router = APIRouter(prefix="/npc")


@lru_cache
def get_trade_offers() -> TradeOffers:
    """Return the TradeOffers that shares the action handlers' negotiation store."""
    from npc_engine.api.dependencies import get_negotiation_store  # cycle: dependencies imports routes' packages

    settings = get_settings()
    return TradeOffers(
        economy=Neo4jEconomyRepository(get_graph_db()),
        repository=Neo4jPlayerTradeRepository(get_graph_db(), settings),
        negotiation_store=get_negotiation_store(),
        pricing_engine=get_pricing_engine(),
        world_id=settings.WORLD_ID,
    )


@router.get("/{npc_id}/trade/{player_id}", response_model=OkEnvelope[TradeOfferLists])
async def get_trade(npc_id: str, player_id: str, offers: TradeOffers = Depends(get_trade_offers)) -> dict[str, Any]:
    """List what the NPC sells to the player and would buy from them, at the price buy and sell accept now.

    Args:
        npc_id: The trading NPC.
        player_id: The player trading with it.
        offers: Injected TradeOffers.

    Returns:
        OkEnvelope holding for_sale and would_buy; 404 when the NPC or player does not exist.
    """
    try:
        listed = await offers.for_player(npc_id=npc_id, player_id=player_id)
    except NodeNotFoundError as error:
        raise graph_error_to_http(error) from error
    return ok_response(listed.model_dump())
