"""
test_quest_lifecycle_engine_v14.py - Unit tests for P3 quest lifecycle transitions.

Does NOT: execute real Neo4j writes. All graph calls go through mock ports.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import BaseModel, ConfigDict

from npc_engine.config import Settings
from npc_engine.engines.quest.models import QuestObjectiveInput, QuestTransitionMeta
from npc_engine.engines.quest.quest_lifecycle_engine import QuestLifecycleEngine
from npc_engine.engines.quest.quest_offer_service import QuestOfferService
from npc_engine.type_registry.contracts import TypeRegistry
from npc_engine.utils.errors import QuestTransitionError
from npc_engine.scheduler.game_clock import GameClock


class _FakeEventModel(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str = ""
    summary: str = ""
    provenance: dict = {}


def _fake_registry() -> TypeRegistry:
    return TypeRegistry(schema_version="1.0", node_models={"event": _FakeEventModel})


def _settings() -> Settings:
    return Settings(API_KEY_SECRET="local_dev_secret_change_this_2026")


def _meta() -> QuestTransitionMeta:
    return QuestTransitionMeta(
        request_id="req-quest-1",
        actor_id="player-1",
        reason="story_progression",
        idempotency_key="idem-quest-1",
        idempotency_request_hash="hash-quest-1",
    )


# ---------------------------------------------------------------------------
# Mock repo factories
# ---------------------------------------------------------------------------


def _make_lifecycle_repo(state_store: dict) -> Any:
    """Return a mock QuestLifecycleGraphPort backed by an in-memory store."""
    from npc_engine.world.world_state import WorldState

    repo = MagicMock()

    async def _get_quest_state(*, quest_id: str, player_id: str) -> dict | None:
        return state_store.get((quest_id, player_id))

    async def _persist_state_and_event(
        *, quest_id: str, player_id: str, state_payload: dict, event_node: Any
    ) -> dict:
        state_store[(quest_id, player_id)] = dict(state_payload)
        return dict(state_payload)

    repo.get_quest_state = _get_quest_state
    repo.persist_state_and_event = _persist_state_and_event
    repo.emit_lifecycle_event = AsyncMock()
    repo.update_quest_node_status = AsyncMock()
    repo.get_world_state = AsyncMock(return_value=WorldState(
        id="world", year=1, season="spring", day=1, time_of_day="morning",
    ))
    return repo


def _make_offer_repo(state_store: dict, quest_node: dict | None = None) -> Any:
    """Return a mock QuestOfferGraphPort backed by an in-memory store."""
    repo = MagicMock()

    repo.get_quest = AsyncMock(return_value=quest_node)
    repo.update_quest_node_status = AsyncMock()

    async def _offer_quest_atomic(
        *, quest_id: str, player_id: str, state_payload: dict, event_node: Any
    ) -> dict:
        key = (quest_id, player_id)
        if key not in state_store:
            state_store[key] = dict(state_payload)
        return dict(state_store[key])

    repo.offer_quest_atomic = _offer_quest_atomic
    return repo


# ---------------------------------------------------------------------------
# F3.4: memory engine injection
# ---------------------------------------------------------------------------


def test_memory_engine_is_injected_when_provided() -> None:
    """F3.4: the injected MemoryEngine is stored and used (DIP composition root)."""
    from npc_engine.engines.memory.memory_engine import MemoryEngine

    sentinel = MemoryEngine(memory_repo=object())  # type: ignore[arg-type]
    repo = _make_lifecycle_repo({})
    engine = QuestLifecycleEngine(
        settings=_settings(), registry=_fake_registry(), memory_engine=sentinel, quest_repo=repo,
        clock=GameClock(mode="game_driven"),
    )
    assert engine._memory_engine is sentinel


def test_memory_engine_is_none_when_omitted() -> None:
    """Omitting memory_engine leaves it None — commitment-memory formation is skipped."""
    repo = _make_lifecycle_repo({})
    engine = QuestLifecycleEngine(
        settings=_settings(), registry=_fake_registry(), quest_repo=repo,
        clock=GameClock(mode="game_driven"),
    )
    assert engine._memory_engine is None


# ---------------------------------------------------------------------------
# accept_quest requires offered state
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_accept_requires_offered_state() -> None:
    repo = _make_lifecycle_repo({})
    repo.get_quest = AsyncMock(return_value=None)
    engine = QuestLifecycleEngine(
        settings=_settings(), registry=_fake_registry(), quest_repo=repo,
        clock=GameClock(mode="game_driven"),
    )
    with pytest.raises(QuestTransitionError) as exc:
        await engine.accept_quest(
            quest_id="quest-404", player_id="player-1", meta=_meta(),
        )
    assert exc.value.code == "QUEST_NOT_FOUND"


# ---------------------------------------------------------------------------
# offer_quest carries choices and deliver_to_id (T45.5)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_offer_quest_stores_choices_and_deliver_to_id() -> None:
    from npc_engine.engines.quest.models import QuestChoice

    state_store: dict = {}
    offer_service = QuestOfferService(
        settings=_settings(), registry=_fake_registry(),
        quest_offer_repo=_make_offer_repo(state_store),
        clock=GameClock(mode="game_driven"),
    )
    offered = await offer_service.offer_quest(
        quest_id="quest-c",
        player_id="player-1",
        title="Choose",
        objectives=[QuestObjectiveInput(objective_id="obj-1", target_count=1)],
        item_rewards=[],
        currency_reward=None,
        meta=_meta(),
        choices=[QuestChoice(choice_id="a"), QuestChoice(choice_id="b")],
        deliver_to_id="npc-mayor",
    )
    assert [c["choice_id"] for c in offered["choices"]] == ["a", "b"]
    assert offered["deliver_to_id"] == "npc-mayor"
    assert state_store[("quest-c", "player-1")]["deliver_to_id"] == "npc-mayor"


# ---------------------------------------------------------------------------
# offer_quest rejects empty reward_source_id
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_offer_rejects_existing_offered_state_with_empty_reward_source() -> None:
    """offer_quest rejects a stored state whose reward_source_id is empty."""
    state_store: dict = {}

    offer_repo = _make_offer_repo(state_store)

    async def _offer_quest_atomic_with_empty_source(
        *, quest_id: str, player_id: str, state_payload: dict, event_node: Any
    ) -> dict:
        return {
            **state_payload,
            "reward_source_id": "",
        }

    offer_repo.offer_quest_atomic = _offer_quest_atomic_with_empty_source

    offer_service = QuestOfferService(
        settings=_settings(), registry=_fake_registry(), quest_offer_repo=offer_repo,
        clock=GameClock(mode="game_driven"),
    )
    with pytest.raises(QuestTransitionError) as error:
        await offer_service.offer_quest(
            quest_id="quest-1",
            player_id="player-1",
            title="Collect herbs",
            objectives=[QuestObjectiveInput(objective_id="obj-1", target_count=1)],
            item_rewards=[],
            currency_reward=None,
            meta=_meta(),
        )

    assert error.value.code == "QUEST_REWARD_SOURCE_INVALID"


# ---------------------------------------------------------------------------
# offer_quest_atomic raises → exception propagates
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_offer_rolls_back_state_when_event_write_fails() -> None:
    """When offer_quest_atomic raises, the exception propagates out of offer_quest."""
    state_store: dict = {}
    offer_repo = _make_offer_repo(state_store)

    async def _failing_atomic(
        *, quest_id: str, player_id: str, state_payload: dict, event_node: Any
    ) -> dict:
        raise RuntimeError("event write failure")

    offer_repo.offer_quest_atomic = _failing_atomic

    offer_service = QuestOfferService(
        settings=_settings(), registry=_fake_registry(), quest_offer_repo=offer_repo,
        clock=GameClock(mode="game_driven"),
    )
    with pytest.raises(RuntimeError, match="event write failure"):
        await offer_service.offer_quest(
            quest_id="quest-rollback-1",
            player_id="player-1",
            title="Deliver package",
            objectives=[QuestObjectiveInput(objective_id="obj-1", target_count=1)],
            item_rewards=[],
            currency_reward=None,
            meta=_meta(),
        )

    assert ("quest-rollback-1", "player-1") not in state_store
