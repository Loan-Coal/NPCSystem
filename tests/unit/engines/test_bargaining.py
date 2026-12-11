"""
Layer: engines
Purpose: Unit tests for bargaining during dialogue (DEC-403): the band moves with friendly turns,
         propose_trade opens a session only for an item on sale, and nothing the model invents
         (price, move, amount, item type, unknown item) reaches the store.
Does NOT: touch Neo4j, the LLM or HTTP.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, AsyncIterator
from unittest.mock import AsyncMock

import pytest

from npc_engine.api.schemas import DialogueRequest
from npc_engine.engines.dialogue.bargaining import SaleTerms, update_bargain
from npc_engine.engines.dialogue.dialogue_handler import DialogueHandler
from npc_engine.engines.dialogue.dialogue_models import ActionModel
from npc_engine.engines.dialogue.session_store import SessionStore
from npc_engine.engines.economy.pricing_engine import PriceRange
from npc_engine.engines.interaction.models import STATUS_OPEN
from npc_engine.engines.interaction.negotiation_store import NegotiationStore
from npc_engine.engines.llm_config_models import (
    EngineFallbackPolicy,
    EngineModelConfig,
    EngineModelParams,
    EnginePromptRef,
    EngineTimeoutsMs,
)
from npc_engine.scheduler.game_clock import GameClock
from npc_engine.services.moderation import build_input_check, build_output_check

_PLAYER = "player_1"
_NPC = "aldric_merchant"
_SPICE = "spice_bundle"
_RING = "players_ring"
_TERMS = {
    _SPICE: SaleTerms(item_type="spice", prices=PriceRange(opening=202, lowest=148)),
    "iron_sword": SaleTerms(item_type="weapon", prices=PriceRange(opening=300, lowest=220)),
    # An item the player owns: the NPC offers 60 and goes up to 108 (`lowest` holds the limit the bargain moves to).
    _RING: SaleTerms(item_type="ring", prices=PriceRange(opening=60, lowest=108), direction="sell"),
}


def _propose(target: str | None, parameters: dict[str, Any] | None = None) -> ActionModel:
    return ActionModel(type="propose_trade", target_id=target, parameters=parameters or {})


def _speak() -> ActionModel:
    return ActionModel(type="speak", target_id=None, parameters={})


def _turn(store: NegotiationStore, action: ActionModel, trust: int = 0, affection: int = 0, npc: str = _NPC) -> None:
    update_bargain(
        store=store, player_id=_PLAYER, npc_id=npc, action=action,
        trust=trust, affection=affection, sale_terms=_TERMS,
    )


# ---------------------------------------------------------------------------
# update_bargain
# ---------------------------------------------------------------------------


def test_propose_trade_for_an_item_on_sale_opens_a_session_at_the_graph_prices() -> None:
    """The session opens at the opening price, with the lowest price from the ranges and the type from the graph."""
    store = NegotiationStore()
    _turn(store, _propose(_SPICE))

    session = store.get(_PLAYER)
    assert session is not None
    assert (session.item_id, session.item_type, session.seller_id) == (_SPICE, "spice", _NPC)
    assert (session.center_price, session.lowest_price, session.threshold) == (202, 148, 202)
    assert session.status == STATUS_OPEN


def test_opening_turn_does_not_also_move_the_band() -> None:
    """The turn that opens a bargain keeps the opening price even when it was friendly."""
    store = NegotiationStore()
    _turn(store, _propose(_SPICE), trust=15, affection=15)

    assert store.get(_PLAYER).threshold == 202


def test_enough_friendly_turns_bring_the_price_to_148_and_no_lower() -> None:
    """Friendly turns lower the asking price step by step to the lowest price, and stop there."""
    store = NegotiationStore()
    _turn(store, _propose(_SPICE))
    thresholds = []
    for _ in range(8):
        _turn(store, _speak(), trust=15, affection=10)
        thresholds.append(store.get(_PLAYER).threshold)

    assert thresholds[0] < 202
    assert thresholds == sorted(thresholds, reverse=True)
    assert thresholds[-1] == 148


def test_hostile_turns_do_not_raise_the_price_above_the_opening() -> None:
    """The band never goes below zero: an unfriendly turn leaves the opening price."""
    store = NegotiationStore()
    _turn(store, _propose(_SPICE))
    _turn(store, _speak(), trust=-15, affection=-15)

    assert store.get(_PLAYER).threshold == 202


def test_a_turn_without_a_session_or_a_proposal_opens_nothing() -> None:
    """Plain dialogue with no open bargain leaves the store empty, whatever the deltas."""
    store = NegotiationStore()
    _turn(store, _speak(), trust=15, affection=15)

    assert store.get(_PLAYER) is None


@pytest.mark.parametrize("target", ["not_on_sale", None, "amulet_of_ages"])
def test_propose_trade_for_an_item_not_on_sale_opens_nothing(target: str | None) -> None:
    """A target the NPC does not sell, or no target, is ignored."""
    store = NegotiationStore()
    _turn(store, _propose(target))

    assert store.get(_PLAYER) is None


def test_other_action_types_do_not_open_a_session_even_for_an_item_on_sale() -> None:
    """Only propose_trade opens a bargain."""
    store = NegotiationStore()
    _turn(store, ActionModel(type="give_item", target_id=_SPICE, parameters={}))

    assert store.get(_PLAYER) is None


def test_model_invented_parameters_never_reach_the_session() -> None:
    """A made-up item type, price, move or amount changes nothing: no move is recorded, no offer, no price."""
    store = NegotiationStore()
    _turn(store, _propose(_SPICE, {
        "item_type": "junk", "move": "currency_offer", "amount": 1,
        "price": 1, "opening": 1, "lowest": 1, "threshold": 1,
    }))

    session = store.get(_PLAYER)
    assert session is not None
    assert session.item_type == "spice"
    assert session.moves == ()
    assert session.current_offer is None
    assert (session.center_price, session.lowest_price, session.threshold) == (202, 148, 202)
    assert session.status == STATUS_OPEN


def test_model_invented_defer_payment_does_not_accept_the_trade() -> None:
    """A made-up defer_payment move would accept the sale; it must leave the session open."""
    store = NegotiationStore()
    _turn(store, _propose(_SPICE, {"move": "defer_payment"}))

    assert store.get(_PLAYER).status == STATUS_OPEN


def test_open_session_is_not_replaced_by_a_new_proposal() -> None:
    """With a session open, the turn moves the band and a proposal for another item does not replace it."""
    store = NegotiationStore()
    _turn(store, _propose(_SPICE))
    _turn(store, _propose("iron_sword"), trust=10)

    session = store.get(_PLAYER)
    assert session.item_id == _SPICE
    assert session.threshold < 202


def test_session_with_another_npc_is_not_moved_by_this_npcs_turn() -> None:
    """The band moves only for a session with the NPC the player is talking to."""
    store = NegotiationStore()
    _turn(store, _propose(_SPICE), npc="other_merchant")
    before = store.get(_PLAYER)
    _turn(store, _speak(), trust=15, affection=15)

    assert store.get(_PLAYER) == before


# ---------------------------------------------------------------------------
# update_bargain when the player sells: the direction comes from who owns the item
# ---------------------------------------------------------------------------


def _sell_session(store: NegotiationStore):
    _turn(store, _propose(_RING))
    return store.get(_PLAYER)


def test_propose_trade_for_the_players_item_opens_a_selling_session_at_the_offer() -> None:
    session = _sell_session(NegotiationStore())

    assert session is not None
    assert session.direction == "sell"
    assert (session.item_id, session.item_type, session.seller_id) == (_RING, "ring", _NPC)
    assert (session.center_price, session.lowest_price, session.threshold) == (60, 108, 60)
    assert session.status == STATUS_OPEN


def test_an_item_the_npc_sells_opens_a_buying_session() -> None:
    store = NegotiationStore()
    _turn(store, _propose(_SPICE))

    assert store.get(_PLAYER).direction == "buy"


def test_the_turn_that_opens_a_selling_bargain_does_not_also_move_it() -> None:
    store = NegotiationStore()
    _turn(store, _propose(_RING), trust=15, affection=15)

    assert store.get(_PLAYER).threshold == 60


def test_friendly_turns_raise_the_offer_to_108_in_seven_turns_and_no_higher() -> None:
    """Seven turns of trust +5 and affection +5 buy a common item down its whole range; selling takes as many."""
    store = NegotiationStore()
    _sell_session(store)
    offers = []
    for _ in range(9):
        _turn(store, _speak(), trust=5, affection=5)
        offers.append(store.get(_PLAYER).threshold)

    assert offers[0] > 60
    assert offers == sorted(offers)
    assert offers[5] < 108
    assert offers[6] == 108
    assert offers[-1] == 108
    assert all(isinstance(offer, int) for offer in offers)


def test_rude_turns_take_the_offer_back_but_never_below_the_opening_price() -> None:
    store = NegotiationStore()
    _sell_session(store)
    for _ in range(3):
        _turn(store, _speak(), trust=5, affection=5)
    raised = store.get(_PLAYER).threshold
    _turn(store, _speak(), trust=-5, affection=-5)
    lowered = store.get(_PLAYER).threshold
    _turn(store, _speak(), trust=-100, affection=-100)

    assert 60 < lowered < raised
    assert store.get(_PLAYER).threshold == 60


def test_a_rude_first_turn_leaves_the_opening_offer() -> None:
    store = NegotiationStore()
    _sell_session(store)
    _turn(store, _speak(), trust=-15, affection=-15)

    assert store.get(_PLAYER).threshold == 60


def test_the_offer_never_exceeds_108_however_friendly_the_turn() -> None:
    store = NegotiationStore()
    _sell_session(store)
    _turn(store, _speak(), trust=100, affection=100)

    assert store.get(_PLAYER).threshold == 108


# ---------------------------------------------------------------------------
# DialogueHandler.handle calls it after the relation deltas
# ---------------------------------------------------------------------------


def _config() -> EngineModelConfig:
    return EngineModelConfig(
        engine="dialogue",
        llm=EngineModelParams(
            backend="mock", model="mock", temperature=0.7, max_tokens=512, top_p=0.95, stop_sequences=[],
        ),
        prompt=EnginePromptRef(name="dialogue_main", version="v1"),
        output_schema_ref="dialogue_response_v1",
        fallback=EngineFallbackPolicy(policy="graceful_degradation"),
        timeouts_ms=EngineTimeoutsMs(full=30000),
    )


class _ScriptedLLM:
    """Returns one fixed structured payload per call."""

    def __init__(self, action: dict[str, Any], trust: int) -> None:
        self._payload = {
            "npc_response": "Fine spice, friend.",
            "relation_deltas": {"trust": trust, "fear": 0, "affection": 0},
            "mood_update": None,
            "action": action,
            "facial_expression": {"type": "neutral", "intensity": 20},
        }

    async def generate(self, *args: Any, **kwargs: Any) -> str:
        return "ok"

    async def generate_structured(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return self._payload

    async def stream(self, *args: Any, **kwargs: Any) -> AsyncIterator[str]:
        if False:
            yield ""

    def model_name(self) -> str:
        return "mock"


def _handler(store: NegotiationStore, action: dict[str, Any], trust: int) -> DialogueHandler:
    repo = AsyncMock()
    repo.get_npc_archetype = AsyncMock(return_value=None)
    repo.get_npc_voice_descriptor = AsyncMock(return_value=None)
    repo.get_world_state = AsyncMock(return_value=None)
    repo.apply_relation_deltas = AsyncMock(return_value=None)
    repo.set_routine_override = AsyncMock(return_value=None)
    emotion = SimpleNamespace(
        get_state=AsyncMock(return_value=SimpleNamespace(label="neutral")),
        apply_dialogue_mood=AsyncMock(return_value=SimpleNamespace(label="neutral", valence=0, arousal=0)),
    )
    return DialogueHandler(
        settings=SimpleNamespace(LOG_LLM_PROMPTS=False),
        llm_client=_ScriptedLLM(action, trust),
        llm_config=SimpleNamespace(),
        engine_model_config=_config(),
        session_store=SessionStore(ttl_seconds=300, max_turns=10),
        emotion_updater=emotion,
        input_mod=build_input_check("mature"),
        output_mod=build_output_check("mature"),
        dialogue_repo=repo,
        dialogue_context=AsyncMock(build_context=AsyncMock(return_value=("{}", [], None))),
        clock=GameClock(mode="game_driven"),
        negotiation_store=store,
    )


def _request() -> DialogueRequest:
    return DialogueRequest(
        player_id=_PLAYER, npc_id=_NPC, player_message="How much for the spice?",
        location_id="market", session_id="s1",
    )


@pytest.fixture(autouse=True)
def _stub_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "npc_engine.engines.dialogue.dialogue_handler.build_dialogue_prompt",
        lambda request, serialized_context: "prompt",
    )


@pytest.mark.asyncio
async def test_handle_opens_a_bargain_from_a_propose_trade_and_ignores_the_models_terms() -> None:
    """A propose_trade for an item on sale opens at the graph price; the model's amount changes nothing."""
    store = NegotiationStore()
    action = {"type": "propose_trade", "target_id": _SPICE,
              "parameters": {"move": "currency_offer", "amount": 1, "item_type": "junk"}}

    await _handler(store, action, trust=0).handle(_request(), sale_terms=_TERMS)

    session = store.get(_PLAYER)
    assert session is not None
    assert (session.item_type, session.center_price, session.threshold) == ("spice", 202, 202)
    assert session.moves == ()
    assert session.current_offer is None


@pytest.mark.asyncio
async def test_handle_moves_the_band_with_the_turns_trust() -> None:
    """With a bargain open, a friendly turn lowers the asking price."""
    store = NegotiationStore()
    await _handler(store, {"type": "propose_trade", "target_id": _SPICE, "parameters": {}}, 0).handle(
        _request(), sale_terms=_TERMS,
    )
    await _handler(store, {"type": "speak", "target_id": None, "parameters": {}}, 15).handle(
        _request(), sale_terms=_TERMS,
    )

    assert store.get(_PLAYER).threshold < 202


@pytest.mark.asyncio
async def test_handle_without_sale_terms_opens_nothing() -> None:
    """A turn with no sale terms (the NPC sells nothing) opens no bargain."""
    store = NegotiationStore()
    action = {"type": "propose_trade", "target_id": _SPICE, "parameters": {}}

    await _handler(store, action, trust=0).handle(_request())

    assert store.get(_PLAYER) is None
