"""
test_dialogue_context_cache.py - Unit tests for PartialDialogueContextCache hit/miss behaviour.

Does NOT: connect to Neo4j or any external service.

Dependencies injected: None.
"""

from __future__ import annotations

import time
import pytest

from npc_engine.retrieval.dialogue_context import PartialDialogueContextCache

_NPC_TS = "2026-04-30T10:00:00+00:00"
_NPC_TS_UPDATED = "2026-04-30T10:05:00+00:00"
_PROFILE = "default"


def test_profile_cache_hit_on_same_key() -> None:
    cache = PartialDialogueContextCache(ttl_seconds=300)
    key = cache.build_profile_key(npc_id="npc_1", npc_last_graph_updated_at=_NPC_TS, profile_name=_PROFILE)
    cache.set_profile(key, "cached_context_v1")
    assert cache.get_profile(key) == "cached_context_v1"


def test_profile_cache_miss_when_key_absent() -> None:
    cache = PartialDialogueContextCache(ttl_seconds=300)
    key = cache.build_profile_key(npc_id="npc_1", npc_last_graph_updated_at=_NPC_TS, profile_name=_PROFILE)
    assert cache.get_profile(key) is None


def test_profile_cache_miss_after_npc_mutation() -> None:
    cache = PartialDialogueContextCache(ttl_seconds=300)
    key_before = cache.build_profile_key(npc_id="npc_1", npc_last_graph_updated_at=_NPC_TS, profile_name=_PROFILE)
    cache.set_profile(key_before, "old_context")
    key_after = cache.build_profile_key(npc_id="npc_1", npc_last_graph_updated_at=_NPC_TS_UPDATED, profile_name=_PROFILE)
    assert cache.get_profile(key_after) is None


def test_profile_cache_miss_after_ttl_expiry() -> None:
    cache = PartialDialogueContextCache(ttl_seconds=1)
    key = cache.build_profile_key(npc_id="npc_1", npc_last_graph_updated_at=_NPC_TS, profile_name=_PROFILE)
    cache.set_profile(key, "context")
    time.sleep(1.1)
    assert cache.get_profile(key) is None


def test_beliefs_goals_cache_hit_on_same_key() -> None:
    cache = PartialDialogueContextCache(ttl_seconds=300)
    key = cache.build_beliefs_goals_key(npc_id="npc_1", npc_last_graph_updated_at=_NPC_TS)
    cache.set_beliefs_goals(key, ("beliefs", "goals"))
    assert cache.get_beliefs_goals(key) == ("beliefs", "goals")


def test_beliefs_goals_cache_miss_after_npc_mutation() -> None:
    cache = PartialDialogueContextCache(ttl_seconds=300)
    key_before = cache.build_beliefs_goals_key(npc_id="npc_1", npc_last_graph_updated_at=_NPC_TS)
    cache.set_beliefs_goals(key_before, ("old_beliefs", "old_goals"))
    key_after = cache.build_beliefs_goals_key(npc_id="npc_1", npc_last_graph_updated_at=_NPC_TS_UPDATED)
    assert cache.get_beliefs_goals(key_after) is None


def test_cache_size_tracks_entries() -> None:
    cache = PartialDialogueContextCache(ttl_seconds=300)
    assert cache.size() == 0
    cache.set_profile(
        cache.build_profile_key(npc_id="npc_1", npc_last_graph_updated_at=_NPC_TS, profile_name=_PROFILE),
        "ctx1",
    )
    cache.set_beliefs_goals(
        cache.build_beliefs_goals_key(npc_id="npc_2", npc_last_graph_updated_at=_NPC_TS),
        ("beliefs", "goals"),
    )
    assert cache.size() == 2


def test_cache_rejects_zero_ttl() -> None:
    with pytest.raises(ValueError):
        PartialDialogueContextCache(ttl_seconds=0)
