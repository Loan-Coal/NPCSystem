"""
conftest.py - Pytest fixtures shared across the unit and integration test suites.

Does NOT: connect to Neo4j, call LLM services, or modify production data.

Dependencies injected: None.
"""

from __future__ import annotations

import functools
import importlib
import pkgutil
import sys
from typing import Callable

import pytest

from npc_engine.scheduler.game_clock import GameClock


@pytest.fixture
def fake_clock() -> GameClock:
    """Return a deterministic GameClock at tick 0 for tick-dependent tests.

    Use this fixture instead of constructing GameClock inline so tests are
    self-documenting about clock behaviour. The clock is purely counter-based
    and never blocks on real time — safe to use without sleeps.
    """
    return GameClock(mode="manual")


@pytest.fixture(autouse=True)
def _clear_singleton_caches() -> None:
    """Clear all lru_cache singletons before and after each test.

    Prevents state leakage between test modules that monkeypatch singletons
    or construct engines with different configurations.
    """
    _clear_all()
    yield
    _clear_all()


@functools.lru_cache(maxsize=1)
def _import_api_modules() -> None:
    """Import every module under npc_engine.api, once per process: the walk costs more than most tests."""
    import npc_engine.api as _api_pkg

    for _finder, modname, _ispkg in pkgutil.walk_packages(
        _api_pkg.__path__, prefix="npc_engine.api."
    ):
        try:
            importlib.import_module(modname)
        except Exception:
            pass


def _collect_api_lru_caches() -> list[Callable]:
    """Discover all lru_cache-wrapped functions in npc_engine.api and its subpackages.

    First ensures every filesystem module under npc_engine.api is imported, then
    collects from sys.modules so that dynamically injected test modules are also found.
    Deduplicates by object identity to avoid double-clearing re-exported functions.

    Returns:
        List of unique callable objects that have a cache_clear attribute.
    """
    _import_api_modules()
    seen_ids: set[int] = set()
    result: list[Callable] = []
    for mod_name, mod in list(sys.modules.items()):
        if mod is None:
            continue
        if mod_name != "npc_engine.api" and not mod_name.startswith("npc_engine.api."):
            continue
        for obj in vars(mod).values():
            if callable(obj) and hasattr(obj, "cache_clear") and id(obj) not in seen_ids:
                seen_ids.add(id(obj))
                result.append(obj)
    return result


def _clear_all() -> None:
    for fn in _collect_api_lru_caches():
        fn.cache_clear()
