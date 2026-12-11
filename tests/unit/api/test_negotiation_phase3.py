"""
test_negotiation_phase3.py - Unit tests for Phase 3 negotiation layer.

Covers:
- NegotiationSession: band clamping, threshold recalculation, with_move, to_dict
- NegotiationStore: put/get/clear lifecycle
- trade_handler: open_or_resume_trade, apply_band_update, currency_offer moves,
  defer_payment, invalid moves, missing amount
- TradePanelWidget: draw dispatch (empty vs card state) without crashing

Does NOT: touch the HTTP API, Neo4j, Redis, or the Pygame display.
"""

from __future__ import annotations

import math
import unittest

import pytest

from npc_engine.engines.economy.pricing_engine import PriceRange
from npc_engine.engines.interaction.models import (
    InteractionProposal,
    STATUS_ACCEPTED,
    STATUS_OPEN,
    STATUS_PENDING_CONFIRM,
    UI_DIRECTIVE_TRADE,
)
from npc_engine.engines.interaction.negotiation_store import (
    MoveRecord,
    NegotiationSession,
    NegotiationStore,
)
from npc_engine.engines.interaction.trade_handler import (
    apply_band_update,
    open_or_resume_trade,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_PRICES = PriceRange(opening=100, lowest=73)


def _session(
    item_id: str = "spice_bundle",
    center_price: int = 100,
    band: float = 0.0,
    status: str = STATUS_OPEN,
    current_offer: int | None = None,
    moves: tuple = (),
) -> NegotiationSession:
    threshold = max(1, math.floor(center_price * (1.0 - band)))
    return NegotiationSession(
        item_id=item_id,
        item_type="spice",
        seller_id="aldric_merchant",
        center_price=center_price,
        lowest_price=73,
        threshold=threshold,
        current_offer=current_offer,
        moves=moves,
        status=status,
        accumulated_band=band,
    )


def _proposal(target_id: str | None = "spice_bundle", payload: dict | None = None) -> InteractionProposal:
    return InteractionProposal(
        kind="propose_trade",
        target_id=target_id,
        payload=payload or {"item_type": "spice"},
    )


# ---------------------------------------------------------------------------
# NegotiationSession
# ---------------------------------------------------------------------------

class TestNegotiationSession:
    def test_apply_band_delta_increases_on_positive(self):
        s = _session()
        s2 = s.apply_band_delta(trust=10, affection=5)
        expected_delta = 10 * 0.005 + 5 * 0.003
        assert abs(s2.accumulated_band - expected_delta) < 1e-6

    def test_bargaining_stops_at_the_lowest_price(self):
        s = _session().apply_band_delta(trust=100, affection=100)
        assert s.threshold == 73
        assert s.apply_band_delta(trust=100, affection=100) == s

    def test_seven_friendly_turns_reach_the_lowest_price(self):
        s = _session()
        thresholds = []
        for _ in range(7):
            s = s.apply_band_delta(trust=5, affection=5)
            thresholds.append(s.threshold)
        assert thresholds[0] == 96
        assert thresholds[5] > 73
        assert thresholds[6] == 73

    def test_rudeness_takes_back_a_discount_but_never_exceeds_the_opening_price(self):
        s = _session(band=0.10)
        assert s.threshold < s.apply_band_delta(trust=-10, affection=0).threshold < 100
        assert s.apply_band_delta(trust=-100, affection=-100).threshold == 100

    def test_the_lowest_price_is_not_shown_to_the_model(self):
        """The snapshot goes into the prompt, so an NPC could give its limit away."""
        assert "lowest_price" not in _session().to_dict()

    def test_with_move_appends(self):
        s = _session()
        move = MoveRecord(kind="currency_offer", value=50, accepted=False)
        s2 = s.with_move(move)
        assert len(s2.moves) == 1
        assert s2.moves[0].kind == "currency_offer"

    def test_with_move_overrides_status(self):
        s = _session()
        move = MoveRecord(kind="currency_offer", value=100, accepted=True)
        s2 = s.with_move(move, new_status=STATUS_PENDING_CONFIRM)
        assert s2.status == STATUS_PENDING_CONFIRM

    def test_with_move_overrides_offer(self):
        s = _session()
        move = MoveRecord(kind="currency_offer", value=70, accepted=False)
        s2 = s.with_move(move, new_offer=70)
        assert s2.current_offer == 70

    def test_to_dict_serialisable(self):
        s = _session()
        d = s.to_dict()
        assert d["item_id"] == "spice_bundle"
        assert d["center_price"] == 100
        assert isinstance(d["moves"], list)

    def test_immutable_original_unchanged(self):
        s = _session()
        _ = s.apply_band_delta(trust=50, affection=0)
        assert s.accumulated_band == 0.0


def _selling_session(threshold: int = 60) -> NegotiationSession:
    """The NPC opens at 60 and goes up to 108 for the player's item."""
    return NegotiationSession(
        item_id="players_ring", item_type="ring", seller_id="aldric_merchant", center_price=60, lowest_price=108,
        threshold=threshold, current_offer=None, moves=(), status=STATUS_OPEN, accumulated_band=0.0, direction="sell",
    )


class TestSellingSession:
    def test_a_session_buys_by_default(self):
        assert _session().direction == "buy"

    def test_seven_friendly_turns_raise_the_offer_from_60_to_108(self):
        s = _selling_session()
        offers = []
        for _ in range(7):
            s = s.apply_band_delta(trust=5, affection=5)
            offers.append(s.threshold)
        assert offers[0] > 60
        assert offers == sorted(offers)
        assert offers[5] < 108
        assert offers[6] == 108

    def test_bargaining_stops_at_the_highest_price(self):
        s = _selling_session().apply_band_delta(trust=100, affection=100)
        assert s.threshold == 108
        assert s.apply_band_delta(trust=100, affection=100).threshold == 108

    def test_rudeness_takes_back_a_raise_but_never_goes_below_the_opening_price(self):
        raised = _selling_session().apply_band_delta(trust=10, affection=5)
        assert 60 < raised.apply_band_delta(trust=-5, affection=0).threshold < raised.threshold
        assert raised.apply_band_delta(trust=-100, affection=-100).threshold == 60
        assert _selling_session().apply_band_delta(trust=-100, affection=-100).threshold == 60

    def test_the_highest_price_is_not_shown_to_the_model(self):
        """The snapshot goes into the prompt: 108 must not be in it."""
        assert 108 not in _selling_session().to_dict().values()
        assert "lowest_price" not in _selling_session().to_dict()

    def test_with_move_keeps_the_direction(self):
        move = MoveRecord(kind="currency_offer", value=50, accepted=False)
        assert _selling_session().with_move(move).direction == "sell"
        assert _selling_session().with_move(move, new_status=STATUS_PENDING_CONFIRM).direction == "sell"


# ---------------------------------------------------------------------------
# NegotiationStore
# ---------------------------------------------------------------------------

class TestNegotiationStore:
    def test_get_returns_none_for_unknown_player(self):
        store = NegotiationStore()
        assert store.get("unknown_player") is None

    def test_put_and_get(self):
        store = NegotiationStore()
        s = _session()
        store.put("p1", s)
        assert store.get("p1") is s

    def test_clear_removes_session(self):
        store = NegotiationStore()
        store.put("p1", _session())
        store.clear("p1")
        assert store.get("p1") is None

    def test_clear_noop_for_absent(self):
        store = NegotiationStore()
        store.clear("ghost")  # absent key must be a no-op, not a KeyError
        assert store.get("ghost") is None


# ---------------------------------------------------------------------------
# trade_handler: open_or_resume_trade
# ---------------------------------------------------------------------------

class TestOpenOrResumeTrade:
    def test_opens_new_session(self):
        store = NegotiationStore()
        result = open_or_resume_trade(_proposal(), "player", "aldric_merchant", _PRICES, store)
        assert result.status == STATUS_OPEN
        assert result.ui_directive == UI_DIRECTIVE_TRADE
        assert store.get("player") is not None

    def test_resumes_existing_session(self):
        store = NegotiationStore()
        open_or_resume_trade(_proposal(), "player", "aldric_merchant", _PRICES, store)
        first = store.get("player")
        open_or_resume_trade(_proposal(), "player", "aldric_merchant", _PRICES, store)
        second = store.get("player")
        assert first is second  # same object — not recreated

    def test_resets_on_different_item(self):
        store = NegotiationStore()
        open_or_resume_trade(_proposal(target_id="item_a"), "player", "seller", _PRICES, store)
        open_or_resume_trade(_proposal(target_id="item_b"), "player", "seller", _PRICES, store)
        assert store.get("player").item_id == "item_b"

    def test_a_second_seller_does_not_inherit_the_first_sellers_price(self):
        store = NegotiationStore()
        open_or_resume_trade(_proposal(), "player", "aldric_merchant", _PRICES, store)
        open_or_resume_trade(_proposal(), "player", "other_merchant", PriceRange(opening=250, lowest=200), store)
        session = store.get("player")
        assert session.seller_id == "other_merchant"
        assert (session.center_price, session.lowest_price, session.threshold) == (250, 200, 250)

    def test_the_same_seller_and_item_still_resumes(self):
        store = NegotiationStore()
        open_or_resume_trade(_proposal(), "player", "aldric_merchant", _PRICES, store)
        store.put("player", store.get("player").apply_band_delta(10, 0))
        lowered = store.get("player")
        open_or_resume_trade(_proposal(), "player", "aldric_merchant", _PRICES, store)
        assert store.get("player") == lowered

    def test_resets_after_accepted(self):
        store = NegotiationStore()
        store.put("player", _session(status=STATUS_ACCEPTED))
        open_or_resume_trade(_proposal(), "player", "seller", _PRICES, store)
        assert store.get("player").status == STATUS_OPEN

    def test_currency_offer_accepted_above_threshold(self):
        store = NegotiationStore()
        payload = {"item_type": "spice", "move": "currency_offer", "amount": 100}
        result = open_or_resume_trade(_proposal(payload=payload), "player", "seller", _PRICES, store)
        assert result.status == STATUS_PENDING_CONFIRM

    def test_currency_offer_refused_below_threshold(self):
        store = NegotiationStore()
        payload = {"item_type": "spice", "move": "currency_offer", "amount": 1}
        result = open_or_resume_trade(_proposal(payload=payload), "player", "seller", _PRICES, store)
        assert result.status == STATUS_OPEN
        assert result.narration_hint == "npc_counters_low_offer"

    def test_currency_offer_missing_amount(self):
        store = NegotiationStore()
        payload = {"item_type": "spice", "move": "currency_offer"}
        result = open_or_resume_trade(_proposal(payload=payload), "player", "seller", _PRICES, store)
        assert result.status == STATUS_OPEN
        assert result.narration_hint == "npc_asks_for_specific_amount"

    def test_defer_payment_returns_accepted(self):
        store = NegotiationStore()
        payload = {"item_type": "spice", "move": "defer_payment"}
        result = open_or_resume_trade(_proposal(payload=payload), "player", "seller", _PRICES, store)
        assert result.status == STATUS_ACCEPTED
        assert result.narration_hint == "npc_deferred_payment_accepted"

    def test_invalid_move_returns_open_with_hint(self):
        store = NegotiationStore()
        payload = {"item_type": "spice", "move": "item_swap"}
        result = open_or_resume_trade(_proposal(payload=payload), "player", "seller", _PRICES, store)
        assert result.status == STATUS_OPEN
        assert result.narration_hint == "npc_refuses_invalid_offer"

    def test_data_snapshot_included(self):
        store = NegotiationStore()
        result = open_or_resume_trade(_proposal(), "player", "seller", _PRICES, store)
        assert result.data is not None
        assert result.data["item_id"] == "spice_bundle"


# ---------------------------------------------------------------------------
# trade_handler: apply_band_update
# ---------------------------------------------------------------------------

class TestApplyBandUpdate:
    def test_updates_open_session(self):
        store = NegotiationStore()
        store.put("player", _session(center_price=100))
        apply_band_update("player", trust=10, affection=0, store=store)
        s = store.get("player")
        assert s.accumulated_band > 0.0

    def test_noop_when_no_session(self):
        store = NegotiationStore()
        apply_band_update("ghost", trust=10, affection=0, store=store)
        assert store.get("ghost") is None

    def test_noop_when_session_pending_confirm(self):
        store = NegotiationStore()
        store.put("player", _session(status=STATUS_PENDING_CONFIRM))
        original_band = store.get("player").accumulated_band
        apply_band_update("player", trust=50, affection=50, store=store)
        assert store.get("player").accumulated_band == original_band
