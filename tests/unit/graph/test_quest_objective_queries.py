"""
test_quest_objective_queries.py — Unit tests for find_unmet_objectives (DEC-384).

Does NOT: touch Neo4j; the Cypher itself is covered by the integration test.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import ValidationError

from npc_engine.graph.quest.quest_objective_queries import ObjectiveCheck, find_unmet_objectives


def _tx(rows: list[dict[str, Any] | None]) -> MagicMock:
    """Build a tx whose successive run() calls yield the given single() rows."""
    results = []
    for row in rows:
        result = MagicMock()
        result.single = AsyncMock(return_value=row)
        results.append(result)
    tx = MagicMock()
    tx.run = AsyncMock(side_effect=results)
    return tx


def _obj(oid: str, otype: str = "deliver", target: str = "t") -> ObjectiveCheck:
    return ObjectiveCheck(objective_id=oid, objective_type=otype, target_id=target)  # type: ignore[arg-type]


async def test_returns_unmet_ids_in_order() -> None:
    tx = _tx([{"met": False}, {"met": True}, {"met": False}])
    objectives = [_obj("o1"), _obj("o2"), _obj("o3")]
    unmet = await find_unmet_objectives(tx, quest_id="q", player_id="p", objectives=objectives)
    assert unmet == ["o1", "o3"]


async def test_all_met_returns_empty_list() -> None:
    tx = _tx([{"met": True}, {"met": True}])
    unmet = await find_unmet_objectives(
        tx, quest_id="q", player_id="p", objectives=[_obj("o1"), _obj("o2")]
    )
    assert unmet == []


async def test_missing_state_row_is_unmet() -> None:
    tx = _tx([None])
    unmet = await find_unmet_objectives(tx, quest_id="q", player_id="p", objectives=[_obj("o1")])
    assert unmet == ["o1"]


async def test_runs_one_query_per_objective_with_state_id() -> None:
    tx = _tx([{"met": True}, {"met": True}])
    objectives = [_obj("o1", "visit", "loc-1"), _obj("o2", "kill", "npc-9")]
    await find_unmet_objectives(tx, quest_id="q1", player_id="p1", objectives=objectives)
    assert tx.run.await_count == 2
    first, second = tx.run.await_args_list
    assert first.kwargs["state_id"] == "q1:p1"
    assert first.kwargs["player_id"] == "p1"
    assert first.kwargs["objective_type"] == "visit"
    assert first.kwargs["target_id"] == "loc-1"
    assert second.kwargs["objective_type"] == "kill"
    assert second.kwargs["target_id"] == "npc-9"


async def test_no_objectives_runs_no_query() -> None:
    tx = _tx([])
    assert await find_unmet_objectives(tx, quest_id="q", player_id="p", objectives=[]) == []
    tx.run.assert_not_called()


def test_objective_check_is_frozen() -> None:
    obj = _obj("o1")
    with pytest.raises(ValidationError):
        obj.target_id = "other"


def test_objective_check_rejects_unknown_type() -> None:
    with pytest.raises(ValidationError):
        ObjectiveCheck(objective_id="o", objective_type="escort", target_id="t")  # type: ignore[arg-type]
