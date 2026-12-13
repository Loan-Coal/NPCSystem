"""
Layer: engines
Purpose: Unit tests for TradeOffers (T47.4): every priced item is listed, unpriced ones are not,
         unknown characters raise, and listing writes nothing.
Does NOT: perform Neo4j I/O; the economy and trade repositories are fakes.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from npc_engine.engines.economy.pricing_engine import PricingEngine
from npc_engine.engines.economy.pricing_rules_loader import load_pricing_rules
from npc_engine.engines.economy.trade_offers import TradeOffers
from npc_engine.engines.interaction.negotiation_store import NegotiationStore
from npc_engine.graph.economy.pricing_queries import PriceContext
from npc_engine.graph.repositories.player_trade_repository import Neo4jPlayerTradeRepository
from npc_engine.utils.errors import NodeNotFoundError

_RULES_PATH = (
    Path(__file__).resolve().parent.parent.parent.parent
    / "src" / "npc_engine" / "engines" / "economy" / "pricing_rules.yaml"
)
_NPC = "npc-offers-1"
_PLAYER = "player-offers-1"


def _item(n: int, value: int = 40) -> dict[str, Any]:
    return {"id": f"item-{n}", "name": f"Item {n}", "value": value, "type": "trinket", "rarity": "common"}


class _Economy:
    def __init__(self, inventories: dict[str, list[dict[str, Any]]]) -> None:
        self._inventories = inventories
        self.get_price_context = AsyncMock(return_value=PriceContext())

    async def list_inventory(self, *, character_id: str) -> list[dict[str, Any]] | None:
        return self._inventories.get(character_id)

    async def get_item(self, *, item_id: str) -> dict[str, Any] | None:
        return next((i for inv in self._inventories.values() for i in inv if i["id"] == item_id), None)


def _offers(
    inventories: dict[str, list[dict[str, Any]]], npc_balance: int = 1000
) -> tuple[TradeOffers, MagicMock]:
    repo = MagicMock(spec=Neo4jPlayerTradeRepository)
    repo.get_balance = AsyncMock(return_value=npc_balance)
    repo.trade = AsyncMock()
    offers = TradeOffers(
        economy=_Economy(inventories),
        repository=repo,
        negotiation_store=NegotiationStore(),
        pricing_engine=PricingEngine(load_pricing_rules(_RULES_PATH)),
        world_id="world-offers",
    )
    return offers, repo


@pytest.mark.asyncio
async def test_every_priced_item_is_listed_not_just_the_five_that_fit_in_the_prompt() -> None:
    """An NPC with eight priced items and a player with seven: all of them are listed."""
    offers, _ = _offers({_NPC: [_item(n) for n in range(8)], _PLAYER: [_item(n) for n in range(10, 17)]})

    result = await offers.for_player(npc_id=_NPC, player_id=_PLAYER)

    assert sorted(o.item_id for o in result.for_sale) == sorted(f"item-{n}" for n in range(8))
    assert len(result.would_buy) == 7


@pytest.mark.asyncio
async def test_an_item_with_no_value_is_not_listed() -> None:
    """The amulet of value 0 has no price, so it is on neither list."""
    offers, _ = _offers({_NPC: [_item(1), _item(2, value=0)], _PLAYER: [_item(3, value=0)]})

    result = await offers.for_player(npc_id=_NPC, player_id=_PLAYER)

    assert [o.item_id for o in result.for_sale] == ["item-1"]
    assert result.would_buy == []


@pytest.mark.asyncio
async def test_an_npc_with_no_coins_would_buy_nothing() -> None:
    """With a balance of 0 the NPC pays for nothing, but still sells."""
    offers, _ = _offers({_NPC: [_item(1)], _PLAYER: [_item(2)]}, npc_balance=0)

    result = await offers.for_player(npc_id=_NPC, player_id=_PLAYER)

    assert len(result.for_sale) == 1
    assert result.would_buy == []


@pytest.mark.asyncio
@pytest.mark.parametrize("missing", [_NPC, _PLAYER])
async def test_an_unknown_npc_or_player_raises_node_not_found(missing: str) -> None:
    """A character that does not exist raises NodeNotFoundError."""
    inventories = {_NPC: [_item(1)], _PLAYER: [_item(2)]}
    del inventories[missing]
    offers, _ = _offers(inventories)

    with pytest.raises(NodeNotFoundError):
        await offers.for_player(npc_id=_NPC, player_id=_PLAYER)


@pytest.mark.asyncio
async def test_listing_reads_only() -> None:
    """Listing prices moves no item and no coin."""
    offers, repo = _offers({_NPC: [_item(1)], _PLAYER: [_item(2)]})

    await offers.for_player(npc_id=_NPC, player_id=_PLAYER)

    repo.trade.assert_not_awaited()
