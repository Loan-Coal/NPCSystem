"""
test_dialogue_handler_fallback_v14.py - Unit test for dialogue handler error propagation.

Does NOT: call live LLM services; open Neo4j sessions.

Dependencies injected: fake LLM client, mock DialogueGraphPort, mock DialogueContextPort.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
_CANNED_DIR = str(_REPO_ROOT / "prompts" / "canned")

from npc_engine.api.schemas import DialogueRequest
from npc_engine.engines.dialogue.dialogue_handler import DialogueHandler, LLM_VALIDATION_FAILURES_METRIC
from npc_engine.services.moderation import build_input_check, build_output_check
from npc_engine.engines.dialogue.session_store import SessionStore
from npc_engine.scheduler.game_clock import GameClock
from npc_engine.engines.llm_config_models import (
    EngineModelConfig,
    EngineFallbackPolicy,
    EngineModelParams,
    EnginePromptRef,
    EngineTimeoutsMs,
)
from npc_engine.utils.errors import LLMOutputError, LLMRequestError, LLMTimeoutError
from npc_engine.utils.metrics import get_counter_value, reset_metrics_registry


def _make_engine_model_config() -> EngineModelConfig:
    return EngineModelConfig(
        engine="dialogue",
        llm=EngineModelParams(
            backend="mock",
            model="mock",
            temperature=0.7,
            max_tokens=512,
            top_p=0.95,
            stop_sequences=[],
        ),
        prompt=EnginePromptRef(name="dialogue_main", version="v1"),
        output_schema_ref="dialogue_response_v1",
        fallback=EngineFallbackPolicy(policy="graceful_degradation", tiers=["full", "graph_only", "canned"]),
        timeouts_ms=EngineTimeoutsMs(full=30000, graph_only=10000, canned=100),
    )


class MinimalLLMClient:
    """Minimal fake client for DialogueHandler construction in tests."""

    async def generate(self, prompt: str, max_tokens: int, temperature: float, top_p=None, stop_sequences=None, system=None, seed=None) -> str:
        return "ok"

    async def generate_structured(self, prompt: str, schema: dict[str, Any], max_tokens: int, top_p=None, stop_sequences=None, system=None, seed=None) -> dict[str, Any]:
        return {
            "npc_response": "I need a moment to think.",
            "relation_deltas": {"trust": 0, "fear": 0, "affection": 0},
            "mood_update": None,
            "action": {"type": "speak", "target_id": None, "parameters": {}},
            "facial_expression": {"type": "neutral", "intensity": 20},
        }

    def model_name(self) -> str:
        return "mock"


class FakeEmotionUpdater:
    """Deterministic emotion updater for dialogue handler tests."""

    def __init__(self) -> None:
        self.last_tick: int = 0

    async def get_state(self, npc_id: str):
        return SimpleNamespace(label="neutral")

    async def apply_dialogue_mood(self, npc_id: str, mood_update: str | None, tick: int = 0):
        self.last_tick = tick
        return SimpleNamespace(label=mood_update or "neutral", valence=0)


@pytest.fixture()
def mock_dialogue_repo() -> MagicMock:
    """Mock DialogueGraphPort — no session held."""
    repo = AsyncMock()
    repo.get_npc_archetype = AsyncMock(return_value=None)
    repo.get_npc_voice_descriptor = AsyncMock(return_value=None)
    repo.get_world_state = AsyncMock(return_value=None)
    repo.apply_relation_deltas = AsyncMock(return_value=None)
    repo.set_routine_override = AsyncMock(return_value=None)
    return repo


@pytest.fixture()
def mock_dialogue_context() -> MagicMock:
    """Mock DialogueContextPort returning empty context string."""
    ctx = AsyncMock()
    ctx.build_context = AsyncMock(return_value=("{}", [], None))
    return ctx


def _make_handler(
    emotion_updater=None,
    mock_dialogue_repo=None,
    mock_dialogue_context=None,
    extra_settings=None,
    clock=None,
) -> DialogueHandler:
    """Build a minimal DialogueHandler for tests."""
    settings_ns = {
        "CANNED_RESPONSES_DIR": _CANNED_DIR,
        "LOG_LLM_PROMPTS": False,
    }
    if extra_settings:
        settings_ns.update(extra_settings)
    return DialogueHandler(
        settings=SimpleNamespace(**settings_ns),
        llm_client=MinimalLLMClient(),
        llm_config=SimpleNamespace(),
        engine_model_config=_make_engine_model_config(),
        session_store=SessionStore(ttl_seconds=300, max_turns=10),
        emotion_updater=emotion_updater or FakeEmotionUpdater(),
        input_mod=build_input_check("mature"),
        output_mod=build_output_check("mature"),
        dialogue_repo=mock_dialogue_repo or AsyncMock(),
        dialogue_context=mock_dialogue_context or AsyncMock(build_context=AsyncMock(return_value=("{}", [], None))),
        clock=clock or GameClock(mode="game_driven"),
    )


def setup_function() -> None:
    reset_metrics_registry()


@pytest.mark.asyncio
async def test_dialogue_handler_raises_on_validation_failure(
    mock_dialogue_repo,
    mock_dialogue_context,
    monkeypatch,
) -> None:
    """Dialogue handler raises LLMOutputError when parser validation fails (DEC-381)."""
    monkeypatch.setattr(
        "npc_engine.engines.dialogue.dialogue_handler.build_dialogue_prompt",
        lambda request, serialized_context: "prompt",
    )
    handler = _make_handler(
        mock_dialogue_repo=mock_dialogue_repo,
        mock_dialogue_context=mock_dialogue_context,
    )
    handler._llm.generate_response = AsyncMock(return_value={"bad": "payload"})

    with pytest.raises(LLMOutputError):
        await handler.handle(
            DialogueRequest(
                player_id="player_1",
                npc_id="npc_1",
                player_message="hello",
                location_id="loc_1",
                session_id="session_1",
            )
        )

    assert get_counter_value(LLM_VALIDATION_FAILURES_METRIC, labels={"engine": "dialogue"}) == 1.0


@pytest.mark.asyncio
async def test_validation_error_propagates_regardless_of_archetype(
    mock_dialogue_repo,
    mock_dialogue_context,
    monkeypatch,
) -> None:
    """Invalid output raises LLMOutputError for any NPC archetype (DEC-381)."""
    mock_dialogue_repo.get_npc_archetype = AsyncMock(return_value="guard")
    monkeypatch.setattr(
        "npc_engine.engines.dialogue.dialogue_handler.build_dialogue_prompt",
        lambda request, serialized_context: "prompt",
    )
    handler = _make_handler(
        mock_dialogue_repo=mock_dialogue_repo,
        mock_dialogue_context=mock_dialogue_context,
    )
    handler._llm.generate_response = AsyncMock(return_value={"bad": "payload"})

    with pytest.raises(LLMOutputError):
        await handler.handle(
            DialogueRequest(
                player_id="player_1", npc_id="captain_sorn", player_message="hello",
                location_id="loc_1", session_id="session_1",
            )
        )


@pytest.mark.asyncio
async def test_apply_relation_and_emotion_passes_tick(
    mock_dialogue_repo,
    mock_dialogue_context,
    monkeypatch,
) -> None:
    """DialogueHandler must pass the authoritative game tick to apply_dialogue_mood."""
    monkeypatch.setattr(
        "npc_engine.engines.dialogue.dialogue_handler.build_dialogue_prompt",
        lambda request, serialized_context: "prompt",
    )
    fake_updater = FakeEmotionUpdater()
    clock = GameClock(mode="game_driven")
    await clock.advance(tick_delta=42, time_delta_seconds=0)
    handler = _make_handler(
        emotion_updater=fake_updater,
        mock_dialogue_repo=mock_dialogue_repo,
        mock_dialogue_context=mock_dialogue_context,
        clock=clock,
    )

    await handler.handle(
        DialogueRequest(
            player_id="player_1",
            npc_id="npc_1",
            player_message="hello",
            location_id="loc_1",
            session_id="session_1",
        )
    )

    assert fake_updater.last_tick == 42, (
        "apply_dialogue_mood must receive the injected GameClock tick, not a wall-clock "
        "timestamp (ISSUE-165)"
    )


# ---------------------------------------------------------------------------
# DEC-381: failed turns raise and save nothing
# ---------------------------------------------------------------------------


def _make_write_tracking_handler(
    *,
    monkeypatch,
    mock_dialogue_repo,
    mock_dialogue_context,
):
    """Build a handler with write-tracking mocks; return (handler, writes_list)."""
    writes: list[str] = []

    monkeypatch.setattr(
        "npc_engine.engines.dialogue.dialogue_handler.build_dialogue_prompt",
        lambda request, serialized_context: "prompt",
    )

    async def _apply_relation_spy(**kwargs):
        writes.append("relation")

    async def _apply_mood_spy(npc_id, mood_update, tick=0):
        writes.append("emotion")
        return SimpleNamespace(label=mood_update or "neutral", valence=0, arousal=0)

    mock_dialogue_repo.apply_relation_deltas = AsyncMock(side_effect=_apply_relation_spy)

    emotion_updater = SimpleNamespace(
        get_state=AsyncMock(return_value=SimpleNamespace(label="neutral")),
        apply_dialogue_mood=AsyncMock(side_effect=_apply_mood_spy),
    )

    mock_session_store = AsyncMock(spec=SessionStore)
    mock_session_store.get_turns = AsyncMock(return_value=[])
    mock_session_store.append_turns = AsyncMock(side_effect=lambda **kwargs: writes.append("session"))

    mock_memory_engine = AsyncMock()
    mock_memory_engine.create_from_arousal = AsyncMock(
        side_effect=lambda **kwargs: writes.append("memory")
    )

    mock_knowledge_engine = AsyncMock()
    mock_knowledge_engine.process = AsyncMock(
        side_effect=lambda **kwargs: writes.append("knowledge")
    )

    handler = _make_handler(
        emotion_updater=emotion_updater,
        mock_dialogue_repo=mock_dialogue_repo,
        mock_dialogue_context=mock_dialogue_context,
    )
    handler._session_store = mock_session_store
    handler._memory_engine = mock_memory_engine
    handler._knowledge_engine = mock_knowledge_engine

    return handler, writes


_REQUEST = DialogueRequest(
    player_id="player_1", npc_id="npc_1", player_message="hello",
    location_id="loc_1", session_id="session_1",
)


@pytest.mark.asyncio
async def test_llm_timeout_raises_and_saves_nothing(
    mock_dialogue_repo, mock_dialogue_context, monkeypatch,
) -> None:
    """RED anchor (T43.3a): LLMTimeoutError from LLM must propagate; no writes may happen."""
    handler, writes = _make_write_tracking_handler(
        monkeypatch=monkeypatch,
        mock_dialogue_repo=mock_dialogue_repo,
        mock_dialogue_context=mock_dialogue_context,
    )
    handler._llm.generate_response = AsyncMock(
        side_effect=LLMTimeoutError(model="mock", timeout_s=30.0)
    )

    with pytest.raises(LLMTimeoutError):
        await handler.handle(_REQUEST)

    assert writes == [], f"Expected no writes on LLMTimeoutError, got: {writes}"


@pytest.mark.asyncio
async def test_llm_request_error_raises_and_saves_nothing(
    mock_dialogue_repo, mock_dialogue_context, monkeypatch,
) -> None:
    """LLMRequestError from LLM must propagate; no writes may happen."""
    handler, writes = _make_write_tracking_handler(
        monkeypatch=monkeypatch,
        mock_dialogue_repo=mock_dialogue_repo,
        mock_dialogue_context=mock_dialogue_context,
    )
    handler._llm.generate_response = AsyncMock(
        side_effect=LLMRequestError(model="mock", detail="transport_error")
    )

    with pytest.raises(LLMRequestError):
        await handler.handle(_REQUEST)

    assert writes == [], f"Expected no writes on LLMRequestError, got: {writes}"


@pytest.mark.asyncio
async def test_invalid_output_raises_and_saves_nothing(
    mock_dialogue_repo, mock_dialogue_context, monkeypatch,
) -> None:
    """LLMOutputError from invalid output must propagate; no writes may happen."""
    handler, writes = _make_write_tracking_handler(
        monkeypatch=monkeypatch,
        mock_dialogue_repo=mock_dialogue_repo,
        mock_dialogue_context=mock_dialogue_context,
    )
    handler._llm.generate_response = AsyncMock(return_value={"bad": "payload"})

    with pytest.raises(LLMOutputError):
        await handler.handle(_REQUEST)

    assert writes == [], f"Expected no writes on invalid output, got: {writes}"


@pytest.mark.asyncio
async def test_blocked_output_raises_and_saves_nothing(
    mock_dialogue_repo, mock_dialogue_context, monkeypatch,
) -> None:
    """LLMOutputError(reason='blocked') must be raised when output exceeds ceiling; no writes."""
    handler, writes = _make_write_tracking_handler(
        monkeypatch=monkeypatch,
        mock_dialogue_repo=mock_dialogue_repo,
        mock_dialogue_context=mock_dialogue_context,
    )

    with patch.object(handler._output_mod, "is_over_ceiling", return_value=True):
        with pytest.raises(LLMOutputError) as exc_info:
            await handler.handle(_REQUEST)

    assert exc_info.value.reason == "blocked"
    assert writes == [], f"Expected no writes on blocked output, got: {writes}"
