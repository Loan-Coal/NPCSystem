"""
Module: test_singleton_cleanup
Layer: tests/unit/conformance
Purpose: Verify that every lru_cache singleton in npc_engine.api is cleared
         between tests via the discovery-based _clear_all implementation in conftest.
Does NOT: connect to Neo4j, call LLM services, or construct any engine.
Dependencies injected: None.
"""

from __future__ import annotations

import sys
import types
from functools import lru_cache

import pytest


PREVIOUSLY_MISSING: frozenset[str] = frozenset(
    {
        "get_knowledge_extraction_engine",
        "get_engine_status_store",
        "get_agenda_engine",
        "get_chapter_engine",
        "get_investigation_engine",
        "get_need_decay_engine",
        "get_negotiation_store",
    }
)


def test_discovery_finds_all_api_lru_caches() -> None:
    """Discovery finds every lru_cache function in npc_engine.api, including previously-missing singletons."""
    from tests.conftest import _collect_api_lru_caches

    names = {fn.__name__ for fn in _collect_api_lru_caches()}
    missing = PREVIOUSLY_MISSING - names
    assert not missing, f"Discovery missed: {sorted(missing)}"


def test_discovery_finds_dynamically_added_module_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    """Discovery picks up an lru_cache function injected into npc_engine.api at test time."""
    from tests.conftest import _collect_api_lru_caches

    fake_mod = types.ModuleType("npc_engine.api._test_fixture_singleton_cleanup")

    @lru_cache
    def _test_fixture_fn() -> object:
        """Fixture singleton — discovered by test."""
        return object()

    fake_mod._test_fixture_fn = _test_fixture_fn
    monkeypatch.setitem(
        sys.modules,
        "npc_engine.api._test_fixture_singleton_cleanup",
        fake_mod,
    )

    names = {fn.__name__ for fn in _collect_api_lru_caches()}
    assert "_test_fixture_fn" in names, (
        "_test_fixture_fn injected into sys.modules was not found by discovery"
    )
