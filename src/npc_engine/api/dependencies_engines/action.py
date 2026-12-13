"""
Layer: api
Purpose: Singleton factory for ActionService; wired with the shared idempotency service.
         All nine action handlers are registered here.
Does NOT: define action handlers — those live in engines/action/action_service.py.
"""

from __future__ import annotations

from functools import lru_cache

from npc_engine.api.dependencies_engines.core import get_pricing_engine
from npc_engine.api.dependencies_infra import get_graph_db, get_type_registry
from npc_engine.api.dependencies_stores import get_game_clock, get_idempotency_service
from npc_engine.engines.action.action_service import ActionService
from npc_engine.config import get_settings
from npc_engine.engines.action.models import ActionHandlerMap
from npc_engine.engines.action.move_handler import MoveHandler
from npc_engine.api.dependencies_engines.quest import (
    get_quest_completion_service,
    get_quest_lifecycle_engine,
)
from npc_engine.engines.action.quest_handlers import QuestHandlers
from npc_engine.engines.action.report_event_handler import ReportEventHandler
from npc_engine.engines.action.standing_handlers import (
    ChangeRelationshipHandler,
    ChangeReputationHandler,
)
from npc_engine.engines.action.trade_handlers import TradeHandlers
from npc_engine.graph.repositories.economy_repository import Neo4jEconomyRepository
from npc_engine.graph.repositories.player_action_repository import Neo4jPlayerActionRepository
from npc_engine.graph.repositories.reported_event_repository import Neo4jReportedEventRepository
from npc_engine.graph.repositories.player_trade_repository import Neo4jPlayerTradeRepository
from npc_engine.services.moderation import build_input_check


@lru_cache
def get_action_service() -> ActionService:
    """Return the singleton ActionService wired to the shared idempotency service.

    Returns:
        ActionService with a handler for each of the nine action types.
    """
    from npc_engine.api.dependencies import get_negotiation_store  # cycle: dependencies imports this package

    repository = Neo4jPlayerActionRepository(get_graph_db(), get_settings())
    clock = get_game_clock()
    move = MoveHandler(repository=repository, clock=clock)
    relationship = ChangeRelationshipHandler(repository=repository, clock=clock)
    reputation = ChangeReputationHandler(repository=repository)
    trade = TradeHandlers(
        repository=Neo4jPlayerTradeRepository(get_graph_db(), get_settings()),
        negotiation_store=get_negotiation_store(),
        economy=Neo4jEconomyRepository(get_graph_db()),
        pricing_engine=get_pricing_engine(),
        world_id=get_settings().WORLD_ID,
    )
    report = ReportEventHandler(
        repository=Neo4jReportedEventRepository(get_graph_db()),
        clock=clock,
        registry=get_type_registry(),
        moderation=build_input_check(get_settings().CONTENT_RATING),
    )
    quest = QuestHandlers(
        repository=repository,
        lifecycle=get_quest_lifecycle_engine(),
        completion=get_quest_completion_service(),
    )
    handlers: ActionHandlerMap = {
        "move": move.handle,
        "buy": trade.buy,
        "sell": trade.sell,
        "give_item": trade.give_item,
        "change_relationship": relationship.handle,
        "change_reputation": reputation.handle,
        "report_event": report.handle,
        "accept_quest": quest.accept,
        "complete_quest": quest.complete,
    }
    return ActionService(
        idempotency=get_idempotency_service(),
        handlers=handlers,
    )
