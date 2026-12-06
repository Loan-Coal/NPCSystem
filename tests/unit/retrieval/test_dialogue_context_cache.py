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


def test_lru_eviction_at_max_entries() -> None:
    """After 401 distinct inserts each sub-cache holds 400 entries and the first key is gone."""
    cache = PartialDialogueContextCache(ttl_seconds=300)
    first_profile_key = cache.build_profile_key(
        npc_id="npc_0", npc_last_graph_updated_at="ts_0", profile_name="default"
    )
    first_beliefs_key = cache.build_beliefs_goals_key(npc_id="npc_0", npc_last_graph_updated_at="ts_0")

    for i in range(401):
        pk = cache.build_profile_key(
            npc_id=f"npc_{i}", npc_last_graph_updated_at=f"ts_{i}", profile_name="default"
        )
        cache.set_profile(pk, f"profile_{i}")
        bk = cache.build_beliefs_goals_key(npc_id=f"npc_{i}", npc_last_graph_updated_at=f"ts_{i}")
        cache.set_beliefs_goals(bk, f"beliefs_{i}")

    assert len(cache._profile) == 400
    assert len(cache._beliefs_goals) == 400
    assert cache.get_profile(first_profile_key) is None
    assert cache.get_beliefs_goals(first_beliefs_key) is None


def test_lru_read_moves_entry_to_end() -> None:
    """A cache hit on key 0 moves it to the end, so key 1 is evicted first."""
    cache = PartialDialogueContextCache(ttl_seconds=300)
    for i in range(400):
        pk = cache.build_profile_key(
            npc_id=f"npc_{i}", npc_last_graph_updated_at=f"ts_{i}", profile_name="default"
        )
        cache.set_profile(pk, f"v_{i}")

    key_0 = cache.build_profile_key(npc_id="npc_0", npc_last_graph_updated_at="ts_0", profile_name="default")
    key_1 = cache.build_profile_key(npc_id="npc_1", npc_last_graph_updated_at="ts_1", profile_name="default")
    cache.get_profile(key_0)

    new_key = cache.build_profile_key(npc_id="npc_401", npc_last_graph_updated_at="ts_401", profile_name="default")
    cache.set_profile(new_key, "new_value")

    assert cache.get_profile(key_0) is not None
    assert cache.get_profile(key_1) is None
