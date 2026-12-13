"""
Layer: graph
Purpose: Integration tests for the buy, sell and give_item actions against a real Neo4j:
         all three types, a buyer short of money, an item the giver does not own,
         an item with no price, a price below the game's, a bargained price, and the same action id twice.
         The repeated action id goes through ActionService, which owns deduplication.
Does NOT: test HTTP routing.

Dependencies injected: eval-stack Neo4j via NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD.
"""

from __future__ import annotations

import os
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from neo4j import AsyncDriver, AsyncGraphDatabase

from pathlib import Path

from npc_engine.config import Settings
from npc_engine.engines.action.action_service import ActionService
from npc_engine.engines.action.models import (
    ActionRequest,
    BalancePair,
    BuyAction,
    GiveItemAction,
    SellAction,
)
from npc_engine.engines.action.trade_handlers import TradeHandlers
from npc_engine.engines.economy.pricing_engine import PricingEngine
from npc_engine.engines.economy.pricing_rules_loader import load_pricing_rules
from npc_engine.engines.idempotency.service import IdempotencyService
from npc_engine.engines.interaction.negotiation_store import NegotiationSession, NegotiationStore
from npc_engine.graph.infra.db import GraphDB
from npc_engine.graph.repositories.economy_repository import Neo4jEconomyRepository
from npc_engine.graph.repositories.idempotency_repository import Neo4jIdempotencyRepository
from npc_engine.graph.repositories.player_trade_repository import Neo4jPlayerTradeRepository
from npc_engine.utils.errors import (
    CurrencyInsufficientFundsError,
    ItemTransferValidationError,
    NodeNotFoundError,
)


def _creds() -> tuple[str, str, str] | None:
    uri = os.getenv("NEO4J_URI", "")
    user = os.getenv("NEO4J_USER", "")
    password = os.getenv("NEO4J_PASSWORD", "")
    return (uri, user, password) if uri and user and password else None


_RULES_PATH = (
    Path(__file__).resolve().parent.parent.parent
    / "src" / "npc_engine" / "engines" / "economy" / "pricing_rules.yaml"
)


def _settings() -> Settings:
    creds = _creds()
    if creds is None:
        pytest.skip("NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD required for integration tests")
    uri, user, password = creds
    return Settings(
        API_KEY_SECRET="local_dev_secret_change_this_2026",
        NEO4J_URI=uri,
        NEO4J_USER=user,
        NEO4J_PASSWORD=password,
    )


def _handlers(store: NegotiationStore | None = None) -> TradeHandlers:
    settings = _settings()
    graph_db = GraphDB(settings)
    return TradeHandlers(
        repository=Neo4jPlayerTradeRepository(graph_db=graph_db, settings=settings),
        negotiation_store=store if store is not None else NegotiationStore(),
        economy=Neo4jEconomyRepository(graph_db),
        pricing_engine=PricingEngine(load_pricing_rules(_RULES_PATH)),
        world_id=f"no-such-world-{uuid4().hex[:8]}",
    )


def _action_service() -> ActionService:
    """Build ActionService as the app does: Neo4j idempotency records around the real buy handler."""
    settings = _settings()
    return ActionService(
        idempotency=IdempotencyService(
            settings=settings, store=Neo4jIdempotencyRepository(graph_db=GraphDB(settings))
        ),
        handlers={"buy": _handlers().buy},
    )


@pytest_asyncio.fixture
async def world():
    """Seed a player (100 coins), an NPC (100 coins) and one item worth 10 (sold from 15, bought from 5 up to 9); yield ids and the driver."""
    creds = _creds()
    if creds is None:
        pytest.skip("NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD required for integration tests")
    uri, user, password = creds
    drv: AsyncDriver = AsyncGraphDatabase.driver(uri, auth=(user, password))
    suffix = uuid4().hex[:8]
    ids = {"player": f"tr-player-{suffix}", "npc": f"tr-npc-{suffix}", "item": f"tr-item-{suffix}"}
    async with drv.session() as s:
        await s.run(
            "CREATE (:Character {id: $p, is_active: true, is_player: true, currency_balance: 100}),"
            " (:Character {id: $n, is_active: true, is_player: false, currency_balance: 100}),"
            " (:Item {id: $i, name: 'Trade Test Item', value: 10})",
            p=ids["player"],
            n=ids["npc"],
            i=ids["item"],
        )
    yield drv, ids
    async with drv.session() as s:
        await s.run(
            "MATCH (n) WHERE n.id IN $ids OR n.id STARTS WITH $item_prefix DETACH DELETE n",
            ids=[ids["player"], ids["npc"], ids["item"]],
            item_prefix=ids["item"],
        )
    await drv.close()


async def _give_ownership(drv: AsyncDriver, owner: str, item: str) -> None:
    async with drv.session() as s:
        await s.run(
            "MATCH (c:Character {id: $c}), (i:Item {id: $i}) MERGE (c)-[:OWNS {acquired_at: 0}]->(i)",
            c=owner,
            i=item,
        )


async def _owners(drv: AsyncDriver, item: str) -> set[str]:
    async with drv.session() as s:
        result = await s.run(
            "MATCH (c:Character)-[:OWNS]->(:Item {id: $i}) RETURN c.id AS id", i=item
        )
        return {r["id"] async for r in result}


async def _balance(drv: AsyncDriver, character: str) -> int:
    async with drv.session() as s:
        result = await s.run(
            "MATCH (c:Character {id: $c}) RETURN c.currency_balance AS b", c=character
        )
        return int((await result.single())["b"])


@pytest.mark.asyncio
@pytest.mark.integration
async def test_buy_moves_item_and_money(world) -> None:
    """buy: the NPC's item goes to the player and the price goes to the NPC."""
    drv, ids = world
    await _give_ownership(drv, ids["npc"], ids["item"])

    result = await _handlers().buy(
        uuid4(), ids["player"], BuyAction(npc_id=ids["npc"], item_id=ids["item"], price=30)
    )

    assert result.type == "buy"
    assert result.balances == BalancePair(player=70, npc=130)
    assert await _owners(drv, ids["item"]) == {ids["player"]}
    assert await _balance(drv, ids["player"]) == 70
    assert await _balance(drv, ids["npc"]) == 130


@pytest.mark.asyncio
@pytest.mark.integration
async def test_sell_moves_item_and_money(world) -> None:
    """sell: the player's item goes to the NPC and the NPC pays the player."""
    drv, ids = world
    await _give_ownership(drv, ids["player"], ids["item"])

    result = await _handlers().sell(
        uuid4(), ids["player"], SellAction(npc_id=ids["npc"], item_id=ids["item"], price=5)
    )

    assert result.type == "sell"
    assert result.balances == BalancePair(player=105, npc=95)
    assert await _owners(drv, ids["item"]) == {ids["npc"]}
    assert await _balance(drv, ids["player"]) == 105
    assert await _balance(drv, ids["npc"]) == 95


@pytest.mark.asyncio
@pytest.mark.integration
async def test_give_item_moves_item_only(world) -> None:
    """give_item: the item moves to the NPC, balances stay, and no balances are returned."""
    drv, ids = world
    await _give_ownership(drv, ids["player"], ids["item"])

    result = await _handlers().give_item(
        uuid4(), ids["player"], GiveItemAction(npc_id=ids["npc"], item_id=ids["item"])
    )

    assert result.type == "give_item"
    assert result.balances is None
    assert await _owners(drv, ids["item"]) == {ids["npc"]}
    assert await _balance(drv, ids["player"]) == 100
    assert await _balance(drv, ids["npc"]) == 100


@pytest.mark.asyncio
@pytest.mark.integration
async def test_buyer_short_of_money_moves_nothing(world) -> None:
    """A price above the player's balance raises and leaves item and balances untouched."""
    drv, ids = world
    await _give_ownership(drv, ids["npc"], ids["item"])

    with pytest.raises(CurrencyInsufficientFundsError):
        await _handlers().buy(
            uuid4(), ids["player"], BuyAction(npc_id=ids["npc"], item_id=ids["item"], price=101)
        )

    assert await _owners(drv, ids["item"]) == {ids["npc"]}
    assert await _balance(drv, ids["player"]) == 100
    assert await _balance(drv, ids["npc"]) == 100


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.parametrize("kind", ["buy", "sell", "give_item"])
async def test_giver_not_owning_item_raises_and_moves_nothing(world, kind: str) -> None:
    """The giver (NPC for buy, player otherwise) lacks the item: ITEM_NOT_OWNED, no movement."""
    drv, ids = world
    other = ids["player"] if kind == "buy" else ids["npc"]
    await _give_ownership(drv, other, ids["item"])
    handlers = _handlers()

    with pytest.raises(ItemTransferValidationError) as exc_info:
        if kind == "buy":
            await handlers.buy(
                uuid4(), ids["player"], BuyAction(npc_id=ids["npc"], item_id=ids["item"], price=30)
            )
        elif kind == "sell":
            await handlers.sell(
                uuid4(), ids["player"], SellAction(npc_id=ids["npc"], item_id=ids["item"], price=5)
            )
        else:
            await handlers.give_item(
                uuid4(), ids["player"], GiveItemAction(npc_id=ids["npc"], item_id=ids["item"])
            )

    assert exc_info.value.code == "ITEM_NOT_OWNED"
    assert await _owners(drv, ids["item"]) == {other}
    assert await _balance(drv, ids["player"]) == 100
    assert await _balance(drv, ids["npc"]) == 100


@pytest.mark.asyncio
@pytest.mark.integration
async def test_unknown_item_raises_node_not_found(world) -> None:
    """An item id with no Item node raises NodeNotFoundError, and no money moves."""
    drv, ids = world

    with pytest.raises(NodeNotFoundError):
        await _handlers().buy(
            uuid4(), ids["player"], BuyAction(npc_id=ids["npc"], item_id="no-such-item", price=30)
        )

    assert await _balance(drv, ids["player"]) == 100
    assert await _balance(drv, ids["npc"]) == 100


@pytest.mark.asyncio
@pytest.mark.integration
async def test_same_action_id_twice_moves_once(world) -> None:
    """Sending the same buy twice returns the first result again: money and item move once."""
    drv, ids = world
    await _give_ownership(drv, ids["npc"], ids["item"])
    service = _action_service()
    action_id: UUID = uuid4()
    request = ActionRequest(
        action_id=action_id,
        player_id=ids["player"],
        action=BuyAction(npc_id=ids["npc"], item_id=ids["item"], price=30),
    )

    first = await service.execute(request)
    second = await service.execute(request)

    assert second == first
    assert await _balance(drv, ids["player"]) == 70
    assert await _balance(drv, ids["npc"]) == 130
    assert await _owners(drv, ids["item"]) == {ids["player"]}
    async with drv.session() as s:
        result = await s.run(
            "MATCH (:Character {id: $p})-[t:TRANSFERRED_TO]->() "
            "WHERE t.idempotency_key = $k RETURN count(t) AS n",
            p=ids["player"],
            k=str(action_id),
        )
        assert (await result.single())["n"] == 1


@pytest.mark.asyncio
@pytest.mark.integration
async def test_buy_below_the_games_price_is_refused_and_moves_nothing(world) -> None:
    """The item is worth 10 and opens at 15: 14 is PRICE_TOO_LOW, 15 buys it."""
    drv, ids = world
    await _give_ownership(drv, ids["npc"], ids["item"])
    handlers = _handlers()

    with pytest.raises(ItemTransferValidationError) as exc_info:
        await handlers.buy(
            uuid4(), ids["player"], BuyAction(npc_id=ids["npc"], item_id=ids["item"], price=14)
        )

    assert exc_info.value.code == "PRICE_TOO_LOW"
    assert await _owners(drv, ids["item"]) == {ids["npc"]}
    assert await _balance(drv, ids["player"]) == 100

    await handlers.buy(
        uuid4(), ids["player"], BuyAction(npc_id=ids["npc"], item_id=ids["item"], price=15)
    )
    assert await _owners(drv, ids["item"]) == {ids["player"]}
    assert await _balance(drv, ids["player"]) == 85


@pytest.mark.asyncio
@pytest.mark.integration
async def test_bargained_threshold_lowers_the_price_and_the_session_is_cleared(world) -> None:
    """A session for this player, NPC and item with threshold 12 accepts 12, then the session is gone."""
    drv, ids = world
    await _give_ownership(drv, ids["npc"], ids["item"])
    store = NegotiationStore()
    store.put(ids["player"], NegotiationSession(
        item_id=ids["item"], item_type="unknown", seller_id=ids["npc"], center_price=15, lowest_price=11,
        threshold=12, current_offer=None, moves=(), status="open", accumulated_band=0.2,
    ))

    await _handlers(store).buy(
        uuid4(), ids["player"], BuyAction(npc_id=ids["npc"], item_id=ids["item"], price=12)
    )

    assert await _balance(drv, ids["player"]) == 88
    assert store.get(ids["player"]) is None


@pytest.mark.asyncio
@pytest.mark.integration
async def test_item_with_value_zero_cannot_be_bought(world) -> None:
    """An item worth 0 has no price: NOT_FOR_SALE, the item and the money stay."""
    drv, ids = world
    await _give_ownership(drv, ids["npc"], ids["item"])
    async with drv.session() as s:
        await s.run("MATCH (i:Item {id: $i}) SET i.value = 0", i=ids["item"])

    with pytest.raises(ItemTransferValidationError) as exc_info:
        await _handlers().buy(
            uuid4(), ids["player"], BuyAction(npc_id=ids["npc"], item_id=ids["item"], price=100)
        )

    assert exc_info.value.code == "NOT_FOR_SALE"
    assert await _owners(drv, ids["item"]) == {ids["npc"]}
    assert await _balance(drv, ids["player"]) == 100


async def _set_balance(drv: AsyncDriver, character: str, balance: int) -> None:
    async with drv.session() as s:
        await s.run("MATCH (c:Character {id: $c}) SET c.currency_balance = $b", c=character, b=balance)


@pytest.mark.asyncio
@pytest.mark.integration
async def test_sell_above_the_opening_offer_is_refused_and_moves_nothing(world) -> None:
    """The item is worth 10 and the NPC opens at 5: 6 is PRICE_TOO_HIGH, 5 sells it."""
    drv, ids = world
    await _give_ownership(drv, ids["player"], ids["item"])
    handlers = _handlers()

    with pytest.raises(ItemTransferValidationError) as exc_info:
        await handlers.sell(
            uuid4(), ids["player"], SellAction(npc_id=ids["npc"], item_id=ids["item"], price=6)
        )

    assert exc_info.value.code == "PRICE_TOO_HIGH"
    assert await _owners(drv, ids["item"]) == {ids["player"]}
    assert await _balance(drv, ids["player"]) == 100
    assert await _balance(drv, ids["npc"]) == 100

    await handlers.sell(
        uuid4(), ids["player"], SellAction(npc_id=ids["npc"], item_id=ids["item"], price=5)
    )
    assert await _owners(drv, ids["item"]) == {ids["npc"]}


@pytest.mark.asyncio
@pytest.mark.integration
async def test_bargained_selling_threshold_raises_the_price_and_the_session_is_cleared(world) -> None:
    """A selling session with threshold 9 accepts 9 and refuses 10; afterwards the session is gone."""
    drv, ids = world
    await _give_ownership(drv, ids["player"], ids["item"])
    store = NegotiationStore()
    store.put(ids["player"], NegotiationSession(
        item_id=ids["item"], item_type="unknown", seller_id=ids["npc"], center_price=5, lowest_price=9,
        threshold=9, current_offer=None, moves=(), status="open", accumulated_band=0.0, direction="sell",
    ))
    handlers = _handlers(store)

    with pytest.raises(ItemTransferValidationError) as exc_info:
        await handlers.sell(
            uuid4(), ids["player"], SellAction(npc_id=ids["npc"], item_id=ids["item"], price=10)
        )
    assert exc_info.value.code == "PRICE_TOO_HIGH"

    await handlers.sell(
        uuid4(), ids["player"], SellAction(npc_id=ids["npc"], item_id=ids["item"], price=9)
    )

    assert await _balance(drv, ids["player"]) == 109
    assert await _balance(drv, ids["npc"]) == 91
    assert store.get(ids["player"]) is None


@pytest.mark.asyncio
@pytest.mark.integration
async def test_an_npc_never_pays_more_than_it_has(world) -> None:
    """With 4 coins the NPC pays at most 4 for an item worth 10; with none it buys nothing."""
    drv, ids = world
    await _give_ownership(drv, ids["player"], ids["item"])
    await _set_balance(drv, ids["npc"], 4)
    handlers = _handlers()

    with pytest.raises(ItemTransferValidationError) as exc_info:
        await handlers.sell(
            uuid4(), ids["player"], SellAction(npc_id=ids["npc"], item_id=ids["item"], price=5)
        )
    assert exc_info.value.code == "PRICE_TOO_HIGH"

    await _set_balance(drv, ids["npc"], 0)
    with pytest.raises(ItemTransferValidationError):
        await handlers.sell(
            uuid4(), ids["player"], SellAction(npc_id=ids["npc"], item_id=ids["item"], price=1)
        )

    assert await _owners(drv, ids["item"]) == {ids["player"]}
    assert await _balance(drv, ids["player"]) == 100
    assert await _balance(drv, ids["npc"]) == 0

    await _set_balance(drv, ids["npc"], 4)
    await handlers.sell(
        uuid4(), ids["player"], SellAction(npc_id=ids["npc"], item_id=ids["item"], price=4)
    )
    assert await _balance(drv, ids["npc"]) == 0
    assert await _balance(drv, ids["player"]) == 104


@pytest.mark.asyncio
@pytest.mark.integration
async def test_item_with_value_zero_cannot_be_sold(world) -> None:
    """The quest amulet has value 0: the NPC will not pay for it and nothing moves."""
    drv, ids = world
    await _give_ownership(drv, ids["player"], ids["item"])
    async with drv.session() as s:
        await s.run("MATCH (i:Item {id: $i}) SET i.value = 0", i=ids["item"])

    with pytest.raises(ItemTransferValidationError):
        await _handlers().sell(
            uuid4(), ids["player"], SellAction(npc_id=ids["npc"], item_id=ids["item"], price=1)
        )

    assert await _owners(drv, ids["item"]) == {ids["player"]}
    assert await _balance(drv, ids["player"]) == 100
    assert await _balance(drv, ids["npc"]) == 100
