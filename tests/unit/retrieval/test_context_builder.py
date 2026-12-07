"""
test_context_builder.py - Unit tests for end-to-end serialized context assembly.

Does NOT: execute real Neo4j queries.

Dependencies injected: Monkeypatched retrieval and world readers.
"""

import json
from collections.abc import Callable

import pytest

from npc_engine.config import Settings
from npc_engine.retrieval.context import build_serialized_context_with_receipt
from npc_engine.retrieval.context.context_builder import _enforce_final_serialized_budget, _estimate_tokens
from npc_engine.retrieval.context import ContextItem, MergedContext
from npc_engine.retrieval.context import serialize_context
from npc_engine.retrieval.embedding import VectorSearchResult
from npc_engine.schema.context_config_models import LLMConfig, RelevanceWeights, TierBudgetTokens
from tests.unit.conftest import null_session_factory


class FakeEmbeddingIndex:
    """Simple fake embedding index for builder tests."""

    def __init__(self, rows: list[VectorSearchResult]):
        self._rows = rows

    async def search(self, query: str, top_k: int, filter_ids=None) -> list[VectorSearchResult]:
        results = self._rows[:top_k]
        if filter_ids is not None:
            results = [r for r in results if r["id"] in filter_ids]
        return results


def _llm_config() -> LLMConfig:
    return LLMConfig(
        prompt_schema_version="v1.4",
        compression_prompt_version="v1.4",
        tier_budget_tokens=TierBudgetTokens(tier_a=4000, tier_b=3000, tier_c=2000),
        session_turns_budget_tokens=1200,
        compression_trigger_ratio=0.85,
        max_proximity_hops=2,
        relevance_weights=RelevanceWeights(
            recency=0.30,
            severity=0.20,
            proximity=0.20,
            relation=0.20,
            quest=0.10,
        ),
    )


@pytest.mark.asyncio
async def test_builder_outputs_fixed_schema_with_emotion(
    monkeypatch: pytest.MonkeyPatch, patch_graph_calls: Callable
) -> None:
    patch_graph_calls(
        tier_a_items=[
            ContextItem(
                key="character:npc_1",
                text='{"id":"npc_1","name":"Aldric"}',
                tier="tierA",
                priority=100,
            )
        ],
    )

    settings = Settings(
        API_KEY_SECRET="npc_dev_secret_2026_alpha",
        NEO4J_URI="bolt://localhost:7687",
        NEO4J_USER="neo4j",
        NEO4J_PASSWORD="password",
        PROMPT_TOKEN_BUDGET=800,
    )

    serialized, _receipt = await build_serialized_context_with_receipt(
        session_factory=null_session_factory,
        settings=settings,
        llm_config=_llm_config(),
        embedding_index=FakeEmbeddingIndex(rows=[]),
        npc_id="npc_1",
        player_message="hello",
        session_turns=["player: hi"],
    )
    payload = json.loads(serialized)
    assert payload["npc"]["emotion"]["current_mood"] == "anxious"
    assert "recent_session_turns" in payload


@pytest.mark.asyncio
async def test_builder_surfaces_canonical_emotion_store_mood(
    monkeypatch: pytest.MonkeyPatch, patch_graph_calls: Callable
) -> None:
    """F3.2/DEC-099: a canonical EmotionStore mood (emotion_state) wins over the stale
    character.current_mood graph property and is carried as the dialogue-context mood line."""
    patch_graph_calls(
        tier_a_items=[
            ContextItem(key="character:npc_1", text='{"id":"npc_1","name":"Aldric"}',
                        tier="tierA", priority=100),
        ],
    )
    settings = Settings(
        API_KEY_SECRET="npc_dev_secret_2026_alpha",
        NEO4J_URI="bolt://localhost:7687", NEO4J_USER="neo4j", NEO4J_PASSWORD="password",
        PROMPT_TOKEN_BUDGET=800,
    )

    serialized, _receipt = await build_serialized_context_with_receipt(
        session_factory=null_session_factory,
        settings=settings, llm_config=_llm_config(), embedding_index=FakeEmbeddingIndex(rows=[]),
        npc_id="npc_1", player_message="hello", session_turns=["player: hi"],
        emotion_state={"current_mood": "furious"},  # canonical EmotionStore snapshot
    )
    payload = json.loads(serialized)
    # Canonical mood wins over the character bundle's stale "anxious".
    assert payload["npc"]["emotion"]["current_mood"] == "furious"


@pytest.mark.asyncio
async def test_builder_enforces_final_serialized_budget(
    monkeypatch: pytest.MonkeyPatch, patch_graph_calls: Callable
) -> None:
    patch_graph_calls(
        tier_a_items=[
            ContextItem(key="event:0", text='{"summary":"x"}', tier="tierA", priority=10),
            ContextItem(key="event:1", text='{"summary":"y"}', tier="tierA", priority=9),
        ],
    )

    settings = Settings(
        API_KEY_SECRET="npc_dev_secret_2026_alpha",
        NEO4J_URI="bolt://localhost:7687",
        NEO4J_USER="neo4j",
        NEO4J_PASSWORD="password",
        PROMPT_TOKEN_BUDGET=200,
    )

    serialized, _receipt = await build_serialized_context_with_receipt(
        session_factory=null_session_factory,
        settings=settings,
        llm_config=_llm_config(),
        embedding_index=FakeEmbeddingIndex(rows=[{"id": "r1", "score": 1.0, "payload": {"summary": "z" * 300}}]),
        npc_id="npc_1",
        player_message="hello",
        session_turns=["player: hi"],
    )

    estimated_tokens = max(1, (len(serialized) + 3) // 4)
    assert estimated_tokens <= settings.PROMPT_TOKEN_BUDGET


@pytest.mark.asyncio
async def test_builder_passes_the_scope_minus_known_events_as_filter_to_embedding_index(
    monkeypatch: pytest.MonkeyPatch, patch_graph_calls: Callable
) -> None:
    """The filter is the SCOPE minus what the NPC already knows (DEC-209).

    Replaces test_builder_passes_known_event_ids_as_filter_to_embedding_index, which
    pinned the opposite: the known events as a WHITELIST, restricting tier B to facts
    tier A already carries. That made the tier redundant by construction.
    """

    captured: dict = {}

    class CapturingEmbeddingIndex:
        async def search(self, query: str, top_k: int, filter_ids=None) -> list[VectorSearchResult]:
            captured["filter_ids"] = filter_ids
            return []

    async def fake_known_event_ids_non_empty(session, npc_id):
        return {"evt_1", "evt_2"}

    async def fake_scope(session, *, npc_id):
        return {"evt_1", "evt_2", "evt_unknown", "loc_market"}

    patch_graph_calls()
    monkeypatch.setattr(
        "npc_engine.retrieval.context.context_graph_readers.get_known_event_ids_for_npc",
        fake_known_event_ids_non_empty,
    )
    monkeypatch.setattr(
        "npc_engine.retrieval.context.context_graph_readers.get_rag_scope_ids_for_npc",
        fake_scope,
    )

    settings = Settings(
        API_KEY_SECRET="npc_dev_secret_2026_alpha",
        NEO4J_URI="bolt://localhost:7687",
        NEO4J_USER="neo4j",
        NEO4J_PASSWORD="password",
        PROMPT_TOKEN_BUDGET=2500,
    )

    await build_serialized_context_with_receipt(
        session_factory=null_session_factory,
        settings=settings,
        llm_config=_llm_config(),
        embedding_index=CapturingEmbeddingIndex(),
        npc_id="npc_1",
        player_message="hello",
        session_turns=[],
    )

    assert captured.get("filter_ids") == {"evt_unknown", "loc_market"}


@pytest.mark.asyncio
async def test_builder_never_searches_at_all_when_the_scope_is_empty(
    monkeypatch: pytest.MonkeyPatch, patch_graph_calls: Callable
) -> None:
    """An empty scope means NO RAG (DEC-209).

    Replaces test_builder_passes_no_filter_when_known_event_ids_empty, which pinned
    filter_ids=None — an unfiltered sweep of the whole store for any NPC that knows
    nothing, which is 7 of the 22 NPCs in the eval world.
    """

    captured: dict = {"called": False}

    class CapturingEmbeddingIndex:
        async def search(self, query: str, top_k: int, filter_ids=None) -> list[VectorSearchResult]:
            captured["called"] = True
            return []

    async def fake_empty_scope(session, *, npc_id):
        return set()

    patch_graph_calls()
    monkeypatch.setattr(
        "npc_engine.retrieval.context.context_graph_readers.get_rag_scope_ids_for_npc",
        fake_empty_scope,
    )

    settings = Settings(
        API_KEY_SECRET="npc_dev_secret_2026_alpha",
        NEO4J_URI="bolt://localhost:7687",
        NEO4J_USER="neo4j",
        NEO4J_PASSWORD="password",
        PROMPT_TOKEN_BUDGET=2500,
    )

    await build_serialized_context_with_receipt(
        session_factory=null_session_factory,
        settings=settings,
        llm_config=_llm_config(),
        embedding_index=CapturingEmbeddingIndex(),
        npc_id="npc_1",
        player_message="hello",
        session_turns=[],
    )

    assert captured["called"] is False


def test_final_serialized_budget_drops_tier_c_before_tier_b_when_over_budget() -> None:
    merged = MergedContext(
        items=[
            ContextItem(key="world", text='{"epoch":"age_of_peace"}', tier="tier0", priority=100),
            ContextItem(key="session", text='["player: hi"]', tier="tierA", priority=99),
            ContextItem(key="rag:b", text=("B" * 200), tier="tierB", priority=30),
            ContextItem(key="rag:c", text=("C" * 200), tier="tierC", priority=30),
        ]
    )
    one_drop_context = merged.model_copy(
        update={
            "items": [item for item in merged.items if item.key != "rag:c"],
        }
    )
    one_drop_budget = _estimate_tokens(serialize_context(context=one_drop_context))

    serialized = _enforce_final_serialized_budget(context=merged, budget=one_drop_budget)

    assert "BBBB" in serialized
    assert "CCCC" not in serialized


# ---------------------------------------------------------------------------
# EXP-204: top unmet need surfaces in dialogue context (Tier B, trim-first)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_top_unmet_need_appears_in_context(
    monkeypatch: pytest.MonkeyPatch, patch_graph_calls: Callable
) -> None:
    """An NPC with an urgent unmet need gets a 'top_need' key in the serialized context.

    The need line is a Tier B optional item (trim-first). With a generous budget
    it must survive into the final serialized output.
    """
    urgent_need = {
        "need_id": "need_hunger_1",
        "kind": "hunger",
        "level": 15,
        "decay_rate": 5,
        "character_id": "npc_1",
    }

    async def fake_needs(session, character_id, below=None, limit=None):
        return [urgent_need]

    patch_graph_calls()
    monkeypatch.setattr(
        "npc_engine.retrieval.context.context_graph_readers.get_needs_for_character",
        fake_needs,
    )

    settings = Settings(
        API_KEY_SECRET="npc_dev_secret_2026_alpha",
        NEO4J_URI="bolt://localhost:7687",
        NEO4J_USER="neo4j",
        NEO4J_PASSWORD="password",
        PROMPT_TOKEN_BUDGET=2500,
    )

    serialized, _receipt = await build_serialized_context_with_receipt(
        session_factory=null_session_factory,
        settings=settings,
        llm_config=_llm_config(),
        embedding_index=FakeEmbeddingIndex(rows=[]),
        npc_id="npc_1",
        player_message="hello",
        session_turns=[],
    )

    payload = json.loads(serialized)
    assert "top_need" in payload.get("npc", {}), (
        "Expected 'top_need' under npc key when NPC has an urgent unmet need"
    )
    assert payload["npc"]["top_need"]["kind"] == "hunger"
    assert payload["npc"]["top_need"]["level"] == 15


@pytest.mark.asyncio
async def test_no_top_need_when_npc_has_no_needs(
    monkeypatch: pytest.MonkeyPatch, patch_graph_calls: Callable
) -> None:
    """When get_needs_for_character returns [], 'top_need' must be absent (or None)."""

    async def fake_no_needs(session, character_id, below=None, limit=None):
        return []

    patch_graph_calls()
    monkeypatch.setattr(
        "npc_engine.retrieval.context.context_graph_readers.get_needs_for_character",
        fake_no_needs,
    )

    settings = Settings(
        API_KEY_SECRET="npc_dev_secret_2026_alpha",
        NEO4J_URI="bolt://localhost:7687",
        NEO4J_USER="neo4j",
        NEO4J_PASSWORD="password",
        PROMPT_TOKEN_BUDGET=2500,
    )

    serialized, _receipt = await build_serialized_context_with_receipt(
        session_factory=null_session_factory,
        settings=settings,
        llm_config=_llm_config(),
        embedding_index=FakeEmbeddingIndex(rows=[]),
        npc_id="npc_1",
        player_message="hello",
        session_turns=[],
    )

    payload = json.loads(serialized)
    # Either key absent or explicitly None — either is acceptable
    assert payload.get("npc", {}).get("top_need") is None, (
        "Expected no top_need when NPC has no needs"
    )


# ---------------------------------------------------------------------------
# EXP-211: player-scoped memory surfaces in dialogue context
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_player_scoped_memory_in_context(
    monkeypatch: pytest.MonkeyPatch, patch_graph_calls: Callable
) -> None:
    """Memories tagged with the requesting player_id must appear under 'player_memories'
    in the serialized context; memories for a different player must not appear there."""
    player_memory = {
        "id": "mem-001",
        "content": "The hero saved the village",
        "vividness": 80,
        "emotional_charge": 60,
        "subject_player_id": "player_hero",
        "recall_count": 3,
        "never_forget": False,
        "created_at_game_time": '{"year":1,"season":"spring","day":1,"time_of_day":"morning"}',
    }

    async def fake_player_memories(session, *, npc_id, player_id, k=5):
        if player_id == "player_hero":
            return [player_memory]
        return []

    patch_graph_calls()
    monkeypatch.setattr(
        "npc_engine.retrieval.context.context_graph_readers.get_player_memories_for_npc",
        fake_player_memories,
    )

    settings = Settings(
        API_KEY_SECRET="npc_dev_secret_2026_alpha",
        NEO4J_URI="bolt://localhost:7687",
        NEO4J_USER="neo4j",
        NEO4J_PASSWORD="password",
        PROMPT_TOKEN_BUDGET=2500,
    )

    # Request as the matching player — memory must surface
    serialized, _receipt = await build_serialized_context_with_receipt(
        session_factory=null_session_factory,
        settings=settings,
        llm_config=_llm_config(),
        embedding_index=FakeEmbeddingIndex(rows=[]),
        npc_id="npc_1",
        player_message="do you remember what happened?",
        session_turns=[],
        player_id="player_hero",
    )
    payload = json.loads(serialized)
    assert "player_memories" in payload.get("npc", {}), (
        "Expected 'player_memories' in context when NPC has memories for the requesting player"
    )

    # Request as a different player — memory must be absent
    serialized_other, _receipt = await build_serialized_context_with_receipt(
        session_factory=null_session_factory,
        settings=settings,
        llm_config=_llm_config(),
        embedding_index=FakeEmbeddingIndex(rows=[]),
        npc_id="npc_1",
        player_message="do you remember what happened?",
        session_turns=[],
        player_id="player_villain",
    )
    payload_other = json.loads(serialized_other)
    # The SLOT is always present now -- the generated serializer emits every declared slot
    # unconditionally so the prompt's shape cannot vary between turns or between A/B arms.
    # What must not leak is the CONTENT: another player's memories.
    assert payload_other.get("npc", {}).get("player_memories") == [], (
        "Expected no player memories for a different player"
    )


# ---------------------------------------------------------------------------
# Retrieval profiles — the default path must not move
# ---------------------------------------------------------------------------


def _profile_settings():
    return Settings(
        API_KEY_SECRET="npc_dev_secret_2026_alpha",
        NEO4J_URI="bolt://localhost:7687",
        NEO4J_USER="neo4j",
        NEO4J_PASSWORD="password",
        PROMPT_TOKEN_BUDGET=800,
    )


async def _build(patch_graph_calls: Callable, **kwargs) -> str:
    patch_graph_calls(
        tier_a_items=[
            ContextItem(key="character:npc_1", text='{"id":"npc_1","name":"Aldric"}',
                        tier="tierA", priority=100),
        ],
    )
    serialized, _receipt = await build_serialized_context_with_receipt(
        session_factory=null_session_factory,
        settings=_profile_settings(),
        llm_config=_llm_config(),
        embedding_index=FakeEmbeddingIndex(rows=[]),
        npc_id="npc_1",
        player_message="hello",
        session_turns=["player: hi"],
        **kwargs,
    )
    return serialized


@pytest.mark.asyncio
async def test_no_profile_and_explicit_default_profile_are_byte_identical(
    monkeypatch: pytest.MonkeyPatch, patch_graph_calls: Callable
) -> None:
    """THE guard for the whole A/B feature.

    Introducing profiles must not itself be an engine change. If the default path moves
    even by a byte, every arm generated after it is incomparable with every arm before it,
    and the A/B machinery would be measuring its own plumbing. Asserted byte-for-byte, the
    same standard EVAL-P0.2 held the src-free adapter refactor to.
    """
    without = await _build(patch_graph_calls)
    with_default = await _build(patch_graph_calls, retrieval_profile="default")

    assert without == with_default


@pytest.mark.asyncio
async def test_unknown_profile_raises_rather_than_silently_using_the_default(
    monkeypatch: pytest.MonkeyPatch, patch_graph_calls: Callable
) -> None:
    """A typo must not produce a run that records a profile it never used."""
    from npc_engine.utils.errors import RetrievalProfileNotFoundError

    with pytest.raises(RetrievalProfileNotFoundError):
        await _build(patch_graph_calls, retrieval_profile="no_such_profile")


@pytest.mark.asyncio
async def test_profile_can_disable_rag_independently_of_the_skip_rag_argument(
    monkeypatch: pytest.MonkeyPatch, patch_graph_calls: Callable
) -> None:
    """skip_rag has been a call-site argument; a profile must be able to set it too,
    or 'no RAG' cannot be an A/B arm."""
    from npc_engine.schema.context_config_models import LLMConfig
    from npc_engine.schema.retrieval_profile_models import RetrievalProfile

    base = _llm_config()
    cfg = LLMConfig(
        **{**base.model_dump(), "retrieval_profiles": {
            "no_rag": RetrievalProfile(
                weight_profile=None, rag_top_k=5, graph_rag_top_k=5, events_limit=5,
                cross_encoder_enabled=False, skip_rag=True,
            )
        }}
    )
    patch_graph_calls(tier_a_items=[
        ContextItem(key="character:npc_1", text='{"id":"npc_1","name":"Aldric"}',
                    tier="tierA", priority=100)])

    serialized, _receipt = await build_serialized_context_with_receipt(
        session_factory=null_session_factory,
        settings=_profile_settings(), llm_config=cfg,
        embedding_index=FakeEmbeddingIndex(rows=[]), npc_id="npc_1",
        player_message="hello", session_turns=["player: hi"],
        retrieval_profile="no_rag",
    )

    assert isinstance(json.loads(serialized), dict)
