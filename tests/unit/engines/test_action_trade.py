"""
Layer: engines
Purpose: Unit tests for the buy, sell and give_item actions: handler result shapes,
         repository call arguments, the transaction step order and its failures,
         and registration in the ActionService.
Does NOT: perform Neo4j I/O; the transaction and the graph writers are stubbed.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest

from npc_engine.config import Settings
from npc_engine.engines.action.models import BalancePair, BuyAction, GiveItemAction, SellAction
from npc_engine.engines.action.trade_handlers import TradeHandlers
from npc_engine.engines.economy.pricing_engine import PricingEngine
from npc_engine.engines.economy.pricing_rules_loader import load_pricing_rules
from npc_engine.engines.interaction.negotiation_store import NegotiationSession, NegotiationStore
from npc_engine.graph.economy.pricing_queries import PriceContext
from npc_engine.graph.repositories.economy_repository import Neo4jEconomyRepository
from npc_engine.graph.repositories import player_trade_repository as repo_module
from npc_engine.graph.repositories.player_trade_repository import Neo4jPlayerTradeRepository
from npc_engine.utils.errors import (
    CurrencyInsufficientFundsError,
    ItemTransferValidationError,
    NodeNotFoundError,
)

_ACTION_ID = UUID("33333333-3333-4333-8333-333333333333")
_PLAYER = "player-trade-1"
_NPC = "npc-trade-1"
_ITEM = "item-trade-1"
_WORLD = "world-trade-1"
_RULES_PATH = (
    Path(__file__).resolve().parent.parent.parent.parent
    / "src" / "npc_engine" / "engines" / "economy" / "pricing_rules.yaml"
)
# Aldric's spice: value 120, sold at the market, in wartime: opens at 202, lowest 148.
_SPICE = {"id": _ITEM, "value": 120, "type": "spice", "rarity": "common"}
_MARKET_AT_WAR = PriceContext(location_tags=frozenset({"market"}), world_conditions=frozenset({"war"}))


def _economy(item: dict[str, Any] | None = None, context: PriceContext = _MARKET_AT_WAR) -> MagicMock:
    economy = MagicMock(spec=Neo4jEconomyRepository)
    economy.get_item = AsyncMock(return_value=_SPICE if item is None else item)
    economy.get_price_context = AsyncMock(return_value=context)
    return economy


def _handlers(
    returns: tuple[int, int] | None = (40, 60),
    raises: Exception | None = None,
    store: NegotiationStore | None = None,
    economy: MagicMock | None = None,
    npc_balance: int = 1000,
):
    repo = MagicMock(spec=Neo4jPlayerTradeRepository)
    repo.get_balance = AsyncMock(return_value=npc_balance)
    repo.trade = AsyncMock(return_value=returns, side_effect=raises)
    handlers = TradeHandlers(
        repository=repo,
        negotiation_store=store if store is not None else NegotiationStore(),
        economy=economy if economy is not None else _economy(),
        pricing_engine=PricingEngine(load_pricing_rules(_RULES_PATH)),
        world_id=_WORLD,
    )
    return handlers, repo


def _session(threshold: int = 148, item_id: str = _ITEM, seller_id: str = _NPC) -> NegotiationSession:
    return NegotiationSession(
        item_id=item_id, item_type="spice", seller_id=seller_id, center_price=202, lowest_price=148,
        threshold=threshold, current_offer=None, moves=(), status="open", accumulated_band=0.0,
    )


# ---------------------------------------------------------------------------
# Handlers
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["buy", "sell"])
async def test_buy_and_sell_return_balances_and_forward_price(kind: str) -> None:
    """buy and sell pass the price to the repository and return (player, npc) balances."""
    handlers, repo = _handlers(returns=(40, 60))
    price = 202 if kind == "buy" else 25
    action = {"buy": BuyAction, "sell": SellAction}[kind](npc_id=_NPC, item_id=_ITEM, price=price)
    result = await getattr(handlers, kind)(_ACTION_ID, _PLAYER, action)

    assert result.action_id == _ACTION_ID
    assert result.type == kind
    assert result.balances == BalancePair(player=40, npc=60)
    repo.trade.assert_awaited_once_with(
        action_id=_ACTION_ID, kind=kind, player_id=_PLAYER, npc_id=_NPC, item_id=_ITEM, price=price
    )


@pytest.mark.asyncio
async def test_give_item_has_no_balances_and_no_price() -> None:
    """give_item returns no balances and passes price=None."""
    handlers, repo = _handlers(returns=None)
    result = await handlers.give_item(
        _ACTION_ID, _PLAYER, GiveItemAction(npc_id=_NPC, item_id=_ITEM)
    )

    assert result.type == "give_item"
    assert result.action_id == _ACTION_ID
    assert result.balances is None
    repo.trade.assert_awaited_once_with(
        action_id=_ACTION_ID, kind="give_item", player_id=_PLAYER, npc_id=_NPC, item_id=_ITEM, price=None
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [
        NodeNotFoundError(node_type="Item", node_id=_ITEM),
        ItemTransferValidationError(code="ITEM_NOT_OWNED", detail="x"),
        CurrencyInsufficientFundsError(source_id=_PLAYER, amount=202, available_balance=1),
    ],
)
async def test_handler_propagates_repository_errors(error: Exception) -> None:
    """Domain errors from the repository reach the caller unchanged."""
    handlers, _ = _handlers(raises=error)
    with pytest.raises(type(error)):
        await handlers.buy(_ACTION_ID, _PLAYER, BuyAction(npc_id=_NPC, item_id=_ITEM, price=202))


# ---------------------------------------------------------------------------
# buy: the price is the game's, not the request's (DEC-403)
# ---------------------------------------------------------------------------


async def _buy(handlers: TradeHandlers, price: int):
    return await handlers.buy(_ACTION_ID, _PLAYER, BuyAction(npc_id=_NPC, item_id=_ITEM, price=price))


@pytest.mark.asyncio
async def test_buy_without_a_bargain_costs_the_opening_price_202() -> None:
    """Spice of value 120 at the market in wartime opens at 202; 202 buys it and the pricing context is read for the NPC."""
    economy = _economy()
    handlers, repo = _handlers(economy=economy)

    result = await _buy(handlers, 202)

    assert result.type == "buy"
    assert repo.trade.await_args.kwargs["price"] == 202
    economy.get_item.assert_awaited_once_with(item_id=_ITEM)
    economy.get_price_context.assert_awaited_once_with(seller_id=_NPC, buyer_id=_PLAYER, world_id=_WORLD)


@pytest.mark.asyncio
async def test_buy_one_below_the_opening_price_is_refused_and_moves_nothing() -> None:
    """201 without a bargain: PRICE_TOO_LOW, nothing is traded."""
    handlers, repo = _handlers()

    with pytest.raises(ItemTransferValidationError) as exc_info:
        await _buy(handlers, 201)

    assert exc_info.value.code == "PRICE_TOO_LOW"
    repo.trade.assert_not_awaited()


@pytest.mark.asyncio
async def test_buy_at_the_bargained_threshold_148_succeeds_and_clears_the_session() -> None:
    """After enough friendly turns the session threshold is the least accepted; a completed buy clears the session."""
    store = NegotiationStore()
    store.put(_PLAYER, _session(threshold=148))
    handlers, repo = _handlers(store=store)

    await _buy(handlers, 148)

    assert repo.trade.await_args.kwargs["price"] == 148
    assert store.get(_PLAYER) is None


@pytest.mark.asyncio
async def test_buy_at_147_is_refused_and_moves_nothing() -> None:
    """One below the bargained threshold: PRICE_TOO_LOW, no trade, and the session stays."""
    store = NegotiationStore()
    session = _session(threshold=148)
    store.put(_PLAYER, session)
    handlers, repo = _handlers(store=store)

    with pytest.raises(ItemTransferValidationError) as exc_info:
        await _buy(handlers, 147)

    assert exc_info.value.code == "PRICE_TOO_LOW"
    repo.trade.assert_not_awaited()
    assert store.get(_PLAYER) == session


@pytest.mark.asyncio
async def test_buy_above_the_threshold_pays_the_requested_price() -> None:
    """The threshold is the least accepted, not the price charged: a higher request is paid as asked."""
    store = NegotiationStore()
    store.put(_PLAYER, _session(threshold=148))
    handlers, repo = _handlers(store=store)

    await _buy(handlers, 190)

    assert repo.trade.await_args.kwargs["price"] == 190


@pytest.mark.asyncio
@pytest.mark.parametrize("session", [_session(item_id="another-item"), _session(seller_id="another-npc")])
async def test_a_session_for_another_item_or_npc_gives_no_discount(session: NegotiationSession) -> None:
    """Only a session for this player, this NPC and this item lowers the least accepted price."""
    store = NegotiationStore()
    store.put(_PLAYER, session)
    handlers, repo = _handlers(store=store)

    with pytest.raises(ItemTransferValidationError) as exc_info:
        await _buy(handlers, 148)

    assert exc_info.value.code == "PRICE_TOO_LOW"
    repo.trade.assert_not_awaited()
    assert store.get(_PLAYER) == session


@pytest.mark.asyncio
async def test_a_failed_buy_keeps_the_session() -> None:
    """If the transaction fails, the bargain is not completed and stays open."""
    store = NegotiationStore()
    session = _session(threshold=148)
    store.put(_PLAYER, session)
    handlers, _ = _handlers(
        store=store, raises=CurrencyInsufficientFundsError(source_id=_PLAYER, amount=148, available_balance=1)
    )

    with pytest.raises(CurrencyInsufficientFundsError):
        await _buy(handlers, 148)

    assert store.get(_PLAYER) == session


@pytest.mark.asyncio
async def test_the_amulet_with_value_zero_cannot_be_bought() -> None:
    """An item with no value has no price: NOT_FOR_SALE, whatever the request offers."""
    amulet = {"id": _ITEM, "value": 0, "type": "amulet", "rarity": "unique"}
    handlers, repo = _handlers(economy=_economy(amulet))

    with pytest.raises(ItemTransferValidationError) as exc_info:
        await _buy(handlers, 1000)

    assert exc_info.value.code == "NOT_FOR_SALE"
    repo.trade.assert_not_awaited()


@pytest.mark.asyncio
async def test_give_item_does_not_price_or_touch_the_session() -> None:
    """give_item is free: it reads no price and leaves a bargain alone."""
    economy = _economy()
    store = NegotiationStore()
    session = _session()
    store.put(_PLAYER, session)
    handlers, repo = _handlers(store=store, economy=economy)

    await handlers.give_item(_ACTION_ID, _PLAYER, GiveItemAction(npc_id=_NPC, item_id=_ITEM))

    repo.trade.assert_awaited_once()
    economy.get_item.assert_not_awaited()
    assert store.get(_PLAYER) == session


# ---------------------------------------------------------------------------
# sell: the NPC pays at most the game's price, not the request's (DEC-403)
# ---------------------------------------------------------------------------

_NO_MODIFIER = PriceContext()


def _selling(threshold: int = 60, item_id: str = _ITEM, seller_id: str = _NPC, direction: str = "sell") -> NegotiationSession:
    """An item of value 120 that the NPC opens at 60 and goes up to 108 for."""
    return NegotiationSession(
        item_id=item_id, item_type="spice", seller_id=seller_id, center_price=60, lowest_price=108,
        threshold=threshold, current_offer=None, moves=(), status="open", accumulated_band=0.0, direction=direction,
    )


def _sell_handlers(**kwargs: Any):
    kwargs.setdefault("economy", _economy(context=_NO_MODIFIER))
    return _handlers(**kwargs)


async def _sell(handlers: TradeHandlers, price: int):
    return await handlers.sell(_ACTION_ID, _PLAYER, SellAction(npc_id=_NPC, item_id=_ITEM, price=price))


@pytest.mark.asyncio
async def test_sell_without_a_bargain_pays_the_opening_price_60() -> None:
    handlers, repo = _sell_handlers(returns=(160, 40))
    result = await _sell(handlers, 60)

    assert result.balances == BalancePair(player=160, npc=40)
    repo.trade.assert_awaited_once_with(
        action_id=_ACTION_ID, kind="sell", player_id=_PLAYER, npc_id=_NPC, item_id=_ITEM, price=60
    )


@pytest.mark.asyncio
async def test_sell_asking_one_more_than_the_opening_price_is_refused_and_moves_nothing() -> None:
    handlers, repo = _sell_handlers()
    with pytest.raises(ItemTransferValidationError) as exc_info:
        await _sell(handlers, 61)

    assert exc_info.value.code == "PRICE_TOO_HIGH"
    repo.trade.assert_not_awaited()


@pytest.mark.asyncio
async def test_sell_below_the_opening_price_is_accepted_at_the_requested_price() -> None:
    handlers, repo = _sell_handlers()
    await _sell(handlers, 25)

    assert repo.trade.await_args.kwargs["price"] == 25


@pytest.mark.asyncio
async def test_sell_at_the_bargained_108_succeeds_and_clears_the_session() -> None:
    store = NegotiationStore()
    store.put(_PLAYER, _selling(threshold=108))
    handlers, repo = _sell_handlers(store=store)

    await _sell(handlers, 108)

    assert repo.trade.await_args.kwargs["price"] == 108
    assert store.get(_PLAYER) is None


@pytest.mark.asyncio
async def test_sell_at_109_is_refused_and_moves_nothing() -> None:
    store = NegotiationStore()
    store.put(_PLAYER, _selling(threshold=108))
    handlers, repo = _sell_handlers(store=store)

    with pytest.raises(ItemTransferValidationError) as exc_info:
        await _sell(handlers, 109)

    assert exc_info.value.code == "PRICE_TOO_HIGH"
    repo.trade.assert_not_awaited()
    assert store.get(_PLAYER) is not None


@pytest.mark.asyncio
async def test_the_session_threshold_not_the_highest_price_is_the_most_the_npc_accepts() -> None:
    """Halfway through the bargain the NPC offers 80: 81 is too high even though it would pay 108 later."""
    store = NegotiationStore()
    store.put(_PLAYER, _selling(threshold=80))
    handlers, repo = _sell_handlers(store=store)

    with pytest.raises(ItemTransferValidationError) as exc_info:
        await _sell(handlers, 81)
    assert exc_info.value.code == "PRICE_TOO_HIGH"
    await _sell(handlers, 80)
    assert repo.trade.await_args.kwargs["price"] == 80


@pytest.mark.asyncio
async def test_a_failed_sell_keeps_the_session() -> None:
    store = NegotiationStore()
    session = _selling(threshold=108)
    store.put(_PLAYER, session)
    error = CurrencyInsufficientFundsError(source_id=_NPC, amount=108, available_balance=5)
    handlers, _ = _sell_handlers(store=store, raises=error)

    with pytest.raises(CurrencyInsufficientFundsError):
        await _sell(handlers, 108)

    assert store.get(_PLAYER) == session


@pytest.mark.asyncio
@pytest.mark.parametrize("session", [
    _selling(threshold=108, item_id="other-item"),
    _selling(threshold=108, seller_id="other-npc"),
    _selling(threshold=108, direction="buy"),
])
async def test_a_session_for_another_item_npc_or_direction_does_not_raise_the_price(session: NegotiationSession) -> None:
    store = NegotiationStore()
    store.put(_PLAYER, session)
    handlers, repo = _sell_handlers(store=store)

    with pytest.raises(ItemTransferValidationError) as exc_info:
        await _sell(handlers, 61)

    assert exc_info.value.code == "PRICE_TOO_HIGH"
    repo.trade.assert_not_awaited()
    assert store.get(_PLAYER) == session


@pytest.mark.asyncio
async def test_an_npc_with_50_coins_pays_at_most_50() -> None:
    handlers, repo = _sell_handlers(npc_balance=50)
    await _sell(handlers, 50)
    assert repo.trade.await_args.kwargs["price"] == 50

    with pytest.raises(ItemTransferValidationError) as exc_info:
        await _sell(handlers, 51)
    assert exc_info.value.code == "PRICE_TOO_HIGH"


@pytest.mark.asyncio
async def test_a_bargained_price_is_also_capped_by_the_npcs_coins() -> None:
    store = NegotiationStore()
    store.put(_PLAYER, _selling(threshold=108))
    handlers, repo = _sell_handlers(store=store, npc_balance=50)

    with pytest.raises(ItemTransferValidationError) as exc_info:
        await _sell(handlers, 51)

    assert exc_info.value.code == "PRICE_TOO_HIGH"
    repo.trade.assert_not_awaited()


@pytest.mark.asyncio
async def test_an_npc_with_no_coins_buys_nothing() -> None:
    handlers, repo = _sell_handlers(npc_balance=0)

    with pytest.raises(ItemTransferValidationError):
        await _sell(handlers, 1)

    repo.trade.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_amulet_with_value_zero_cannot_be_sold() -> None:
    amulet = {"id": _ITEM, "value": 0, "type": "amulet", "rarity": "unique"}
    handlers, repo = _sell_handlers(economy=_economy(amulet, _NO_MODIFIER))

    with pytest.raises(ItemTransferValidationError):
        await _sell(handlers, 1)

    repo.trade.assert_not_awaited()


@pytest.mark.asyncio
async def test_sell_of_an_unknown_item_raises_node_not_found() -> None:
    economy = _economy(context=_NO_MODIFIER)
    economy.get_item = AsyncMock(return_value=None)
    handlers, repo = _sell_handlers(economy=economy)

    with pytest.raises(NodeNotFoundError):
        await _sell(handlers, 1)

    repo.trade.assert_not_awaited()


@pytest.mark.asyncio
async def test_sell_applies_the_location_and_world_modifiers() -> None:
    """Spice at the market in wartime: 120 x 1.125 = 135, so the NPC opens at 67."""
    handlers, repo = _handlers()
    await _sell(handlers, 67)
    assert repo.trade.await_args.kwargs["price"] == 67
    with pytest.raises(ItemTransferValidationError):
        await _sell(handlers, 68)


@pytest.mark.asyncio
async def test_sell_ignores_the_faction_discount() -> None:
    handlers, repo = _sell_handlers(economy=_economy(context=PriceContext(shares_faction=True)))
    await _sell(handlers, 60)
    assert repo.trade.await_args.kwargs["price"] == 60
    with pytest.raises(ItemTransferValidationError):
        await _sell(handlers, 61)



def test_the_buy_price_limit_is_the_currency_cap_5000() -> None:
    """A rare item of value 600 opens at 1050, so a buy accepts a price up to 5000 and no more."""
    assert BuyAction(npc_id=_NPC, item_id=_ITEM, price=5000).price == 5000
    with pytest.raises(ValueError):
        BuyAction(npc_id=_NPC, item_id=_ITEM, price=5001)


# ---------------------------------------------------------------------------
# Repository transaction steps (graph writers patched)
# ---------------------------------------------------------------------------


class _Calls:
    def __init__(self) -> None:
        self.order: list[str] = []
        self.kwargs: dict[str, dict[str, Any]] = {}


def _repo_with_tx(item_exists: bool = True) -> tuple[Neo4jPlayerTradeRepository, MagicMock]:
    result = MagicMock()
    result.single = AsyncMock(return_value={"id": _ITEM} if item_exists else None)
    tx = MagicMock()
    tx.run = AsyncMock(return_value=result)
    tx.commit = AsyncMock()
    tx.close = AsyncMock()
    tx.rollback = AsyncMock()
    session = MagicMock()
    session.begin_transaction = AsyncMock(return_value=tx)

    @asynccontextmanager
    async def _get_session():
        yield session

    db = MagicMock()
    db.connect = AsyncMock()
    db.get_session = _get_session
    settings = Settings(API_KEY_SECRET="local_dev_secret_change_this_2026")
    return Neo4jPlayerTradeRepository(graph_db=db, settings=settings), tx


def _patch_writers(monkeypatch: pytest.MonkeyPatch, owned: bool = True) -> _Calls:
    calls = _Calls()

    async def participants(tx: Any, **kw: Any) -> None:
        calls.order.append("participants")
        calls.kwargs["participants"] = kw

    async def possession(tx: Any, **kw: Any) -> bool:
        calls.order.append("possession")
        calls.kwargs["possession"] = kw
        return owned

    async def currency(tx: Any, **kw: Any) -> Any:
        calls.order.append("currency")
        calls.kwargs["currency"] = kw
        return MagicMock(source_balance=40, destination_balance=60)

    async def item(tx: Any, **kw: Any) -> Any:
        calls.order.append("item")
        calls.kwargs["item"] = kw
        return MagicMock()

    monkeypatch.setattr(repo_module, "require_participants", participants)
    monkeypatch.setattr(repo_module, "check_item_possession_in_tx", possession)
    monkeypatch.setattr(repo_module, "execute_currency_transfer_in_tx", currency)
    monkeypatch.setattr(repo_module, "execute_item_transfer_in_tx", item)
    return calls


async def _trade(repo: Neo4jPlayerTradeRepository, kind: str, price: int | None):
    return await repo.trade(
        action_id=_ACTION_ID, kind=kind, player_id=_PLAYER, npc_id=_NPC, item_id=_ITEM, price=price
    )


@pytest.mark.asyncio
async def test_buy_steps_order_and_directions(monkeypatch: pytest.MonkeyPatch) -> None:
    """buy: NPC owns the item, player pays the NPC, item goes NPC -> player; commits once."""
    calls = _patch_writers(monkeypatch)
    repo, tx = _repo_with_tx()

    balances = await _trade(repo, "buy", 25)

    assert calls.order == ["participants", "possession", "currency", "item"]
    assert calls.kwargs["participants"]["player_id"] == _PLAYER
    assert list(calls.kwargs["participants"]["npc_ids"]) == [_NPC]
    assert calls.kwargs["possession"]["player_id"] == _NPC
    assert calls.kwargs["possession"]["item_id"] == _ITEM
    assert calls.kwargs["possession"]["min_quantity"] == 1
    cur = calls.kwargs["currency"]
    assert (cur["source_id"], cur["destination_id"], cur["amount"]) == (_PLAYER, _NPC, 25)
    itm = calls.kwargs["item"]
    assert (itm["source_id"], itm["destination_id"], itm["item_id"], itm["quantity"]) == (
        _NPC,
        _PLAYER,
        _ITEM,
        1,
    )
    assert balances == (40, 60)
    tx.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_sell_steps_directions(monkeypatch: pytest.MonkeyPatch) -> None:
    """sell: player owns the item, NPC pays the player, item goes player -> NPC."""
    calls = _patch_writers(monkeypatch)
    repo, _ = _repo_with_tx()

    balances = await _trade(repo, "sell", 30)

    assert calls.kwargs["possession"]["player_id"] == _PLAYER
    cur = calls.kwargs["currency"]
    assert (cur["source_id"], cur["destination_id"], cur["amount"]) == (_NPC, _PLAYER, 30)
    itm = calls.kwargs["item"]
    assert (itm["source_id"], itm["destination_id"]) == (_PLAYER, _NPC)
    assert balances == (60, 40)


@pytest.mark.asyncio
async def test_give_item_skips_currency(monkeypatch: pytest.MonkeyPatch) -> None:
    """give_item: no currency transfer, item goes player -> NPC, returns None."""
    calls = _patch_writers(monkeypatch)
    repo, _ = _repo_with_tx()

    assert await _trade(repo, "give_item", None) is None

    assert calls.order == ["participants", "possession", "item"]
    assert calls.kwargs["possession"]["player_id"] == _PLAYER
    itm = calls.kwargs["item"]
    assert (itm["source_id"], itm["destination_id"]) == (_PLAYER, _NPC)


@pytest.mark.asyncio
@pytest.mark.parametrize("kind,price", [("buy", 25), ("sell", 25), ("give_item", None)])
async def test_idempotency_fields_and_kind(
    monkeypatch: pytest.MonkeyPatch, kind: str, price: int | None
) -> None:
    """request_id and idempotency_key are the action id; scope is action:{id}; kind is the type."""
    calls = _patch_writers(monkeypatch)
    repo, _ = _repo_with_tx()

    await _trade(repo, kind, price)

    itm = calls.kwargs["item"]
    assert itm["request_id"] == str(_ACTION_ID)
    assert itm["idempotency_key"] == str(_ACTION_ID)
    assert itm["transfer_kind"] == kind
    if kind != "give_item":
        cur = calls.kwargs["currency"]
        assert cur["request_id"] == str(_ACTION_ID)
        assert cur["idempotency_key"] == str(_ACTION_ID)
        assert cur["session_scope"] == f"action:{_ACTION_ID}"
        assert cur["transfer_kind"] == kind


@pytest.mark.asyncio
async def test_unknown_item_raises_before_any_write(monkeypatch: pytest.MonkeyPatch) -> None:
    """A missing Item node raises NodeNotFoundError and nothing is written or committed."""
    calls = _patch_writers(monkeypatch)
    repo, tx = _repo_with_tx(item_exists=False)

    with pytest.raises(NodeNotFoundError) as exc_info:
        await _trade(repo, "buy", 25)

    assert exc_info.value.node_id == _ITEM
    assert "currency" not in calls.order and "item" not in calls.order
    tx.commit.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("kind,price", [("buy", 25), ("sell", 25), ("give_item", None)])
async def test_giver_not_owning_item_raises_item_not_owned(
    monkeypatch: pytest.MonkeyPatch, kind: str, price: int | None
) -> None:
    """A giver without the item raises ItemTransferValidationError(ITEM_NOT_OWNED); no write runs."""
    calls = _patch_writers(monkeypatch, owned=False)
    repo, tx = _repo_with_tx()

    with pytest.raises(ItemTransferValidationError) as exc_info:
        await _trade(repo, kind, price)

    assert exc_info.value.code == "ITEM_NOT_OWNED"
    assert "currency" not in calls.order and "item" not in calls.order
    tx.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_insufficient_funds_propagates_and_does_not_commit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A currency failure stops the item transfer and the commit."""
    calls = _patch_writers(monkeypatch)

    async def broke(tx: Any, **kw: Any) -> Any:
        raise CurrencyInsufficientFundsError(source_id=_PLAYER, amount=25, available_balance=1)

    monkeypatch.setattr(repo_module, "execute_currency_transfer_in_tx", broke)
    repo, tx = _repo_with_tx()

    with pytest.raises(CurrencyInsufficientFundsError):
        await _trade(repo, "buy", 25)

    assert "item" not in calls.order
    tx.commit.assert_not_awaited()


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------


def test_buy_and_dialogue_share_one_negotiation_store() -> None:
    """The buy handler reads the store the dialogue handler writes: the one in api/dependencies.py."""
    from npc_engine.api import dependencies
    from npc_engine.api.dependencies_advanced import get_negotiation_store as advanced_store
    from npc_engine.api.dependencies_engines.action import get_action_service

    get_action_service.cache_clear()
    try:
        buy = get_action_service()._handlers["buy"]
        assert buy.__self__._negotiation_store is dependencies.get_negotiation_store()
        assert advanced_store() is dependencies.get_negotiation_store()
    finally:
        get_action_service.cache_clear()


def test_action_service_registers_trade_handlers() -> None:
    """The singleton ActionService has handlers for buy, sell and give_item."""
    from npc_engine.api.dependencies_engines.action import get_action_service

    get_action_service.cache_clear()
    try:
        service = get_action_service()
        for kind in ("buy", "sell", "give_item"):
            assert kind in service._handlers
    finally:
        get_action_service.cache_clear()
