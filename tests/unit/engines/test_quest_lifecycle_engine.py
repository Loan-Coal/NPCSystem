"""
test_quest_lifecycle_engine.py - Unit tests for EXP-214 commitment memory formation on quest accept.

Covers:
- accept_quest triggers create_from_commitment when quest transitions offered → accepted.

Does NOT: connect to Neo4j. All graph calls go through a mock QuestLifecycleGraphPort.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import BaseModel, ConfigDict

from npc_engine.config import Settings
from npc_engine.engines.quest.models import QuestTransitionMeta
from npc_engine.engines.quest.quest_lifecycle_engine import QuestLifecycleEngine
from npc_engine.type_registry.contracts import TypeRegistry
from npc_engine.scheduler.game_clock import GameClock


class _FakeEventModel(BaseModel):
    """Minimal fake event model to satisfy TypeRegistry construction."""

    model_config = ConfigDict(extra="allow")
    id: str = ""
    summary: str = ""
    provenance: dict = {}


def _fake_registry() -> TypeRegistry:
    """Return a minimal TypeRegistry usable in tests."""
    return TypeRegistry(schema_version="1.0", node_models={"event": _FakeEventModel})


def _settings() -> Settings:
    """Return a Settings instance with a dummy API key."""
    return Settings(API_KEY_SECRET="local_dev_secret_change_this_2026")


def _meta() -> QuestTransitionMeta:
    """Return a standard transition meta for tests."""
    return QuestTransitionMeta(
        request_id="req-214-1",
        actor_id="player_hero",
        reason="story_progression",
        idempotency_key="idem-214-1",
        idempotency_request_hash="hash-214-1",
    )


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


@pytest.mark.asyncio
async def test_quest_accept_forms_commitment_memory() -> None:
    """Accepting an offered quest must call MemoryEngine.create_from_commitment.

    The memory engine is injected — no DB writes occur. The test verifies
    create_from_commitment is invoked once with kind='commitment' semantics.
    """
    state_store: dict = {
        ("quest-214", "player_hero"): {
            "quest_id": "quest-214",
            "player_id": "player_hero",
            "status": "offered",
            "reward_source_id": "system",
            "title": "Retrieve the lost seal",
            "objectives": [],
            "objective_progress": {},
            "item_rewards": [],
            "currency_reward": None,
            "rewards_applied": False,
        }
    }

    commitment_calls: list[dict] = []

    class _FakeMemoryEngine:
        async def create_from_commitment(
            self,
            *,
            character_id: str,
            content: str,
            game_time: Any,
            player_id: str | None = None,
        ) -> str:
            commitment_calls.append(
                {"character_id": character_id, "content": content, "player_id": player_id}
            )
            return "mem-commitment-001"

    # The stored state has no objectives (old chain offer), so accept rebuilds it from the definition (T45.5).
    repo = _make_lifecycle_repo(state_store)
    repo.get_quest = AsyncMock(return_value={"id": "quest-214", "definition": _DEFINITION_JSON})
    engine = QuestLifecycleEngine(
        settings=_settings(),
        registry=_fake_registry(),
        memory_engine=_FakeMemoryEngine(),  # type: ignore[arg-type]
        quest_repo=repo,
        clock=GameClock(mode="game_driven"),
    )
    stored = await engine.accept_quest(
        quest_id="quest-214",
        player_id="player_hero",
        meta=_meta(),
    )

    assert stored["status"] == "accepted"
    assert len(commitment_calls) == 1, (
        "accept_quest must call create_from_commitment exactly once on offered→accepted transition"
    )
    assert commitment_calls[0]["player_id"] == "player_hero"
    assert stored["accepted_at_tick"] == 0


# ---------------------------------------------------------------------------
# T45.5 - accept a quest from its definition
# ---------------------------------------------------------------------------

_DEFINITION_JSON = (
    '{"title": "Deliver the seal", '
    '"objectives": [{"objective_id": "o1", "target_count": 1, '
    '"objective_type": "visit", "target_id": "loc-keep"}, '
    '{"objective_id": "o2", "target_count": 2, '
    '"objective_type": "talk", "target_id": "npc-smith"}], '
    '"currency_reward": 25}'
)


class _TickClock:
    """Fixed-tick ClockPort stand-in."""

    current_tick = 7


def _defined_repo(state_store: dict, *, quest_node: dict | None, locked: bool = False) -> Any:
    """Lifecycle repo mock whose get_quest returns quest_node and is_quest_locked returns locked."""
    repo = _make_lifecycle_repo(state_store)
    repo.get_quest = AsyncMock(return_value=quest_node)
    repo.is_quest_locked = AsyncMock(return_value=locked)
    return repo


def _engine(repo: Any, memory_engine: Any = None) -> QuestLifecycleEngine:
    return QuestLifecycleEngine(
        settings=_settings(),
        registry=_fake_registry(),
        memory_engine=memory_engine,
        quest_repo=repo,
        clock=_TickClock(),  # type: ignore[arg-type]
    )


def _node(definition: str | None = _DEFINITION_JSON) -> dict:
    return {"id": "q-def", "description": "node description", "status": "draft", "definition": definition}


@pytest.mark.asyncio
async def test_accept_defined_unlocked_quest_without_state_is_accepted() -> None:
    """RED anchor: no stored state + defined + unlocked quest is accepted from its definition."""
    store: dict = {}
    repo = _defined_repo(store, quest_node=_node())
    stored = await _engine(repo).accept_quest(quest_id="q-def", player_id="p1", meta=_meta())

    assert stored["status"] == "accepted"
    assert stored["title"] == "Deliver the seal"
    assert stored["objective_progress"] == {"o1": 0, "o2": 0}
    assert stored["accepted_at_tick"] == 7
    assert store[("q-def", "p1")]["status"] == "accepted"
    repo.is_quest_locked.assert_awaited_once_with(quest_id="q-def", player_id="p1")


@pytest.mark.asyncio
async def test_accept_from_definition_updates_node_status_and_forms_memory() -> None:
    """Accepting from a definition runs the same post-persist steps as accepting a stored state."""
    calls: list[dict] = []

    class _Memory:
        async def create_from_commitment(self, **kwargs: Any) -> str:
            calls.append(kwargs)
            return "mem-1"

    repo = _defined_repo({}, quest_node=_node())
    await _engine(repo, _Memory()).accept_quest(quest_id="q-def", player_id="p1", meta=_meta())

    repo.update_quest_node_status.assert_awaited_once_with(quest_id="q-def", status="accepted")
    assert len(calls) == 1
    assert "Deliver the seal" in calls[0]["content"]


@pytest.mark.asyncio
async def test_accept_without_state_raises_not_found_when_quest_missing() -> None:
    """A missing Quest node raises QUEST_NOT_FOUND, even if is_quest_locked would say locked."""
    from npc_engine.utils.errors import QuestTransitionError

    repo = _defined_repo({}, quest_node=None, locked=True)
    with pytest.raises(QuestTransitionError) as exc:
        await _engine(repo).accept_quest(quest_id="ghost", player_id="p1", meta=_meta())
    assert exc.value.code == "QUEST_NOT_FOUND"


@pytest.mark.asyncio
@pytest.mark.parametrize("definition", [None, "", "   "])
async def test_accept_without_state_raises_no_definition_before_locked(definition: str | None) -> None:
    """A Quest without a definition raises QUEST_HAS_NO_DEFINITION, checked before the lock."""
    from npc_engine.utils.errors import QuestTransitionError

    store: dict = {}
    repo = _defined_repo(store, quest_node=_node(definition), locked=True)
    with pytest.raises(QuestTransitionError) as exc:
        await _engine(repo).accept_quest(quest_id="q-def", player_id="p1", meta=_meta())
    assert exc.value.code == "QUEST_HAS_NO_DEFINITION"
    assert store == {}


@pytest.mark.asyncio
async def test_accept_without_state_raises_locked_and_persists_nothing() -> None:
    """A locked quest raises QUEST_LOCKED and writes no state or node status."""
    from npc_engine.utils.errors import QuestTransitionError

    store: dict = {}
    repo = _defined_repo(store, quest_node=_node(), locked=True)
    with pytest.raises(QuestTransitionError) as exc:
        await _engine(repo).accept_quest(quest_id="q-def", player_id="p1", meta=_meta())
    assert exc.value.code == "QUEST_LOCKED"
    assert store == {}
    repo.update_quest_node_status.assert_not_awaited()


@pytest.mark.asyncio
async def test_accept_stored_offered_state_stamps_accepted_at_tick_and_skips_lookup() -> None:
    """The stored-state path persists accepted_at_tick = clock tick and never reads the Quest node."""
    store: dict = {
        ("q-def", "p1"): {
            "quest_id": "q-def",
            "player_id": "p1",
            "status": "offered",
            "title": "Stored",
            "objectives": [
                {"objective_id": "o9", "target_count": 1, "objective_type": "visit", "target_id": "x"}
            ],
            "objective_progress": {"o9": 0},
            "item_rewards": [],
        }
    }
    repo = _defined_repo(store, quest_node=_node())
    stored = await _engine(repo).accept_quest(quest_id="q-def", player_id="p1", meta=_meta())

    assert stored["status"] == "accepted"
    assert stored["title"] == "Stored"
    assert stored["accepted_at_tick"] == 7
    repo.get_quest.assert_not_awaited()
    repo.is_quest_locked.assert_not_awaited()


def _offered_without_objectives() -> dict:
    return {
        ("q-def", "p1"): {
            "quest_id": "q-def",
            "player_id": "p1",
            "status": "offered",
            "title": "node description",
            "objectives": [],
            "objective_progress": {},
            "item_rewards": [],
        }
    }


@pytest.mark.asyncio
async def test_accept_stored_state_without_objectives_uses_definition() -> None:
    """An objective-less stored state (old chain offer) is replaced by one built from the definition."""
    store = _offered_without_objectives()
    repo = _defined_repo(store, quest_node=_node())
    stored = await _engine(repo).accept_quest(quest_id="q-def", player_id="p1", meta=_meta())

    assert stored["status"] == "accepted"
    assert stored["title"] == "Deliver the seal"
    assert stored["objective_progress"] == {"o1": 0, "o2": 0}
    assert stored["accepted_at_tick"] == 7


@pytest.mark.asyncio
async def test_accept_stored_state_without_objectives_and_no_definition_raises() -> None:
    """An objective-less stored state with no definition on the Quest raises QUEST_HAS_NO_DEFINITION."""
    from npc_engine.utils.errors import QuestTransitionError

    store = _offered_without_objectives()
    repo = _defined_repo(store, quest_node=_node(None))
    with pytest.raises(QuestTransitionError) as exc:
        await _engine(repo).accept_quest(quest_id="q-def", player_id="p1", meta=_meta())
    assert exc.value.code == "QUEST_HAS_NO_DEFINITION"
    assert store[("q-def", "p1")]["status"] == "offered"
