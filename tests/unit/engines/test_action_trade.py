"""
Layer: engines
Purpose: Unit tests for the buy, sell and give_item actions: handler result shapes,
         repository call arguments, the transaction step order and its failures,
         and registration in the ActionService.
Does NOT: perform Neo4j I/O; the transaction and the graph writers are stubbed.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest

from npc_engine.config import Settings
from npc_engine.engines.action.models import BalancePair, BuyAction, GiveItemAction, SellAction
from npc_engine.engines.action.trade_handlers import TradeHandlers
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


def _handlers(returns: tuple[int, int] | None = (40, 60), raises: Exception | None = None):
    repo = MagicMock(spec=Neo4jPlayerTradeRepository)
    repo.trade = AsyncMock(return_value=returns, side_effect=raises)
    return TradeHandlers(repository=repo), repo


# ---------------------------------------------------------------------------
# Handlers
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["buy", "sell"])
async def test_buy_and_sell_return_balances_and_forward_price(kind: str) -> None:
    """buy and sell pass the price to the repository and return (player, npc) balances."""
    handlers, repo = _handlers(returns=(40, 60))
    action = {"buy": BuyAction, "sell": SellAction}[kind](npc_id=_NPC, item_id=_ITEM, price=25)
    result = await getattr(handlers, kind)(_ACTION_ID, _PLAYER, action)

    assert result.action_id == _ACTION_ID
    assert result.type == kind
    assert result.balances == BalancePair(player=40, npc=60)
    repo.trade.assert_awaited_once_with(
        action_id=_ACTION_ID, kind=kind, player_id=_PLAYER, npc_id=_NPC, item_id=_ITEM, price=25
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
        CurrencyInsufficientFundsError(source_id=_PLAYER, amount=25, available_balance=1),
    ],
)
async def test_handler_propagates_repository_errors(error: Exception) -> None:
    """Domain errors from the repository reach the caller unchanged."""
    handlers, _ = _handlers(raises=error)
    with pytest.raises(type(error)):
        await handlers.buy(_ACTION_ID, _PLAYER, BuyAction(npc_id=_NPC, item_id=_ITEM, price=25))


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
