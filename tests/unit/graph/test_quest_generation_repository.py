"""
Module: test_quest_generation_repository
Layer: tests/unit
Purpose: Unit tests for graph/repositories/quest_generation_repository.py — verifies
         Neo4jQuestGenerationRepository, Neo4jEventTriggerRepository, and
         Neo4jNeedTriggerRepository delegate correctly to their underlying graph
         functions. Uses a fake GraphDB with mock session.
Dependencies: pytest, unittest.mock
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from npc_engine.graph.repositories.quest_generation_repository import (
    Neo4jEventTriggerRepository,
    Neo4jNeedTriggerRepository,
    Neo4jQuestGenerationRepository,
)

_MOD = "npc_engine.graph.repositories.quest_generation_repository"


class _FakeGraphDB:
    def __init__(self) -> None:
        self.session = AsyncMock()

    async def connect(self) -> None:
        return None

    @asynccontextmanager
    async def get_session(self):
        yield self.session


def _ws(day: int = 1, rate: float = 0.5, epoch: str = "age1", conditions: list | None = None) -> MagicMock:
    ws = MagicMock()
    ws.day = day
    ws.quest_generation_rate = rate
    ws.epoch = epoch
    ws.active_conditions = conditions or []
    return ws


# ===========================================================================
# Neo4jQuestGenerationRepository
# ===========================================================================

@pytest.mark.asyncio
async def test_get_world_state_day_and_rate_returns_tuple() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestGenerationRepository(graph_db=db)  # type: ignore[arg-type]
    ws = _ws(day=5, rate=0.75)

    with patch(f"{_MOD}.get_world_state", new=AsyncMock(return_value=ws)):
        result = await repo.get_world_state_day_and_rate()

    assert result == (5, 0.75)


@pytest.mark.asyncio
async def test_get_world_state_day_and_rate_propagates_error() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestGenerationRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.get_world_state", new=AsyncMock(side_effect=RuntimeError("missing"))):
        with pytest.raises(RuntimeError, match="missing"):
            await repo.get_world_state_day_and_rate()


@pytest.mark.asyncio
async def test_get_world_state_context_returns_epoch_and_conditions() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestGenerationRepository(graph_db=db)  # type: ignore[arg-type]
    ws = _ws(epoch="iron_age", conditions=["war", "drought"])

    with patch(f"{_MOD}.get_world_state", new=AsyncMock(return_value=ws)):
        result = await repo.get_world_state_context()

    assert result == {"epoch": "iron_age", "active_conditions": ["war", "drought"]}


@pytest.mark.asyncio
async def test_get_world_state_context_propagates_error() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestGenerationRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.get_world_state", new=AsyncMock(side_effect=RuntimeError("fail"))):
        with pytest.raises(RuntimeError, match="fail"):
            await repo.get_world_state_context()


@pytest.mark.asyncio
async def test_get_character_info_delegates() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestGenerationRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.get_character_info", new=AsyncMock(return_value=("merchant", "Aldric"))) as mock_fn:
        result = await repo.get_character_info(character_id="aldric")

    assert result == ("merchant", "Aldric")
    mock_fn.assert_awaited_once_with(db.session, character_id="aldric")


@pytest.mark.asyncio
async def test_get_character_info_propagates_error() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestGenerationRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.get_character_info", new=AsyncMock(side_effect=RuntimeError("not found"))):
        with pytest.raises(RuntimeError, match="not found"):
            await repo.get_character_info(character_id="ghost")


@pytest.mark.asyncio
async def test_get_giver_context_returns_assembled_dict() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestGenerationRepository(graph_db=db)  # type: ignore[arg-type]

    with (
        patch(f"{_MOD}.get_goals_for_character", new=AsyncMock(return_value=[{"objective": "trade"}])),
        patch(f"{_MOD}.get_beliefs_for_character", new=AsyncMock(return_value=[{"content": "world is fair"}])),
        patch(f"{_MOD}.get_character_mood", new=AsyncMock(return_value=["happy"])),
        patch(f"{_MOD}.get_needs_for_character", new=AsyncMock(return_value=[{"kind": "food", "level": 20}])),
        patch(f"{_MOD}.get_items_for_character", new=AsyncMock(return_value=[{"id": "sword"}])),
        patch(f"{_MOD}.get_npc_location_id", new=AsyncMock(return_value="market")),
        patch(f"{_MOD}.get_groups_for_character", new=AsyncMock(return_value=[{"name": "guild"}])),
    ):
        result = await repo.get_giver_context(character_id="aldric")

    assert result["goals"] == ["trade"]
    assert result["beliefs"] == ["world is fair"]
    assert result["mood"] == "happy"
    assert result["location"] == "market"
    assert result["faction"] == ["guild"]


@pytest.mark.asyncio
async def test_get_giver_context_handles_empty_returns() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestGenerationRepository(graph_db=db)  # type: ignore[arg-type]

    with (
        patch(f"{_MOD}.get_goals_for_character", new=AsyncMock(return_value=None)),
        patch(f"{_MOD}.get_beliefs_for_character", new=AsyncMock(return_value=None)),
        patch(f"{_MOD}.get_character_mood", new=AsyncMock(return_value=[])),
        patch(f"{_MOD}.get_needs_for_character", new=AsyncMock(return_value=None)),
        patch(f"{_MOD}.get_items_for_character", new=AsyncMock(return_value=None)),
        patch(f"{_MOD}.get_npc_location_id", new=AsyncMock(return_value=None)),
        patch(f"{_MOD}.get_groups_for_character", new=AsyncMock(return_value=None)),
    ):
        result = await repo.get_giver_context(character_id="ghost_npc")

    assert result["goals"] == []
    assert result["mood"] == "neutral"
    assert result["location"] == "unknown"
    assert result["faction"] == []


@pytest.mark.asyncio
async def test_get_candidate_ids_by_label_delegates() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestGenerationRepository(graph_db=db)  # type: ignore[arg-type]
    ids = ["item1", "item2"]

    with patch(f"{_MOD}.get_candidate_ids_by_label", new=AsyncMock(return_value=ids)) as mock_fn:
        result = await repo.get_candidate_ids_by_label(label="Item")

    assert result == ids
    mock_fn.assert_awaited_once_with(db.session, label="Item")


@pytest.mark.asyncio
async def test_get_candidate_ids_by_label_propagates_error() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestGenerationRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.get_candidate_ids_by_label", new=AsyncMock(side_effect=RuntimeError("fail"))):
        with pytest.raises(RuntimeError, match="fail"):
            await repo.get_candidate_ids_by_label(label="Unknown")


@pytest.mark.asyncio
async def test_create_quest_delegates() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestGenerationRepository(graph_db=db)  # type: ignore[arg-type]
    payload: dict[str, Any] = {"quest_id": "q1", "title": "Test"}

    with patch(f"{_MOD}.create_quest", new=AsyncMock()) as mock_fn:
        await repo.create_quest(payload=payload)

    mock_fn.assert_awaited_once_with(db.session, payload)


@pytest.mark.asyncio
async def test_create_quest_propagates_error() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestGenerationRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.create_quest", new=AsyncMock(side_effect=RuntimeError("write_failed"))):
        with pytest.raises(RuntimeError, match="write_failed"):
            await repo.create_quest(payload={})


@pytest.mark.asyncio
async def test_record_causation_delegates() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestGenerationRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.record_causation", new=AsyncMock()) as mock_fn:
        await repo.record_causation(
            effect_node_id="q1",
            effect_node_type="Quest",
            cause_event_id="evt1",
            causation_strength=5,
            cause_type="military_conflict",
            tick_lag=2,
        )

    mock_fn.assert_awaited_once_with(
        db.session,
        effect_node_id="q1",
        effect_node_type="Quest",
        cause_event_id="evt1",
        causation_strength=5,
        cause_type="military_conflict",
        tick_lag=2,
    )


@pytest.mark.asyncio
async def test_record_causation_propagates_error() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestGenerationRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.record_causation", new=AsyncMock(side_effect=RuntimeError("fail"))):
        with pytest.raises(RuntimeError, match="fail"):
            await repo.record_causation(
                effect_node_id="q1",
                effect_node_type="Quest",
                cause_event_id="e1",
                causation_strength=1,
                cause_type="t",
                tick_lag=0,
            )


@pytest.mark.asyncio
async def test_check_node_labels_returns_labels() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestGenerationRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.check_node_labels", new=AsyncMock(return_value=["Item", "Resource"])) as mock_fn:
        result = await repo.check_node_labels(node_id="item1")

    assert result == ["Item", "Resource"]
    mock_fn.assert_awaited_once_with(db.session, node_id="item1")


@pytest.mark.asyncio
async def test_check_node_labels_returns_none_when_absent() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestGenerationRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.check_node_labels", new=AsyncMock(return_value=None)):
        result = await repo.check_node_labels(node_id="ghost_node")

    assert result is None


@pytest.mark.asyncio
async def test_get_template_skill_requirements_delegates() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestGenerationRepository(graph_db=db)  # type: ignore[arg-type]
    reqs = [{"skill_id": "combat", "min_level": 3}]

    with patch(f"{_MOD}.get_template_skill_requirements", new=AsyncMock(return_value=reqs)) as mock_fn:
        result = await repo.get_template_skill_requirements(template_id="tmpl1")

    assert result == reqs
    mock_fn.assert_awaited_once_with(db.session, template_id="tmpl1")


@pytest.mark.asyncio
async def test_get_template_skill_requirements_propagates_error() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestGenerationRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.get_template_skill_requirements", new=AsyncMock(side_effect=RuntimeError("fail"))):
        with pytest.raises(RuntimeError, match="fail"):
            await repo.get_template_skill_requirements(template_id="missing")


@pytest.mark.asyncio
async def test_check_skill_threshold_returns_true() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestGenerationRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.check_skill_threshold", new=AsyncMock(return_value=True)) as mock_fn:
        result = await repo.check_skill_threshold(character_id="char1", skill_id="combat", min_level=2)

    assert result is True
    mock_fn.assert_awaited_once_with(db.session, character_id="char1", skill_id="combat", min_level=2)


@pytest.mark.asyncio
async def test_check_skill_threshold_returns_false() -> None:
    db = _FakeGraphDB()
    repo = Neo4jQuestGenerationRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.check_skill_threshold", new=AsyncMock(return_value=False)):
        result = await repo.check_skill_threshold(character_id="char1", skill_id="magic", min_level=10)

    assert result is False


# ===========================================================================
# Neo4jEventTriggerRepository
# ===========================================================================

@pytest.mark.asyncio
async def test_event_trigger_get_unprocessed_events_delegates() -> None:
    db = _FakeGraphDB()
    repo = Neo4jEventTriggerRepository(graph_db=db)  # type: ignore[arg-type]
    events = [{"id": "evt1", "type": "military_conflict"}]
    trigger_types = frozenset(["military_conflict"])

    with patch(f"{_MOD}.get_unprocessed_trigger_events", new=AsyncMock(return_value=events)) as mock_fn:
        result = await repo.get_unprocessed_trigger_events(trigger_types, max_count=5)

    assert result == events
    mock_fn.assert_awaited_once_with(db.session, trigger_types, 5)


@pytest.mark.asyncio
async def test_event_trigger_get_unprocessed_events_propagates_error() -> None:
    db = _FakeGraphDB()
    repo = Neo4jEventTriggerRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.get_unprocessed_trigger_events", new=AsyncMock(side_effect=RuntimeError("fail"))):
        with pytest.raises(RuntimeError, match="fail"):
            await repo.get_unprocessed_trigger_events(frozenset(), max_count=1)


@pytest.mark.asyncio
async def test_event_trigger_get_military_npc_at_location_returns_id() -> None:
    db = _FakeGraphDB()
    repo = Neo4jEventTriggerRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.get_military_npc_at_location", new=AsyncMock(return_value="captain1")) as mock_fn:
        result = await repo.get_military_npc_at_location(
            location_id="barracks", archetypes=frozenset(["soldier"])
        )

    assert result == "captain1"
    mock_fn.assert_awaited_once_with(db.session, "barracks", frozenset(["soldier"]))


@pytest.mark.asyncio
async def test_event_trigger_get_military_npc_at_location_returns_none() -> None:
    db = _FakeGraphDB()
    repo = Neo4jEventTriggerRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.get_military_npc_at_location", new=AsyncMock(return_value=None)):
        result = await repo.get_military_npc_at_location(
            location_id="market", archetypes=frozenset(["soldier"])
        )

    assert result is None


@pytest.mark.asyncio
async def test_event_trigger_get_any_military_npc_returns_id() -> None:
    db = _FakeGraphDB()
    repo = Neo4jEventTriggerRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.get_any_military_npc", new=AsyncMock(return_value="general1")) as mock_fn:
        result = await repo.get_any_military_npc(archetypes=frozenset(["general"]))

    assert result == "general1"
    mock_fn.assert_awaited_once_with(db.session, frozenset(["general"]))


@pytest.mark.asyncio
async def test_event_trigger_get_any_military_npc_returns_none() -> None:
    db = _FakeGraphDB()
    repo = Neo4jEventTriggerRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.get_any_military_npc", new=AsyncMock(return_value=None)):
        result = await repo.get_any_military_npc(archetypes=frozenset(["king"]))

    assert result is None


@pytest.mark.asyncio
async def test_event_trigger_has_draft_quest_returns_true() -> None:
    db = _FakeGraphDB()
    repo = Neo4jEventTriggerRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.has_draft_quest", new=AsyncMock(return_value=True)) as mock_fn:
        result = await repo.has_draft_quest(character_id="char1")

    assert result is True
    mock_fn.assert_awaited_once_with(db.session, "char1")


@pytest.mark.asyncio
async def test_event_trigger_has_draft_quest_returns_false() -> None:
    db = _FakeGraphDB()
    repo = Neo4jEventTriggerRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.has_draft_quest", new=AsyncMock(return_value=False)):
        result = await repo.has_draft_quest(character_id="char2")

    assert result is False


# ===========================================================================
# Neo4jNeedTriggerRepository
# ===========================================================================

@pytest.mark.asyncio
async def test_need_trigger_get_all_needs_below_threshold_delegates() -> None:
    db = _FakeGraphDB()
    repo = Neo4jNeedTriggerRepository(graph_db=db)  # type: ignore[arg-type]
    needs = [{"character_id": "char1", "kind": "food", "level": 10}]

    with patch(f"{_MOD}.get_all_needs_below_threshold", new=AsyncMock(return_value=needs)) as mock_fn:
        result = await repo.get_all_needs_below_threshold(threshold=20)

    assert result == needs
    mock_fn.assert_awaited_once_with(db.session, threshold=20)


@pytest.mark.asyncio
async def test_need_trigger_get_all_needs_propagates_error() -> None:
    db = _FakeGraphDB()
    repo = Neo4jNeedTriggerRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.get_all_needs_below_threshold", new=AsyncMock(side_effect=RuntimeError("fail"))):
        with pytest.raises(RuntimeError, match="fail"):
            await repo.get_all_needs_below_threshold(threshold=10)


@pytest.mark.asyncio
async def test_need_trigger_has_draft_quest_returns_true() -> None:
    db = _FakeGraphDB()
    repo = Neo4jNeedTriggerRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.has_draft_quest", new=AsyncMock(return_value=True)) as mock_fn:
        result = await repo.has_draft_quest(character_id="char1")

    assert result is True
    mock_fn.assert_awaited_once_with(db.session, "char1")


@pytest.mark.asyncio
async def test_need_trigger_has_draft_quest_returns_false() -> None:
    db = _FakeGraphDB()
    repo = Neo4jNeedTriggerRepository(graph_db=db)  # type: ignore[arg-type]

    with patch(f"{_MOD}.has_draft_quest", new=AsyncMock(return_value=False)):
        result = await repo.has_draft_quest(character_id="char_no_quest")

    assert result is False
