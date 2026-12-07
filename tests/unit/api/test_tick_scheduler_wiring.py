"""
test_tick_scheduler_wiring.py - Guards the TickScheduler composition root (R3.4).

Does NOT: run a tick, or touch Neo4j/LLM infrastructure; the factories build
lazily and open no connections.

Dependencies injected: None; exercises the real DI factory.
"""

from __future__ import annotations

import pytest

from npc_engine.api.dependencies_engines import (
    TICK_SCHEDULER_ENGINE_SLOTS,
    EngineWiringError,
    _assert_every_engine_slot_wired,
    get_tick_scheduler,
)
from npc_engine.api.dependencies_stores import get_idempotency_service
from npc_engine.scheduler.engine_registry import EngineRegistry

EXPECTED_ENGINE_SLOT_COUNT = 20


def _full_registry(**overrides: object) -> EngineRegistry:
    """Build an EngineRegistry with every field set to a stub object unless overridden."""
    eng = object()
    kwargs = {f: eng for f in EngineRegistry.__dataclass_fields__}
    kwargs.update(overrides)
    return EngineRegistry(**kwargs)  # type: ignore[arg-type]


def test_composition_root_wires_the_memory_consolidation_engine() -> None:
    """The tick path must actually run consolidation (R3.4a).

    get_memory_consolidation_engine() existed and TickScheduler accepted the slot,
    but the factory never passed it, so _maybe_consolidate_memory short-circuited
    on `is None` for every tick and the API reported consolidation: [] forever.
    """
    from npc_engine.engines.memory_consolidation.memory_consolidation_engine import (
        MemoryConsolidationEngine,
    )

    scheduler = get_tick_scheduler()

    assert isinstance(scheduler._memory_consolidation_engine, MemoryConsolidationEngine)


def test_composition_root_wires_the_idempotency_service() -> None:
    """Without it every tick claim is skipped and two workers run the same tick (DEC-362)."""
    assert get_tick_scheduler()._idempotency_service is get_idempotency_service()


def test_the_slot_set_is_not_silently_empty() -> None:
    """The slot set is derived by inspecting EngineRegistry, so a rename can empty it.

    Renaming an engine protocol drops TICK_SCHEDULER_ENGINE_SLOTS to zero and every
    check built on it starts iterating nothing and passing vacuously — measured
    during R3.5, when BaseEngine became TickEngine. Pin the count so the guard
    cannot fail open again.
    """
    assert len(TICK_SCHEDULER_ENGINE_SLOTS) == EXPECTED_ENGINE_SLOT_COUNT


def test_composition_root_leaves_no_engine_slot_unwired() -> None:
    """The general form of the bug above: a None slot is a silent no-op.

    TickScheduler types 18 of its 20 engine slots Optional so tests can wire a
    subset. That is right for the class and wrong for the composition root, which
    is responsible for filling every one of them.
    """
    scheduler = get_tick_scheduler()

    unwired = [name for name in TICK_SCHEDULER_ENGINE_SLOTS if getattr(scheduler, f"_{name}") is None]

    assert unwired == []


def test_unwired_slot_is_rejected() -> None:
    """The guard names the offending slots rather than failing opaquely."""
    registry = _full_registry(chapter_engine=None)
    with pytest.raises(EngineWiringError) as caught:
        _assert_every_engine_slot_wired(registry)

    assert "chapter_engine" in caught.value.slots


def test_fully_wired_registry_is_accepted() -> None:
    """The happy path stays silent and returns nothing."""
    registry = _full_registry()
    result = _assert_every_engine_slot_wired(registry)

    assert result is None


def test_null_slot_is_rejected() -> None:
    """An explicitly-None field is as unwired as an absent kwargs key was before.

    With EngineRegistry the absent-dict vs explicit-None distinction is gone —
    both map to a None field value.
    """
    registry = _full_registry(chapter_engine=None)
    with pytest.raises(EngineWiringError) as caught:
        _assert_every_engine_slot_wired(registry)

    assert caught.value.slots == ("chapter_engine",)
