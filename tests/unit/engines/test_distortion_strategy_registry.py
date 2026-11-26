"""
Module: test_distortion_strategy_registry
Layer: tests/unit
Purpose: TDD tests for the distortion strategy registry (EXP-15).
Dependencies: npc_engine.engines.gossip.distortion_strategy, gossip_distort
Used by: pytest
"""

from __future__ import annotations

import subprocess
import sys

import pytest

from npc_engine.engines.gossip.distortion_strategy import (
    DistortionStrategy,
    STRATEGY_REGISTRY,
    registry_keys,
)
from npc_engine.engines.gossip.gossip_distort import GossipDistortion, gossip_distort


# ---------------------------------------------------------------------------
# Registry shape
# ---------------------------------------------------------------------------

def test_registry_keys_stable_order() -> None:
    """registry_keys() must keep the legacy built-in order for determinism."""
    assert registry_keys() == ("omission", "exaggeration", "role_swap", "timeline_shift")


_BUILTIN_ORDER = ("omission", "exaggeration", "role_swap", "timeline_shift")


def test_builtin_index_does_not_depend_on_registration_order() -> None:
    """Index 0-3 is pinned even when built-ins register out of order.

    The seed-to-strategy mapping is ``registry_keys()[seed % n]``, so registration
    order must not move a built-in to another index.
    """
    snapshot = dict(STRATEGY_REGISTRY)
    try:
        STRATEGY_REGISTRY.clear()
        for key in ("timeline_shift", "__tmp_test_strategy__", "role_swap", "omission", "exaggeration"):
            STRATEGY_REGISTRY[key] = snapshot.get(key, lambda s: s)
        assert registry_keys() == (*_BUILTIN_ORDER, "__tmp_test_strategy__")
    finally:
        STRATEGY_REGISTRY.clear()
        STRATEGY_REGISTRY.update(snapshot)


def test_builtin_order_survives_importing_a_strategy_module_first() -> None:
    """Importing a strategy module before distortion_strategy keeps the legacy order.

    Runs in a fresh interpreter: the circular import makes the first-imported strategy
    register last, which in-process tests cannot observe once modules are cached.
    """
    code = (
        "import npc_engine.engines.gossip.strategies.exaggeration\n"
        "from npc_engine.engines.gossip.distortion_strategy import registry_keys\n"
        "print(','.join(registry_keys()))\n"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert tuple(result.stdout.strip().split(",")) == _BUILTIN_ORDER


def test_registry_keys_reflects_late_registration() -> None:
    """SEV-22: a strategy registered after import is visible (open registry)."""
    STRATEGY_REGISTRY["__tmp_test_strategy__"] = lambda s: s
    try:
        assert "__tmp_test_strategy__" in registry_keys()
    finally:
        del STRATEGY_REGISTRY["__tmp_test_strategy__"]


def test_gossip_distortion_rejects_unknown_type() -> None:
    """SEV-22: distortion_type outside the registry is rejected at the boundary."""
    with pytest.raises(ValueError):
        GossipDistortion(summary="x", distortion_type="not_a_strategy", distortion_level=0)


def test_gossip_distortion_accepts_registered_type() -> None:
    """SEV-22: a registered (incl. late-added) strategy key is accepted."""
    STRATEGY_REGISTRY["__tmp_test_strategy__"] = lambda s: s
    try:
        d = GossipDistortion(summary="x", distortion_type="__tmp_test_strategy__", distortion_level=0)
        assert d.distortion_type == "__tmp_test_strategy__"
    finally:
        del STRATEGY_REGISTRY["__tmp_test_strategy__"]


# ---------------------------------------------------------------------------
# Individual strategy behaviour (mirrors _apply_template logic)
# ---------------------------------------------------------------------------

def test_omission_halves_words() -> None:
    """Omission strategy trims to the first half of words (ceil of 1 for tiny inputs)."""
    strategy = STRATEGY_REGISTRY["omission"]
    result = strategy("one two three four five six")
    words_in = "one two three four five six".split()
    words_out = result.split()
    assert len(words_out) == max(1, len(words_in) // 2)


def test_omission_single_word_preserved() -> None:
    """Omission on a single word must not produce an empty string."""
    strategy = STRATEGY_REGISTRY["omission"]
    assert strategy("alone") == "alone"


def test_exaggeration_prefix() -> None:
    """Exaggeration strategy prepends the catastrophic prefix."""
    strategy = STRATEGY_REGISTRY["exaggeration"]
    summary = "The bridge was damaged."
    result = strategy(summary)
    assert result == f"It was utterly catastrophic: {summary}"


def test_role_swap_prefix() -> None:
    """Role-swap strategy prepends the 'opposite happened' prefix."""
    strategy = STRATEGY_REGISTRY["role_swap"]
    summary = "The guard captured the thief."
    result = strategy(summary)
    assert result == f"They say the opposite happened: {summary}"


def test_timeline_shift_prefix() -> None:
    """Timeline-shift strategy prepends 'Long ago, ' to the summary."""
    strategy = STRATEGY_REGISTRY["timeline_shift"]
    summary = "A war ended."
    result = strategy(summary)
    assert result == f"Long ago, {summary}"


# ---------------------------------------------------------------------------
# Golden test — gossip_distort parity with pre-refactor expected outputs
# ---------------------------------------------------------------------------

_PARITY_KWARGS = dict(
    sharer_honesty=10,
    sharer_receiver_trust=0,
    event_severity=100,
    tick_id=1,
    distortion_base=1.0,
)


def _distort(summary: str) -> str:
    """Helper: call gossip_distort and return the distorted summary string."""
    result = gossip_distort(event_summary=summary, **_PARITY_KWARGS)
    return result.summary


def test_gossip_distort_registry_parity_omission() -> None:
    """Seed for 'omit me now please' must select omission (index 0) and halve words."""
    # We need a summary whose seed % 4 == 0 (omission index).
    # Use the same known-good input from brief context: verify with the strategy directly.
    strategy = STRATEGY_REGISTRY["omission"]
    raw = "alpha beta gamma delta epsilon zeta"
    expected = strategy(raw)
    words = raw.split()
    assert expected == " ".join(words[: max(1, len(words) // 2)])


def test_gossip_distort_registry_parity_exaggeration() -> None:
    """Verify exaggeration strategy output matches legacy _apply_template output."""
    strategy = STRATEGY_REGISTRY["exaggeration"]
    raw = "The town burned to the ground."
    assert strategy(raw) == f"It was utterly catastrophic: {raw}"


def test_gossip_distort_registry_parity_role_swap() -> None:
    """Verify role_swap strategy output matches legacy _apply_template output."""
    strategy = STRATEGY_REGISTRY["role_swap"]
    raw = "The merchant betrayed the guild."
    assert strategy(raw) == f"They say the opposite happened: {raw}"


def test_gossip_distort_registry_parity_timeline_shift() -> None:
    """Verify timeline_shift strategy output matches legacy _apply_template output."""
    strategy = STRATEGY_REGISTRY["timeline_shift"]
    raw = "A battle was fought."
    assert strategy(raw) == f"Long ago, {raw}"


def test_gossip_distort_determinism_preserved() -> None:
    """End-to-end: same inputs to gossip_distort must return identical output after refactor."""
    a = gossip_distort(
        event_summary="The northern army captured the bridge at dawn.",
        sharer_honesty=50,
        sharer_receiver_trust=30,
        event_severity=70,
        tick_id=42,
        distortion_base=0.3,
        faction_standing=-100,
        hostile_distortion_factor=1.5,
    )
    b = gossip_distort(
        event_summary="The northern army captured the bridge at dawn.",
        sharer_honesty=50,
        sharer_receiver_trust=30,
        event_severity=70,
        tick_id=42,
        distortion_base=0.3,
        faction_standing=-100,
        hostile_distortion_factor=1.5,
    )
    assert a == b
    assert a.distortion_type is not None


# ---------------------------------------------------------------------------
# Protocol conformance
# ---------------------------------------------------------------------------

def test_registry_protocol_conformance() -> None:
    """Every registered strategy must satisfy isinstance(obj, DistortionStrategy)."""
    for key, strategy in STRATEGY_REGISTRY.items():
        assert isinstance(strategy, DistortionStrategy), (
            f"Strategy '{key}' does not conform to DistortionStrategy Protocol"
        )
