"""
test_llm_self_registration.py - Tests for T31.1 import-time self-registration.

Verifies that:
1. Each built-in LLM backend builder is defined in its own adapter module.
2. Importing a stub adapter module that calls register_backend() makes its builder the
   one the factory dispatches to, with no edit to factory.py.
3. Importing a stub strategy module that calls register_strategy() makes it reachable
   through registry_keys() and STRATEGY_REGISTRY, with no edit to distortion_strategy.py.

Stub modules are written to tmp_path and executed. Every test runs against a registry
copy that is restored on teardown, pass or fail.

Does NOT: reload real adapter modules (that corrupts class identity for other tests).
"""

from __future__ import annotations

import importlib.util
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest

from npc_engine.engines.gossip.distortion_strategy import STRATEGY_REGISTRY, registry_keys
from npc_engine.engines.llm import factory

_STUB_BACKEND_SOURCE = '''
from npc_engine.engines.llm.factory import register_backend


def build_stub(engine_config, settings):
    return ("stub-client", engine_config, settings)


register_backend("_stub_backend", build_stub)
'''

_STUB_STRATEGY_SOURCE = '''
from npc_engine.engines.gossip.distortion_strategy import register_strategy


def reverse_words(summary):
    return " ".join(reversed(summary.split()))


register_strategy("_stub_reverse", reverse_words)
'''


def _import_stub(tmp_path: Path, name: str, source: str) -> ModuleType:
    """Write *source* to tmp_path/<name>.py and import (execute) it."""
    path = tmp_path / f"{name}.py"
    path.write_text(source, encoding="utf-8")
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def isolated_backends(monkeypatch: pytest.MonkeyPatch) -> None:
    """Swap in a copy of the backend registry; monkeypatch restores the real one."""
    monkeypatch.setattr(factory, "_REGISTRY", dict(factory._REGISTRY))


@pytest.fixture
def restored_strategies() -> Iterator[None]:
    """Snapshot STRATEGY_REGISTRY and restore it in place on teardown.

    gossip_distort holds a reference to the dict object, so it is restored in place
    rather than replaced.
    """
    snapshot = dict(STRATEGY_REGISTRY)
    try:
        yield
    finally:
        STRATEGY_REGISTRY.clear()
        STRATEGY_REGISTRY.update(snapshot)


# ---------------------------------------------------------------------------
# LLM backend self-registration
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("backend", "module"),
    [
        ("mock", "npc_engine.engines.llm.mock_adapter"),
        ("ollama", "npc_engine.engines.llm.ollama_adapter"),
        ("openai", "npc_engine.engines.llm.openai_adapter"),
    ],
)
def test_builtin_builder_lives_in_its_adapter_module(backend: str, module: str) -> None:
    """Each built-in backend's builder is defined in its adapter, not in factory.py."""
    builder = factory._REGISTRY.get(backend)

    assert builder is not None, f"{backend} backend must be registered"
    assert builder.__module__ == module


def test_importing_stub_adapter_registers_its_builder(
    tmp_path: Path, isolated_backends: None
) -> None:
    """A stub adapter that self-registers on import is the builder the factory holds."""
    before = factory.registered_backends()

    stub = _import_stub(tmp_path, "stub_llm_adapter", _STUB_BACKEND_SOURCE)

    assert factory.registered_backends() == before | {"_stub_backend"}
    assert factory._REGISTRY["_stub_backend"] is stub.build_stub


# ---------------------------------------------------------------------------
# Distortion strategy self-registration
# ---------------------------------------------------------------------------


def test_importing_stub_strategy_registers_it(
    tmp_path: Path, restored_strategies: None
) -> None:
    """A stub strategy that self-registers on import is appended and applied."""
    before = registry_keys()

    stub = _import_stub(tmp_path, "stub_strategy", _STUB_STRATEGY_SOURCE)

    assert registry_keys() == (*before, "_stub_reverse")
    assert STRATEGY_REGISTRY["_stub_reverse"] is stub.reverse_words
    assert STRATEGY_REGISTRY["_stub_reverse"]("a b c") == "c b a"
