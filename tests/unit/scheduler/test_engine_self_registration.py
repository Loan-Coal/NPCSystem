"""
test_engine_self_registration.py - TDD tests for T31.2b import-time self-registration.

Verifies that:
1. engine_registry.py exposes register_engine_slot() and registered_slots().
2. Importing an engine-dependency module registers its slots without editing the
   composition root.
3. All EngineRegistry slots are registered after the full import chain.

RED (before T31.2b): engine_registry.py has no register_engine_slot or registered_slots.
GREEN (after T31.2b): each dependency module calls register_engine_slot() at module level;
    build_engine_registry() assembles EngineRegistry from the registered factories.

Does NOT: open Neo4j, call an LLM, or build any engine instance.
"""

from __future__ import annotations


def test_engine_registry_exposes_register_engine_slot() -> None:
    """engine_registry.py must expose register_engine_slot() for self-registration (T31.2b).

    RED: today engine_registry.py has no register_engine_slot function.
    GREEN: register_engine_slot(slot_name, factory) is callable from the module.
    """
    from npc_engine.scheduler.engine_registry import register_engine_slot

    assert callable(register_engine_slot)


def test_engine_registry_exposes_registered_slots() -> None:
    """engine_registry.py must expose registered_slots() (T31.2b).

    RED: today engine_registry.py has no registered_slots function.
    """
    from npc_engine.scheduler.engine_registry import registered_slots

    assert callable(registered_slots)


def test_registering_a_slot_makes_it_discoverable() -> None:
    """A module that calls register_engine_slot() makes its slot discoverable.

    Analogous to test_mock_adapter_self_registers_on_import in the LLM tests.
    RED: register_engine_slot does not exist yet.
    GREEN: registering a slot with a valid EngineRegistry field name appears in
    registered_slots() without editing the composition root.
    """
    from npc_engine.scheduler.engine_registry import (
        _SLOT_REGISTRY,
        register_engine_slot,
        registered_slots,
    )

    sentinel = object()

    def _stub() -> object:
        return sentinel

    # Temporarily register under a real EngineRegistry field so cleanup is safe.
    # We use "director_engine" because all registrations happen at module-import
    # time; re-registering it here with a stub is a benign override for this test.
    register_engine_slot("director_engine", _stub)
    assert "director_engine" in registered_slots()

    # Restore the real factory if it was registered before this test ran.
    if "director_engine" in _SLOT_REGISTRY:
        from npc_engine.api.dependencies_engines.tick_slots import get_director_tick

        register_engine_slot("director_engine", get_director_tick)


def test_core_engine_slots_self_register_on_import() -> None:
    """Core dependency module self-registers gossip and event slots at import time.

    RED: today core.py has no register_engine_slot() calls.
    GREEN: core.py calls register_engine_slot() for gossip_handler and event_handler.
    """
    import npc_engine.api.dependencies_engines.core  # noqa: F401

    from npc_engine.scheduler.engine_registry import registered_slots

    slots = registered_slots()
    assert "gossip_handler" in slots, "gossip_handler must self-register in core.py"
    assert "event_handler" in slots, "event_handler must self-register in core.py"
    assert "routine_engine" in slots, "routine_engine must self-register in core.py"
    assert "story_pacing_engine" in slots, "story_pacing_engine must self-register in core.py"


def test_tick_slot_engines_self_register_on_import() -> None:
    """Tick-slot dependency module self-registers engine slots at import time.

    RED: today tick_slots.py has no register_engine_slot() calls.
    """
    import npc_engine.api.dependencies_engines.tick_slots  # noqa: F401

    from npc_engine.scheduler.engine_registry import registered_slots

    slots = registered_slots()
    assert "proactive_dialogue_engine" in slots
    assert "director_engine" in slots
    assert "reputation_engine" in slots
    assert "memory_decay_engine" in slots


def test_all_engine_registry_slots_registered_after_full_import() -> None:
    """All 20 EngineRegistry slots must be registered after the full import chain.

    Importing dependencies_engines and dependencies_advanced must be enough to
    populate the registry — without calling any engine factory or touching Neo4j.
    """
    import dataclasses

    import npc_engine.api.dependencies_advanced  # noqa: F401
    from npc_engine.api.dependencies_engines import TICK_SCHEDULER_ENGINE_SLOTS  # noqa: F401

    from npc_engine.scheduler.engine_registry import EngineRegistry, registered_slots

    expected = frozenset(f.name for f in dataclasses.fields(EngineRegistry))
    slots = registered_slots()
    missing = expected - slots
    assert not missing, f"Slots not registered after full import: {missing}"
