"""
test_quest_completion_writer.py - Unit tests for complete_quest_in_tx (DEC-384).

Pins the order of the six steps, the transfer arguments and keys, and that each failure
stops before any later write. The transaction is a recording fake; collaborators are
replaced in the writer module's namespace and log into one shared call list.

Does NOT: touch Neo4j; the live behaviour is in the integration test.
"""

from __future__ import annotations

import dataclasses
from typing import Any

import pytest
from pydantic import ValidationError

from npc_engine.config import Settings
from npc_engine.graph.quest import quest_completion_writer as writer
from npc_engine.graph.quest.quest_completion_writer import (
    QuestCompletionOutcome,
    QuestCompletionWrite,
    QuestItemGrant,
    complete_quest_in_tx,
)
from npc_engine.graph.quest.quest_objective_queries import ObjectiveCheck
from npc_engine.utils.errors import CurrencyInsufficientFundsError, QuestTransitionError

_SETTINGS = Settings(API_KEY_SECRET="local_dev_secret_change_this_2026")
_KEY = "quest:q1:p1"


class _Result:
    def __init__(self, row: dict[str, Any] | None) -> None:
        self._row = row

    async def single(self) -> dict[str, Any] | None:
        return self._row

    async def consume(self) -> None:
        return None


class _Tx:
    """Records every tx.run; the first call is the lock/read and answers ``row``."""

    def __init__(self, calls: list[tuple[Any, ...]], row: dict[str, Any] | None) -> None:
        self._calls = calls
        self._row = row
        self._n = 0

    async def run(self, query: str, **params: Any) -> _Result:
        self._calls.append(("run", query, params))
        self._n += 1
        return _Result(self._row if self._n == 1 else None)


class _Harness:
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.calls: list[tuple[Any, ...]] = []
        self.unmet: list[str] = []
        self.fail_item = False
        self.fail_currency = False
        monkeypatch.setattr(writer, "find_unmet_objectives", self._find_unmet)
        monkeypatch.setattr(writer, "execute_item_transfer_in_tx", self._item)
        monkeypatch.setattr(writer, "execute_currency_transfer_in_tx", self._currency)
        monkeypatch.setattr(writer, "adjust_reputation", self._reputation)
        monkeypatch.setattr(writer, "update_quest_node_status", self._node_status)
        monkeypatch.setattr(writer, "upsert_quest_lifecycle_event", self._event)

    async def _find_unmet(self, tx: Any, **kw: Any) -> list[str]:
        self.calls.append(("unmet", kw))
        return self.unmet

    async def _item(self, tx: Any, **kw: Any) -> None:
        self.calls.append(("item", kw))
        if self.fail_item:
            raise QuestTransitionError(code="BOOM", detail="item")

    async def _currency(self, tx: Any, **kw: Any) -> None:
        self.calls.append(("currency", kw))
        if self.fail_currency:
            raise CurrencyInsufficientFundsError(source_id="npc", amount=5, available_balance=0)

    async def _reputation(self, tx: Any, **kw: Any) -> int:
        self.calls.append(("reputation", kw))
        return 0

    async def _node_status(self, *, session: Any, quest_id: str, status: str) -> None:
        self.calls.append(("node_status", quest_id, status))

    async def _event(self, *, tx: Any, event: Any) -> None:
        self.calls.append(("event", event))

    def kinds(self) -> list[str]:
        return [c[0] for c in self.calls]

    def of(self, kind: str) -> list[tuple[Any, ...]]:
        return [c for c in self.calls if c[0] == kind]

    async def run(
        self, write: QuestCompletionWrite, row: dict[str, Any] | None, event: Any = "EVENT"
    ) -> QuestCompletionOutcome:
        return await complete_quest_in_tx(
            _Tx(self.calls, row), settings=_SETTINGS, write=write, event_node=event
        )


def _write(**over: Any) -> QuestCompletionWrite:
    base: dict[str, Any] = {
        "quest_id": "q1",
        "player_id": "p1",
        "objectives": (
            ObjectiveCheck(objective_id="o-del", objective_type="deliver", target_id="ledger"),
            ObjectiveCheck(objective_id="o-visit", objective_type="visit", target_id="loc1"),
        ),
        "deliver_to_id": "npc-giver",
        "item_rewards": (QuestItemGrant(item_id="sword", quantity=2),),
        "currency_amount": 25,
        "reward_source_id": "system",
        "faction_id": "guild",
        "reputation_delta": 5,
        "chosen_choice_id": "choice-a",
    }
    return QuestCompletionWrite(**{**base, **over})


def _row(status: str = "accepted", choice: str | None = None) -> dict[str, Any]:
    return {"status": status, "chosen_choice_id": choice}


def test_error_gains_last_field_unmet_objective_ids() -> None:
    assert dataclasses.fields(QuestTransitionError)[-1].name == "unmet_objective_ids"
    assert QuestTransitionError(code="C", detail="d").unmet_objective_ids == ()
    err = QuestTransitionError(code="C", detail="d", unmet_objective_ids=("a", "b"))
    assert err.unmet_objective_ids == ("a", "b")


def test_models_are_frozen() -> None:
    with pytest.raises(ValidationError):
        _write().quest_id = "other"  # type: ignore[misc]
    outcome = QuestCompletionOutcome(already_completed=False, chosen_choice_id=None)
    with pytest.raises(ValidationError):
        outcome.already_completed = True  # type: ignore[misc]


async def test_lock_read_is_first_statement(monkeypatch: pytest.MonkeyPatch) -> None:
    h = _Harness(monkeypatch)
    await h.run(_write(), _row())
    first = h.calls[0]
    assert first[0] == "run"
    assert "MATCH (s:QuestState {id: $state_id})" in first[1]
    assert "SET s.updated_at = datetime()" in first[1]
    assert first[2]["state_id"] == "q1:p1"


async def test_missing_state_raises_not_found_and_writes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    h = _Harness(monkeypatch)
    with pytest.raises(QuestTransitionError) as exc:
        await h.run(_write(), None)
    assert exc.value.code == "QUEST_NOT_FOUND"
    assert h.kinds() == ["run"]


async def test_already_completed_returns_stored_choice_and_writes_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    h = _Harness(monkeypatch)
    out = await h.run(_write(chosen_choice_id="choice-new"), _row("completed", "choice-old"))
    assert out == QuestCompletionOutcome(already_completed=True, chosen_choice_id="choice-old")
    assert h.kinds() == ["run"]


@pytest.mark.parametrize("status", ["offered", "failed", "declined"])
async def test_wrong_status_raises_transition_invalid(
    monkeypatch: pytest.MonkeyPatch, status: str
) -> None:
    h = _Harness(monkeypatch)
    with pytest.raises(QuestTransitionError) as exc:
        await h.run(_write(), _row(status))
    assert exc.value.code == "QUEST_TRANSITION_INVALID"
    assert h.kinds() == ["run"]


@pytest.mark.parametrize("status", ["accepted", "in_progress"])
async def test_accepted_and_in_progress_complete(monkeypatch: pytest.MonkeyPatch, status: str) -> None:
    h = _Harness(monkeypatch)
    out = await h.run(_write(), _row(status))
    assert out == QuestCompletionOutcome(already_completed=False, chosen_choice_id="choice-a")


async def test_unmet_objectives_raise_with_ids_and_write_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    h = _Harness(monkeypatch)
    h.unmet = ["o-visit"]
    with pytest.raises(QuestTransitionError) as exc:
        await h.run(_write(), _row())
    assert exc.value.code == "QUEST_OBJECTIVES_UNMET"
    assert exc.value.unmet_objective_ids == ("o-visit",)
    assert h.kinds() == ["run", "unmet"]
    kw = h.of("unmet")[0][1]
    assert kw["quest_id"] == "q1" and kw["player_id"] == "p1"
    assert tuple(kw["objectives"]) == _write().objectives


async def test_full_order_of_writes(monkeypatch: pytest.MonkeyPatch) -> None:
    h = _Harness(monkeypatch)
    await h.run(_write(), _row())
    assert h.kinds() == [
        "run", "unmet", "item", "item", "currency", "reputation", "run", "node_status", "event",
    ]


async def test_delivery_moves_player_item_to_deliver_to_id(monkeypatch: pytest.MonkeyPatch) -> None:
    h = _Harness(monkeypatch)
    await h.run(_write(), _row())
    kw = h.of("item")[0][1]
    assert kw["source_id"] == "p1"
    assert kw["destination_id"] == "npc-giver"
    assert kw["item_id"] == "ledger"
    assert kw["transfer_kind"] == "quest_delivery"
    assert kw["request_id"] == kw["idempotency_key"] == f"{_KEY}:o-del"


async def test_item_reward_comes_from_reward_source(monkeypatch: pytest.MonkeyPatch) -> None:
    h = _Harness(monkeypatch)
    await h.run(_write(), _row())
    kw = h.of("item")[1][1]
    assert (kw["source_id"], kw["destination_id"]) == ("system", "p1")
    assert (kw["item_id"], kw["quantity"]) == ("sword", 2)
    assert kw["transfer_kind"] == "quest_reward"
    assert kw["request_id"] == kw["idempotency_key"] == f"{_KEY}:sword"


async def test_currency_reward_keys_and_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    h = _Harness(monkeypatch)
    await h.run(_write(reward_source_id="npc-giver"), _row())
    kw = h.of("currency")[0][1]
    assert (kw["source_id"], kw["destination_id"], kw["amount"]) == ("npc-giver", "p1", 25)
    assert kw["transfer_kind"] == "quest_reward"
    assert kw["request_id"] == kw["idempotency_key"] == kw["session_scope"] == _KEY
    assert kw["settings"] is _SETTINGS


async def test_zero_currency_is_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    h = _Harness(monkeypatch)
    await h.run(_write(currency_amount=0), _row())
    assert h.of("currency") == []


async def test_reputation_only_with_faction(monkeypatch: pytest.MonkeyPatch) -> None:
    h = _Harness(monkeypatch)
    await h.run(_write(), _row())
    kw = h.of("reputation")[0][1]
    assert (kw["character_id"], kw["faction_id"], kw["delta"]) == ("p1", "guild", 5)
    h2 = _Harness(monkeypatch)
    await h2.run(_write(faction_id=None), _row())
    assert h2.of("reputation") == []


async def test_only_deliver_objectives_transfer_items(monkeypatch: pytest.MonkeyPatch) -> None:
    h = _Harness(monkeypatch)
    await h.run(_write(item_rewards=()), _row())
    assert [c[1]["transfer_kind"] for c in h.of("item")] == ["quest_delivery"]


async def test_state_write_precedes_node_status_and_event(monkeypatch: pytest.MonkeyPatch) -> None:
    h = _Harness(monkeypatch)
    await h.run(_write(), _row())
    state_run = h.calls[h.kinds().index("reputation") + 1]
    assert state_run[0] == "run"
    query, params = state_run[1], state_run[2]
    assert "completed" in query or "completed" in params.values()
    assert "rewards_applied" in query and "chosen_choice_id" in query and "updated_at" in query
    assert "choice-a" in params.values()
    assert h.of("node_status") == [("node_status", "q1", "completed")]
    assert h.of("event") == [("event", "EVENT")]


async def test_currency_failure_propagates_before_state_write(monkeypatch: pytest.MonkeyPatch) -> None:
    h = _Harness(monkeypatch)
    h.fail_currency = True
    with pytest.raises(CurrencyInsufficientFundsError):
        await h.run(_write(reward_source_id="npc-giver"), _row())
    assert h.kinds() == ["run", "unmet", "item", "item", "currency"]


async def test_item_failure_propagates_before_later_writes(monkeypatch: pytest.MonkeyPatch) -> None:
    h = _Harness(monkeypatch)
    h.fail_item = True
    with pytest.raises(QuestTransitionError) as exc:
        await h.run(_write(), _row())
    assert exc.value.code == "BOOM"
    assert h.kinds() == ["run", "unmet", "item"]
