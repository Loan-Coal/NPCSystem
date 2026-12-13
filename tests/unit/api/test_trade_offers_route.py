"""
Layer: api
Purpose: Unit tests for GET /v1/npc/{npc_id}/trade/{player_id} (T47.4): the listed price is the price
         buy and sell accept, with and without an open bargain, and the bargaining limit is never returned.
Does NOT: perform Neo4j I/O; the economy and trade repositories are fakes.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from npc_engine.api.routes.economy import trade_offers as route
from npc_engine.engines.action.models import BuyAction, SellAction
from npc_engine.engines.action.trade_handlers import TradeHandlers
from npc_engine.engines.economy.pricing_engine import PricingEngine
from npc_engine.engines.economy.pricing_rules_loader import load_pricing_rules
from npc_engine.engines.economy.trade_offers import TradeOffers
from npc_engine.engines.interaction.negotiation_store import NegotiationSession, NegotiationStore
from npc_engine.graph.economy.pricing_queries import PriceContext
from npc_engine.graph.repositories.player_trade_repository import Neo4jPlayerTradeRepository
from npc_engine.utils.errors import ItemTransferValidationError

_NPC = "aldric_merchant"
_PLAYER = "player_demo"
_WORLD = "world-1"
_ACTION_ID = UUID("44444444-4444-4444-8444-444444444444")
_RULES_PATH = (
    Path(__file__).resolve().parent.parent.parent.parent
    / "src" / "npc_engine" / "engines" / "economy" / "pricing_rules.yaml"
)
_CONTEXT = PriceContext(location_tags=frozenset({"market"}), world_conditions=frozenset({"war"}))
_SPICE = {"id": "northern_spice_bundle", "name": "Northern Spice", "value": 120, "type": "spice", "rarity": "common"}
_PELT = {"id": "wolf_pelt", "name": "Wolf Pelt", "value": 120, "type": "pelt", "rarity": "common"}
_ENGINE = PricingEngine(load_pricing_rules(_RULES_PATH))


class _FakeEconomy:
    """Items by id and what each character owns; a character not listed does not exist."""

    def __init__(self, inventories: dict[str, list[dict[str, Any]]]) -> None:
        self._inventories = inventories
        self._items = {item["id"]: item for items in inventories.values() for item in items}

    async def get_item(self, *, item_id: str) -> dict[str, Any] | None:
        return self._items.get(item_id)

    async def get_price_context(self, *, seller_id: str, buyer_id: str, world_id: str) -> PriceContext:
        return _CONTEXT

    async def list_inventory(self, *, character_id: str) -> list[dict[str, Any]] | None:
        return self._inventories.get(character_id)


def _session(item_id: str, threshold: int, direction: str, lowest: int) -> NegotiationSession:
    return NegotiationSession(
        item_id=item_id, item_type="x", seller_id=_NPC, center_price=1, lowest_price=lowest,
        threshold=threshold, current_offer=None, moves=(), status="open", accumulated_band=0.0,
        direction=direction,  # type: ignore[arg-type]
    )


def _build(
    session: NegotiationSession | None = None,
    npc_balance: int = 1000,
    inventories: dict[str, list[dict[str, Any]]] | None = None,
) -> tuple[TestClient, TradeHandlers, MagicMock]:
    """One store, one economy and one repository shared by the route and the handlers."""
    economy = _FakeEconomy(
        inventories if inventories is not None else {_NPC: [_SPICE], _PLAYER: [_PELT]}
    )
    store = NegotiationStore()
    if session is not None:
        store.put(_PLAYER, session)
    repo = MagicMock(spec=Neo4jPlayerTradeRepository)
    repo.get_balance = AsyncMock(return_value=npc_balance)
    repo.trade = AsyncMock(return_value=(1, 1))
    offers = TradeOffers(
        economy=economy, repository=repo, negotiation_store=store, pricing_engine=_ENGINE, world_id=_WORLD
    )
    handlers = TradeHandlers(
        repository=repo, negotiation_store=store, economy=economy, pricing_engine=_ENGINE, world_id=_WORLD
    )
    app = FastAPI()
    app.include_router(route.router, prefix="/v1")
    app.dependency_overrides[route.get_trade_offers] = lambda: offers
    return TestClient(app), handlers, repo


def _get(client: TestClient, npc: str = _NPC, player: str = _PLAYER) -> Any:
    return client.get(f"/v1/npc/{npc}/trade/{player}")


def _entry(body: dict[str, Any], key: str, item_id: str) -> dict[str, Any]:
    return next(e for e in body["data"][key] if e["item_id"] == item_id)


def test_the_route_lists_what_the_npc_sells_and_would_buy() -> None:
    """Aldric's spice is for sale at its opening price and the player's pelt is wanted; no bargain is open."""
    response = _get(_build()[0])

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    spice = _entry(body, "for_sale", _SPICE["id"])
    opening = _ENGINE.price_range(value=120, item_type="spice", rarity="common", context=_CONTEXT).opening
    assert spice == {
        "item_id": _SPICE["id"], "name": "Northern Spice", "type": "spice",
        "opening_price": opening, "price": opening, "bargaining": False,
    }
    pelt = _entry(body, "would_buy", _PELT["id"])
    assert pelt["bargaining"] is False
    assert pelt["price"] == pelt["opening_price"]


def test_an_unknown_npc_or_player_is_a_404() -> None:
    """A character that does not exist gives 404, whichever of the two it is."""
    client = _build()[0]

    assert _get(client, npc="nobody").status_code == 404
    assert _get(client, player="nobody").status_code == 404


def test_an_npc_that_trades_nothing_returns_two_empty_lists() -> None:
    """An NPC with no items and a player with none: 200 and two empty lists."""
    client = _build(inventories={_NPC: [], _PLAYER: []})[0]

    response = _get(client)

    assert response.status_code == 200
    assert response.json()["data"] == {"for_sale": [], "would_buy": []}


@pytest.mark.asyncio
@pytest.mark.parametrize("threshold", [None, 180])
async def test_buy_accepts_the_listed_price_and_refuses_one_coin_less(threshold: int | None) -> None:
    """The listed for_sale price buys the item; one coin less is PRICE_TOO_LOW; with and without a bargain."""
    session = None if threshold is None else _session(_SPICE["id"], threshold, "buy", lowest=148)
    client, handlers, repo = _build(session)
    entry = _entry(_get(client).json(), "for_sale", _SPICE["id"])
    assert entry["bargaining"] is (threshold is not None)
    if threshold is not None:
        assert entry["price"] == threshold < entry["opening_price"]
    price = entry["price"]

    with pytest.raises(ItemTransferValidationError) as refused:
        await handlers.buy(_ACTION_ID, _PLAYER, BuyAction(npc_id=_NPC, item_id=_SPICE["id"], price=price - 1))
    assert refused.value.code == "PRICE_TOO_LOW"
    repo.trade.assert_not_awaited()

    await handlers.buy(_ACTION_ID, _PLAYER, BuyAction(npc_id=_NPC, item_id=_SPICE["id"], price=price))
    repo.trade.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("threshold,balance", [(None, 1000), (90, 1000), (90, 50)])
async def test_sell_accepts_the_listed_price_and_refuses_one_coin_more(threshold: int | None, balance: int) -> None:
    """The listed would_buy price sells the item; one coin more is PRICE_TOO_HIGH; with and without a bargain or a poor NPC."""
    session = None if threshold is None else _session(_PELT["id"], threshold, "sell", lowest=108)
    client, handlers, repo = _build(session, npc_balance=balance)
    entry = _entry(_get(client).json(), "would_buy", _PELT["id"])
    assert entry["bargaining"] is (threshold is not None)
    price = entry["price"]
    if balance == 50:
        assert price == 50
    elif threshold is not None:
        assert price == threshold

    with pytest.raises(ItemTransferValidationError) as refused:
        await handlers.sell(_ACTION_ID, _PLAYER, SellAction(npc_id=_NPC, item_id=_PELT["id"], price=price + 1))
    assert refused.value.code == "PRICE_TOO_HIGH"
    repo.trade.assert_not_awaited()

    await handlers.sell(_ACTION_ID, _PLAYER, SellAction(npc_id=_NPC, item_id=_PELT["id"], price=price))
    repo.trade.assert_awaited_once()


def test_the_response_holds_neither_the_lowest_price_nor_the_highest_offer() -> None:
    """Mid-bargain, no entry carries the least the NPC would take or the most it would pay, under any key."""
    lowest = _ENGINE.price_range(value=120, item_type="spice", rarity="common", context=_CONTEXT).lowest
    highest = _ENGINE.purchase_range(value=120, item_type="pelt", context=_CONTEXT, balance=1000).lowest
    session = _session(_SPICE["id"], 180, "buy", lowest=lowest)
    client, _, _ = _build(session)

    data = _get(client).json()["data"]

    entries = data["for_sale"] + data["would_buy"]
    assert entries
    for entry in entries:
        assert set(entry) == {"item_id", "name", "type", "opening_price", "price", "bargaining"}
        assert lowest not in entry.values()
        assert highest not in entry.values()


def test_the_route_reads_the_one_negotiation_store_the_action_handlers_use() -> None:
    """The route's TradeOffers holds the very store the buy handler reads, so a dialogue bargain shows in the price."""
    from npc_engine.api import dependencies
    from npc_engine.api.dependencies_engines.action import get_action_service

    get_action_service.cache_clear()
    try:
        handler_store = get_action_service()._handlers["buy"].__self__._negotiation_store
        assert route.get_trade_offers()._negotiation_store is handler_store
        assert handler_store is dependencies.get_negotiation_store()
    finally:
        get_action_service.cache_clear()
