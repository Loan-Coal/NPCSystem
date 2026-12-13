"""
Layer: engines
Purpose: Unit tests for quest_view_from_state, the accept_quest and complete_quest handlers,
         the unmet-objective ids in ActionRejectedError.details, and the wired nine-type handler map.
Does NOT: perform Neo4j I/O; repository, lifecycle engine and completion service are mocked.
"""

from __future__ import annotations

import hashlib
import typing
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest

from npc_engine.engines.action.action_service import ActionService
from npc_engine.engines.action.models import (
    AcceptQuestAction,
    Action,
    ActionRequest,
    ActionResult,
    CompleteQuestAction,
)
from npc_engine.engines.action.quest_handlers import QuestHandlers
from npc_engine.engines.quest.models import (
    QuestChoice,
    QuestObjectiveInput,
    QuestRewardCurrency,
    QuestStateRecord,
    QuestStatus,
    QuestTransitionMeta,
)
from npc_engine.engines.quest.quest_completion_service import (
    QuestCompletionResult,
    QuestCompletionService,
)
from npc_engine.engines.quest.quest_lifecycle_engine import QuestLifecycleEngine
from npc_engine.engines.quest.quest_view import QuestView, quest_view_from_state
from npc_engine.utils.errors import (
    ActionRejectedError,
    NodeNotFoundError,
    QuestTransitionError,
)

_ACTION_ID = UUID("44444444-4444-4444-8444-444444444444")
_PLAYER_ID = "player-quest-1"
_QUEST_ID = "quest-1"


def _state(
    status: QuestStatus = QuestStatus.ACCEPTED,
    *,
    choices: list[QuestChoice] | None = None,
    chosen: str | None = None,
    currency: int | None = None,
) -> QuestStateRecord:
    return QuestStateRecord(
        quest_id=_QUEST_ID,
        player_id=_PLAYER_ID,
        title="Find the ledger",
        status=status,
        objectives=[QuestObjectiveInput(objective_id="o-1", target_count=1, target_id="ledger")],
        objective_progress={"o-1": 0},
        item_rewards=[],
        currency_reward=QuestRewardCurrency(amount=currency) if currency else None,
        choices=choices or [],
        chosen_choice_id=chosen,
    )


def _collaborators(
    state: QuestStateRecord | None = None,
) -> tuple[MagicMock, MagicMock, MagicMock]:
    state = state or _state()
    # No spec on the repository: check_player does not exist on Neo4jPlayerActionRepository yet.
    repo = MagicMock()
    repo.check_player = AsyncMock(return_value=None)
    lifecycle = MagicMock(spec=QuestLifecycleEngine)
    lifecycle.accept_quest = AsyncMock(return_value=state.model_dump(mode="python"))
    completion = MagicMock(spec=QuestCompletionService)
    completion.complete = AsyncMock(
        return_value=QuestCompletionResult(state=state, next_quest_ids=["quest-2", "quest-3"])
    )
    return repo, lifecycle, completion


def _handlers(repo: MagicMock, lifecycle: MagicMock, completion: MagicMock) -> QuestHandlers:
    return QuestHandlers(repository=repo, lifecycle=lifecycle, completion=completion)


def _expected_meta(action: AcceptQuestAction | CompleteQuestAction) -> QuestTransitionMeta:
    return QuestTransitionMeta(
        request_id=str(_ACTION_ID),
        actor_id=_PLAYER_ID,
        reason=action.type,
        idempotency_key=str(_ACTION_ID),
        idempotency_request_hash=hashlib.sha256(action.model_dump_json().encode()).hexdigest(),
    )


# ---------------------------------------------------------------------------
# quest_view_from_state
# ---------------------------------------------------------------------------


def test_quest_view_copies_id_title_status_and_objectives() -> None:
    """The view carries the quest's identity, status and objectives."""
    view = quest_view_from_state(_state(QuestStatus.ACCEPTED))

    assert isinstance(view, QuestView)
    assert view.quest_id == _QUEST_ID
    assert view.title == "Find the ledger"
    assert view.status == QuestStatus.ACCEPTED
    assert [o.objective_id for o in view.objectives] == ["o-1"]
    assert view.choice_ids == []
    assert view.chosen_choice_id is None
    assert view.currency_reward is None


def test_quest_view_exposes_choice_ids_chosen_choice_and_currency() -> None:
    """Choice ids, the committed choice and the currency amount are projected."""
    state = _state(
        QuestStatus.COMPLETED,
        choices=[QuestChoice(choice_id="spare"), QuestChoice(choice_id="kill")],
        chosen="spare",
        currency=25,
    )
    view = quest_view_from_state(state)

    assert view.choice_ids == ["spare", "kill"]
    assert view.chosen_choice_id == "spare"
    assert view.currency_reward == 25
    assert view.status == QuestStatus.COMPLETED


# ---------------------------------------------------------------------------
# accept_quest
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_accept_checks_player_then_accepts_with_meta() -> None:
    """The player is checked, then the lifecycle engine gets the quest, player and DEC-383 meta."""
    repo, lifecycle, completion = _collaborators()
    action = AcceptQuestAction(quest_id=_QUEST_ID)
    await _handlers(repo, lifecycle, completion).accept(_ACTION_ID, _PLAYER_ID, action)

    repo.check_player.assert_awaited_once_with(player_id=_PLAYER_ID)
    lifecycle.accept_quest.assert_awaited_once_with(
        quest_id=_QUEST_ID, player_id=_PLAYER_ID, meta=_expected_meta(action)
    )
    completion.complete.assert_not_awaited()


@pytest.mark.asyncio
async def test_accept_returns_quest_view_of_stored_state() -> None:
    """The result has type accept_quest and `quest` built from the persisted state."""
    repo, lifecycle, completion = _collaborators(_state(QuestStatus.ACCEPTED))
    result = await _handlers(repo, lifecycle, completion).accept(
        _ACTION_ID, _PLAYER_ID, AcceptQuestAction(quest_id=_QUEST_ID)
    )

    assert isinstance(result, ActionResult)
    assert result.action_id == _ACTION_ID
    assert result.type == "accept_quest"
    assert result.quest is not None
    assert result.quest.quest_id == _QUEST_ID
    assert result.quest.status == QuestStatus.ACCEPTED
    assert result.next_quest_ids == []


@pytest.mark.asyncio
async def test_accept_unknown_player_raises_before_any_transition() -> None:
    """A missing player propagates NodeNotFoundError and the quest is not touched."""
    repo, lifecycle, completion = _collaborators()
    repo.check_player = AsyncMock(side_effect=NodeNotFoundError(node_type="Character", node_id=_PLAYER_ID))

    with pytest.raises(NodeNotFoundError):
        await _handlers(repo, lifecycle, completion).accept(
            _ACTION_ID, _PLAYER_ID, AcceptQuestAction(quest_id=_QUEST_ID)
        )
    lifecycle.accept_quest.assert_not_awaited()


@pytest.mark.asyncio
async def test_accept_propagates_transition_error() -> None:
    """A QuestTransitionError from the engine reaches ActionService unchanged."""
    repo, lifecycle, completion = _collaborators()
    lifecycle.accept_quest = AsyncMock(
        side_effect=QuestTransitionError(code="QUEST_LOCKED", detail="locked")
    )
    with pytest.raises(QuestTransitionError) as exc:
        await _handlers(repo, lifecycle, completion).accept(
            _ACTION_ID, _PLAYER_ID, AcceptQuestAction(quest_id=_QUEST_ID)
        )
    assert exc.value.code == "QUEST_LOCKED"


# ---------------------------------------------------------------------------
# complete_quest
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_complete_forwards_choice_and_meta() -> None:
    """The completion service gets quest, player, choice and DEC-383 meta."""
    repo, lifecycle, completion = _collaborators(_state(QuestStatus.COMPLETED, chosen="spare"))
    action = CompleteQuestAction(quest_id=_QUEST_ID, choice_id="spare")
    await _handlers(repo, lifecycle, completion).complete(_ACTION_ID, _PLAYER_ID, action)

    completion.complete.assert_awaited_once_with(
        quest_id=_QUEST_ID, player_id=_PLAYER_ID, choice_id="spare", meta=_expected_meta(action)
    )
    lifecycle.accept_quest.assert_not_awaited()


@pytest.mark.asyncio
async def test_complete_returns_quest_and_next_quest_ids() -> None:
    """The result has type complete_quest, the completed `quest` and `next_quest_ids`."""
    repo, lifecycle, completion = _collaborators(_state(QuestStatus.COMPLETED))
    result = await _handlers(repo, lifecycle, completion).complete(
        _ACTION_ID, _PLAYER_ID, CompleteQuestAction(quest_id=_QUEST_ID)
    )

    assert result.action_id == _ACTION_ID
    assert result.type == "complete_quest"
    assert result.quest is not None
    assert result.quest.status == QuestStatus.COMPLETED
    assert result.next_quest_ids == ["quest-2", "quest-3"]


@pytest.mark.asyncio
async def test_complete_propagates_unmet_objectives_error() -> None:
    """The unmet-objective error, with its ids, reaches ActionService unchanged."""
    repo, lifecycle, completion = _collaborators()
    completion.complete = AsyncMock(
        side_effect=QuestTransitionError(
            code="QUEST_OBJECTIVES_UNMET", detail="Objectives not met", unmet_objective_ids=("o-1",)
        )
    )
    with pytest.raises(QuestTransitionError) as exc:
        await _handlers(repo, lifecycle, completion).complete(
            _ACTION_ID, _PLAYER_ID, CompleteQuestAction(quest_id=_QUEST_ID)
        )
    assert exc.value.unmet_objective_ids == ("o-1",)


# ---------------------------------------------------------------------------
# ActionService: unmet objective ids in ActionRejectedError.details
# ---------------------------------------------------------------------------


def _service_raising(error: Exception) -> ActionService:
    idempotency = MagicMock()
    idempotency.preflight = AsyncMock(
        return_value=MagicMock(decision="proceed", request_hash="h", response_body=None)
    )
    idempotency.finalize = AsyncMock()
    idempotency.release = AsyncMock()

    async def _handler(action_id: UUID, player_id: str, action: object) -> ActionResult:
        raise error

    return ActionService(idempotency=idempotency, handlers={"complete_quest": _handler})


@pytest.mark.asyncio
async def test_action_service_puts_unmet_objective_ids_in_details() -> None:
    """QUEST_OBJECTIVES_UNMET keeps its code and lists the unmet ids in `details`."""
    service = _service_raising(
        QuestTransitionError(
            code="QUEST_OBJECTIVES_UNMET",
            detail="Objectives not met",
            unmet_objective_ids=("o-visit", "o-del"),
        )
    )
    request = ActionRequest(
        action_id=_ACTION_ID, player_id=_PLAYER_ID, action=CompleteQuestAction(quest_id=_QUEST_ID)
    )
    with pytest.raises(ActionRejectedError) as exc:
        await service.execute(request)

    assert exc.value.code == "QUEST_OBJECTIVES_UNMET"
    assert tuple(exc.value.details) == ("o-visit", "o-del")


@pytest.mark.asyncio
async def test_action_service_leaves_details_empty_without_unmet_ids() -> None:
    """A transition error with no unmet ids gives empty `details`."""
    service = _service_raising(QuestTransitionError(code="QUEST_CHOICE_REQUIRED", detail="needs a choice"))
    request = ActionRequest(
        action_id=_ACTION_ID, player_id=_PLAYER_ID, action=CompleteQuestAction(quest_id=_QUEST_ID)
    )
    with pytest.raises(ActionRejectedError) as exc:
        await service.execute(request)

    assert exc.value.code == "QUEST_CHOICE_REQUIRED"
    assert tuple(exc.value.details) == ()


# ---------------------------------------------------------------------------
# Wired handler map
# ---------------------------------------------------------------------------


def test_wired_handler_map_covers_all_nine_action_types() -> None:
    """The singleton ActionService has a handler for every type in the Action union."""
    from npc_engine.api.dependencies_engines.action import get_action_service

    union = typing.get_args(typing.get_args(Action)[0])
    expected = {typing.get_args(member.model_fields["type"].annotation)[0] for member in union}
    assert len(expected) == 9
    assert {"accept_quest", "complete_quest"} <= expected

    get_action_service.cache_clear()
    try:
        assert set(get_action_service()._handlers) == expected
    finally:
        get_action_service.cache_clear()
