"""
test_quest_completion_service.py - Unit tests for QuestCompletionService (DEC-384).

Pins the six steps: not found, choice rules (required, unknown, final), per-choice overrides of
the completion write, the quest_completed event, offering the next quests, and a repeat call that
offers again without paying.

Does NOT: touch Neo4j or the LLM; every collaborator is a mock.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import BaseModel, ConfigDict, ValidationError

from npc_engine.engines.quest.models import (
    QuestChoice,
    QuestObjectiveInput,
    QuestRewardCurrency,
    QuestRewardItem,
    QuestStateRecord,
    QuestStatus,
    QuestTransitionMeta,
)
from npc_engine.engines.quest.quest_completion_service import (
    QuestCompletionResult,
    QuestCompletionService,
)
from npc_engine.graph.quest.quest_completion_writer import QuestCompletionOutcome
from npc_engine.type_registry.contracts import TypeRegistry
from npc_engine.utils.errors import QuestTransitionError

_QUEST = "quest-a"
_PLAYER = "player-1"


class _FakeEventModel(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str = ""
    summary: str = ""
    provenance: dict = {}


def _meta() -> QuestTransitionMeta:
    return QuestTransitionMeta(
        request_id="req-1",
        actor_id=_PLAYER,
        reason="complete",
        idempotency_key="idem-1",
        idempotency_request_hash="hash-1",
    )


def _state(
    *,
    status: QuestStatus = QuestStatus.ACCEPTED,
    choices: list[QuestChoice] | None = None,
    chosen: str | None = None,
) -> dict[str, Any]:
    record = QuestStateRecord(
        quest_id=_QUEST,
        player_id=_PLAYER,
        reward_source_id="system",
        title="A quest",
        status=status,
        objectives=[
            QuestObjectiveInput(objective_id="o-del", target_count=1, objective_type="deliver", target_id="ledger"),
            QuestObjectiveInput(objective_id="o-visit", target_count=1, objective_type="visit", target_id="loc-1"),
        ],
        objective_progress={"o-del": 1, "o-visit": 1},
        item_rewards=[QuestRewardItem(item_id="sword", quantity=2)],
        currency_reward=QuestRewardCurrency(amount=25),
        choices=choices or [],
        chosen_choice_id=chosen,
        deliver_to_id="giver-1",
    )
    return record.model_dump(mode="python")


_LEFT = QuestChoice(choice_id="left")
_RIGHT = QuestChoice(
    choice_id="right",
    deliver_to_id="giver-2",
    reward_source_id="payer-2",
    currency_reward=40,
    faction_id="guild",
    reputation_delta=5,
)


class _Rig:
    def __init__(self, states: list[dict[str, Any] | None], outcome: QuestCompletionOutcome | None = None) -> None:
        self.quest_repo = MagicMock()
        self.quest_repo.get_quest_state = AsyncMock(side_effect=states)
        self.completion_repo = MagicMock()
        self.completion_repo.complete = AsyncMock(
            return_value=outcome or QuestCompletionOutcome(already_completed=False, chosen_choice_id=None)
        )
        self.chain_resolver = MagicMock()
        self.chain_resolver.offer_next = AsyncMock(return_value=["quest-b"])
        clock = MagicMock()
        clock.current_tick = 7
        self.service = QuestCompletionService(
            quest_repo=self.quest_repo,
            completion_repo=self.completion_repo,
            chain_resolver=self.chain_resolver,
            registry=TypeRegistry(schema_version="1.0", node_models={"event": _FakeEventModel}),
            clock=clock,
        )

    async def complete(self, choice_id: str | None = None) -> QuestCompletionResult:
        return await self.service.complete(
            quest_id=_QUEST, player_id=_PLAYER, choice_id=choice_id, meta=_meta()
        )

    def write_and_event(self) -> tuple[Any, Any]:
        call = self.completion_repo.complete.await_args
        write = call.kwargs["write"] if "write" in call.kwargs else call.args[0]
        event = call.kwargs["event_node"] if "event_node" in call.kwargs else call.args[1]
        return write, event


async def test_missing_state_raises_not_found_and_pays_nothing() -> None:
    rig = _Rig([None])
    with pytest.raises(QuestTransitionError) as exc:
        await rig.complete()
    assert exc.value.code == "QUEST_NOT_FOUND"
    rig.completion_repo.complete.assert_not_awaited()
    rig.chain_resolver.offer_next.assert_not_awaited()


async def test_choices_exist_and_none_given_raises_required() -> None:
    rig = _Rig([_state(choices=[_LEFT, _RIGHT])])
    with pytest.raises(QuestTransitionError) as exc:
        await rig.complete(None)
    assert exc.value.code == "QUEST_CHOICE_REQUIRED"
    rig.completion_repo.complete.assert_not_awaited()
    rig.chain_resolver.offer_next.assert_not_awaited()


async def test_id_not_in_choices_raises_unknown() -> None:
    rig = _Rig([_state(choices=[_LEFT, _RIGHT])])
    with pytest.raises(QuestTransitionError) as exc:
        await rig.complete("middle")
    assert exc.value.code == "QUEST_CHOICE_UNKNOWN"
    rig.completion_repo.complete.assert_not_awaited()
    rig.chain_resolver.offer_next.assert_not_awaited()


async def test_any_id_on_a_quest_without_choices_raises_unknown() -> None:
    rig = _Rig([_state()])
    with pytest.raises(QuestTransitionError) as exc:
        await rig.complete("left")
    assert exc.value.code == "QUEST_CHOICE_UNKNOWN"
    rig.completion_repo.complete.assert_not_awaited()


async def test_completed_with_a_different_choice_raises_final() -> None:
    rig = _Rig([_state(status=QuestStatus.COMPLETED, choices=[_LEFT, _RIGHT], chosen="left")])
    with pytest.raises(QuestTransitionError) as exc:
        await rig.complete("right")
    assert exc.value.code == "QUEST_CHOICE_FINAL"
    rig.completion_repo.complete.assert_not_awaited()
    rig.chain_resolver.offer_next.assert_not_awaited()


async def test_repo_answers_already_completed_with_other_choice_raises_final() -> None:
    outcome = QuestCompletionOutcome(already_completed=True, chosen_choice_id="left")
    rig = _Rig([_state(choices=[_LEFT, _RIGHT])], outcome)
    with pytest.raises(QuestTransitionError) as exc:
        await rig.complete("right")
    assert exc.value.code == "QUEST_CHOICE_FINAL"
    rig.chain_resolver.offer_next.assert_not_awaited()


async def test_repo_error_propagates_and_nothing_is_offered() -> None:
    rig = _Rig([_state()])
    rig.completion_repo.complete.side_effect = QuestTransitionError(
        code="QUEST_OBJECTIVES_UNMET", detail="Objectives not met", unmet_objective_ids=("o-visit",)
    )
    with pytest.raises(QuestTransitionError) as exc:
        await rig.complete()
    assert exc.value.code == "QUEST_OBJECTIVES_UNMET"
    rig.chain_resolver.offer_next.assert_not_awaited()


async def test_no_choices_quest_writes_the_quest_values() -> None:
    rig = _Rig([_state(), _state(status=QuestStatus.COMPLETED)])
    await rig.complete()
    write, _ = rig.write_and_event()
    assert write.quest_id == _QUEST
    assert write.player_id == _PLAYER
    assert [(o.objective_id, o.objective_type, o.target_id) for o in write.objectives] == [
        ("o-del", "deliver", "ledger"),
        ("o-visit", "visit", "loc-1"),
    ]
    assert [(g.item_id, g.quantity) for g in write.item_rewards] == [("sword", 2)]
    assert write.currency_amount == 25
    assert write.reward_source_id == "system"
    assert write.deliver_to_id == "giver-1"
    assert write.faction_id is None
    assert write.reputation_delta == 0
    assert write.chosen_choice_id is None


async def test_choice_with_no_overrides_keeps_the_quest_values() -> None:
    rig = _Rig([_state(choices=[_LEFT, _RIGHT]), _state(status=QuestStatus.COMPLETED, chosen="left")])
    await rig.complete("left")
    write, _ = rig.write_and_event()
    assert write.chosen_choice_id == "left"
    assert write.deliver_to_id == "giver-1"
    assert write.reward_source_id == "system"
    assert write.currency_amount == 25
    assert write.faction_id is None
    assert write.reputation_delta == 0


async def test_choice_overrides_deliver_source_currency_and_applies_faction() -> None:
    rig = _Rig([_state(choices=[_LEFT, _RIGHT]), _state(status=QuestStatus.COMPLETED, chosen="right")])
    await rig.complete("right")
    write, _ = rig.write_and_event()
    assert write.chosen_choice_id == "right"
    assert write.deliver_to_id == "giver-2"
    assert write.reward_source_id == "payer-2"
    assert write.currency_amount == 40
    assert write.faction_id == "guild"
    assert write.reputation_delta == 5
    assert [(g.item_id, g.quantity) for g in write.item_rewards] == [("sword", 2)]


async def test_each_override_is_independent() -> None:
    only_source = QuestChoice(choice_id="s", reward_source_id="payer-3")
    rig = _Rig([_state(choices=[only_source]), _state(status=QuestStatus.COMPLETED, chosen="s")])
    await rig.complete("s")
    write, _ = rig.write_and_event()
    assert write.reward_source_id == "payer-3"
    assert write.deliver_to_id == "giver-1"
    assert write.currency_amount == 25


async def test_quest_without_currency_pays_zero() -> None:
    state = _state()
    state["currency_reward"] = None
    rig = _Rig([state, _state(status=QuestStatus.COMPLETED)])
    await rig.complete()
    write, _ = rig.write_and_event()
    assert write.currency_amount == 0


async def test_event_is_a_quest_completed_lifecycle_event() -> None:
    rig = _Rig([_state(), _state(status=QuestStatus.COMPLETED)])
    await rig.complete()
    _, event = rig.write_and_event()
    assert event.event_type == "quest_completed"
    assert event.tick_id == 7
    assert event.id == f"{_QUEST}:{_PLAYER}:quest_completed:req-1"
    assert event.provenance["idempotency_key"] == "idem-1"


async def test_completion_offers_next_quests_for_the_choice_and_returns_reread_state() -> None:
    final = _state(status=QuestStatus.COMPLETED, choices=[_LEFT, _RIGHT], chosen="left")
    rig = _Rig([_state(choices=[_LEFT, _RIGHT]), final])
    result = await rig.complete("left")
    rig.chain_resolver.offer_next.assert_awaited_once_with(
        quest_id=_QUEST, player_id=_PLAYER, choice_id="left"
    )
    assert rig.quest_repo.get_quest_state.await_count == 2
    assert result.next_quest_ids == ["quest-b"]
    assert result.state.status == QuestStatus.COMPLETED
    assert result.state.chosen_choice_id == "left"


async def test_quest_without_choices_offers_with_no_choice() -> None:
    rig = _Rig([_state(), _state(status=QuestStatus.COMPLETED)])
    await rig.complete()
    rig.chain_resolver.offer_next.assert_awaited_once_with(
        quest_id=_QUEST, player_id=_PLAYER, choice_id=None
    )


async def test_repeat_call_offers_again_without_paying() -> None:
    done = _state(status=QuestStatus.COMPLETED, choices=[_LEFT, _RIGHT], chosen="left")
    rig = _Rig([done, done])
    result = await rig.complete("left")
    rig.completion_repo.complete.assert_not_awaited()
    rig.chain_resolver.offer_next.assert_awaited_once_with(
        quest_id=_QUEST, player_id=_PLAYER, choice_id="left"
    )
    assert result.next_quest_ids == ["quest-b"]
    assert result.state.status == QuestStatus.COMPLETED


async def test_repeat_call_without_a_choice_offers_for_the_stored_choice() -> None:
    done = _state(status=QuestStatus.COMPLETED, choices=[_LEFT, _RIGHT], chosen="left")
    rig = _Rig([done, done])
    await rig.complete(None)
    rig.completion_repo.complete.assert_not_awaited()
    rig.chain_resolver.offer_next.assert_awaited_once_with(
        quest_id=_QUEST, player_id=_PLAYER, choice_id="left"
    )


async def test_repeat_call_on_a_quest_without_choices_offers_again() -> None:
    done = _state(status=QuestStatus.COMPLETED)
    rig = _Rig([done, done])
    result = await rig.complete()
    rig.completion_repo.complete.assert_not_awaited()
    rig.chain_resolver.offer_next.assert_awaited_once()
    assert result.next_quest_ids == ["quest-b"]


async def test_repo_already_completed_with_same_choice_still_offers() -> None:
    outcome = QuestCompletionOutcome(already_completed=True, chosen_choice_id="left")
    rig = _Rig([_state(choices=[_LEFT, _RIGHT]), _state(status=QuestStatus.COMPLETED, chosen="left")], outcome)
    result = await rig.complete("left")
    rig.chain_resolver.offer_next.assert_awaited_once()
    assert result.next_quest_ids == ["quest-b"]


def test_result_is_frozen() -> None:
    result = QuestCompletionResult(state=QuestStateRecord.model_validate(_state()), next_quest_ids=[])
    with pytest.raises(ValidationError):
        result.next_quest_ids = ["x"]  # type: ignore[misc]
