"""
Layer: graph
Purpose: Integration test against the seeded eval-stack Neo4j: Aldric lists northern_spice_bundle for sale
         to player_demo, and buying it at the listed price works (T47.4).
Does NOT: test HTTP routing (the route is covered by tests/unit/api/test_trade_offers_route.py).

Dependencies injected: seeded eval-stack Neo4j via NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD.
"""

from __future__ import annotations

import os
from pathlib import Path
from uuid import uuid4

import pytest
import pytest_asyncio
from neo4j import AsyncDriver, AsyncGraphDatabase

from npc_engine.config import Settings
from npc_engine.engines.action.models import BuyAction
from npc_engine.engines.action.trade_handlers import TradeHandlers
from npc_engine.engines.economy.pricing_engine import PricingEngine
from npc_engine.engines.economy.pricing_rules_loader import load_pricing_rules
from npc_engine.engines.economy.trade_offers import TradeOffers
from npc_engine.engines.interaction.negotiation_store import NegotiationStore
from npc_engine.graph.infra.db import GraphDB
from npc_engine.graph.repositories.economy_repository import Neo4jEconomyRepository
from npc_engine.graph.repositories.player_trade_repository import Neo4jPlayerTradeRepository

_NPC = "aldric_merchant"
_PLAYER = "player_demo"
_ITEM = "northern_spice_bundle"
_PLAYER_FUNDS = 1000  # player_demo is seeded with 60 coins on purpose; the spice costs about 200
_RULES_PATH = (
    Path(__file__).resolve().parent.parent.parent
    / "src" / "npc_engine" / "engines" / "economy" / "pricing_rules.yaml"
)


def _creds() -> tuple[str, str, str]:
    uri = os.getenv("NEO4J_URI", "")
    user = os.getenv("NEO4J_USER", "")
    password = os.getenv("NEO4J_PASSWORD", "")
    if not uri or not user or not password:
        pytest.skip("NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD required for integration tests")
    return uri, user, password


def _wiring() -> tuple[TradeOffers, TradeHandlers]:
    uri, user, password = _creds()
    settings = Settings(
        API_KEY_SECRET="local_dev_secret_change_this_2026", NEO4J_URI=uri, NEO4J_USER=user, NEO4J_PASSWORD=password
    )
    graph_db = GraphDB(settings)
    economy = Neo4jEconomyRepository(graph_db)
    repository = Neo4jPlayerTradeRepository(graph_db=graph_db, settings=settings)
    store = NegotiationStore()
    engine = PricingEngine(load_pricing_rules(_RULES_PATH))
    offers = TradeOffers(
        economy=economy, repository=repository, negotiation_store=store, pricing_engine=engine,
        world_id=settings.WORLD_ID,
    )
    handlers = TradeHandlers(
        repository=repository, negotiation_store=store, economy=economy, pricing_engine=engine,
        world_id=settings.WORLD_ID,
    )
    return offers, handlers


async def _balances(drv: AsyncDriver) -> dict[str, int]:
    async with drv.session() as s:
        result = await s.run(
            "MATCH (c:Character) WHERE c.id IN [$p, $n] RETURN c.id AS id, c.currency_balance AS b", p=_PLAYER, n=_NPC
        )
        return {r["id"]: int(r["b"]) async for r in result}


@pytest_asyncio.fixture
async def driver():
    """Fund the player and yield a driver; afterwards give the spice back and restore both seeded balances."""
    uri, user, password = _creds()
    drv: AsyncDriver = AsyncGraphDatabase.driver(uri, auth=(user, password))
    before = await _balances(drv)
    async with drv.session() as s:
        await s.run("MATCH (c:Character {id: $p}) SET c.currency_balance = $b", p=_PLAYER, b=_PLAYER_FUNDS)
    yield drv
    async with drv.session() as s:
        await s.run("MATCH (:Character)-[o:OWNS]->(:Item {id: $i}) DELETE o", i=_ITEM)
        await s.run(
            "MATCH (c:Character {id: $n}), (i:Item {id: $i}) CREATE (c)-[:OWNS {acquired_at: 0}]->(i)", n=_NPC, i=_ITEM
        )
        for character_id, balance in before.items():
            await s.run("MATCH (c:Character {id: $c}) SET c.currency_balance = $b", c=character_id, b=balance)
    await drv.close()


@pytest.mark.asyncio
@pytest.mark.integration
async def test_aldric_lists_the_spice_and_buying_it_at_the_listed_price_works(driver: AsyncDriver) -> None:
    """Aldric lists northern_spice_bundle for player_demo; a buy at the listed price moves the item and the coins."""
    offers, handlers = _wiring()
    before = await _balances(driver)

    listed = await offers.for_player(npc_id=_NPC, player_id=_PLAYER)

    spice = next(o for o in listed.for_sale if o.item_id == _ITEM)
    assert spice.bargaining is False
    assert 0 < spice.price == spice.opening_price
    result = await handlers.buy(uuid4(), _PLAYER, BuyAction(npc_id=_NPC, item_id=_ITEM, price=spice.price))
    assert result.balances is not None
    assert result.balances.player == before[_PLAYER] - spice.price
    assert result.balances.npc == before[_NPC] + spice.price
