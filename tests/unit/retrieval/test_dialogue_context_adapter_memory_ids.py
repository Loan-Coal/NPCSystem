"""
Layer: tests
Purpose: Pin that memory ids are read from the serialized context's npc.memories path.
"""

from __future__ import annotations

import json

from npc_engine.retrieval.dialogue_context.dialogue_context_adapter import _extract_used_memory_ids


def test_ids_come_from_npc_memories_and_player_memories() -> None:
    """Both memory lists under the npc object contribute their ids."""
    ctx = {"npc": {"memories": [{"id": "m1"}], "player_memories": [{"id": "m2"}, {"x": 1}]}}
    assert _extract_used_memory_ids(json.dumps(ctx)) == ["m1", "m2"]


def test_malformed_or_missing_npc_yields_nothing() -> None:
    """Bad JSON, or a context without an npc object, gives an empty list."""
    assert _extract_used_memory_ids("not json") == []
    assert _extract_used_memory_ids(json.dumps({"memories": [{"id": "m1"}]})) == []
