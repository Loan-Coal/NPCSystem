"""
test_engine_self_registration.py - Tests for T31.2b import-time engine slot registration.

Verifies that:
1. Importing a stub module that calls register_engine_slot() makes build_engine_registry()
   place that module's engine in the named EngineRegistry slot.
2. A slot name that is not an EngineRegistry field raises EngineWiringError naming the
   missing piece, instead of being silently dropped.
3. Every EngineRegistry slot is registered after the full dependency import chain.

Every test runs against a private copy of the slot registry, so no test can leak a stub
factory into the real one, pass or fail.

Does NOT: open Neo4j, call an LLM, or build any real engine instance.
"""

from __future__ import annotations

import dataclasses
import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

from npc_engine.scheduler import engine_registry
from npc_engine.scheduler.engine_registry import (
    EngineRegistry,
    build_engine_registry,
    register_engine_slot,
    registered_slots,
)
from npc_engine.utils.errors import EngineWiringError

_STUB_SOURCE = '''
from npc_engine.scheduler.engine_registry import register_engine_slot

GOSSIP = object()
EVENT = object()
EXTRA = object()

register_engine_slot("gossip_handler", lambda: GOSSIP)
register_engine_slot("event_handler", lambda: EVENT)
register_engine_slot({extra_slot!r}, lambda: EXTRA)
'''


@pytest.fixture
def isolated_slots(monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    """Swap in an empty slot registry; monkeypatch restores the real one on teardown."""
    private: dict[str, object] = {}
    monkeypatch.setattr(engine_registry, "_SLOT_REGISTRY", private)
    return private


def _import_stub(tmp_path: Path, extra_slot: str) -> ModuleType:
    """Write a stub engine-dependency module to tmp_path and import (execute) it."""
    path = tmp_path / "stub_engine_slots.py"
    path.write_text(_STUB_SOURCE.format(extra_slot=extra_slot), encoding="utf-8")
    spec = importlib.util.spec_from_file_location("stub_engine_slots", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_importing_stub_module_fills_its_registry_slot(
    tmp_path: Path, isolated_slots: dict[str, object]
) -> None:
    """A module that self-registers on import lands in EngineRegistry with no other edit."""
    stub = _import_stub(tmp_path, extra_slot="director_engine")

    registry = build_engine_registry()

    assert registry.gossip_handler is stub.GOSSIP
    assert registry.event_handler is stub.EVENT
    assert registry.director_engine is stub.EXTRA
    assert registry.chapter_engine is None


def test_unknown_slot_name_raises_naming_the_missing_field(
    tmp_path: Path, isolated_slots: dict[str, object]
) -> None:
    """A slot with no EngineRegistry field fails loudly instead of being dropped."""
    _import_stub(tmp_path, extra_slot="weather_engine")

    with pytest.raises(EngineWiringError) as caught:
        build_engine_registry()

    assert caught.value.slots == ("weather_engine",)
    message = str(caught.value)
    assert "EngineRegistry field" in message
    assert "TickScheduler" in message


def test_unknown_slot_is_rejected_before_any_factory_runs(
    isolated_slots: dict[str, object]
) -> None:
    """No engine is constructed when the registry cannot be built."""
    calls: list[str] = []
    register_engine_slot("gossip_handler", lambda: calls.append("gossip_handler"))
    register_engine_slot("weather_engine", lambda: calls.append("weather_engine"))

    with pytest.raises(EngineWiringError):
        build_engine_registry()

    assert calls == []


def test_registered_slots_reports_exactly_what_was_registered(
    isolated_slots: dict[str, object]
) -> None:
    """registered_slots() reflects the registry contents, nothing more."""
    register_engine_slot("director_engine", object)

    assert registered_slots() == frozenset({"director_engine"})


def test_all_engine_registry_slots_registered_after_full_import() -> None:
    """All EngineRegistry slots are registered after the full import chain.

    Importing dependencies_engines and dependencies_advanced must be enough to
    populate the registry, without calling any engine factory or touching Neo4j.
    """
    import npc_engine.api.dependencies_advanced  # noqa: F401
    import npc_engine.api.dependencies_engines  # noqa: F401

    expected = frozenset(f.name for f in dataclasses.fields(EngineRegistry))

    assert registered_slots() == expected
