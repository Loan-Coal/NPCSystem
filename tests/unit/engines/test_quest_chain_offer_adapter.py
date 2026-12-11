"""
Unit tests for engines.quest.quest_chain_offer_adapter.QuestChainOfferAdapter.

Covers:
- offer_quest offers a defined quest with the definition's title, objectives, rewards,
  reward source, choices and delivery target
- offer_quest uses a deterministic idempotency_key derived from quest_id + player_id
- offer_quest raises QuestTransitionError when quest node not found
- offer_quest returns an existing player state unchanged
- offer_quest logs a warning and returns None when the quest has no definition
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from unittest.mock import AsyncMock, MagicMock

import pytest

from npc_engine.engines.quest.quest_chain_offer_adapter import QuestChainOfferAdapter

_ADAPTER_LOGGER = "npc_engine.engines.quest.quest_chain_offer_adapter"

_DEFINITION_JSON = (
    '{"title": "Find the stolen goods", '
    '"objectives": [{"objective_id": "o1", "target_count": 1, '
    '"objective_type": "deliver", "target_id": "item-goods"}], '
    '"item_rewards": [{"item_id": "sword", "quantity": 2}], '
    '"currency_reward": 30, '
    '"reward_source_id": "system", '
    '"deliver_to_id": "npc-mayor", '
    '"choices": [{"choice_id": "return"}, {"choice_id": "keep"}]}'
)


@contextmanager
def _captured_warnings() -> Iterator[list[logging.LogRecord]]:
    """Capture on the adapter's module logger directly, not via caplog.

    utils/logging.py sets propagate=False on the npc_engine logger, so once any earlier
    test calls configure_logging(), caplog sees nothing (idiom: test_event_rng_seed_logging.py).
    """
    records: list[logging.LogRecord] = []

    class _Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    handler = _Capture(level=logging.WARNING)
    logger = logging.getLogger(_ADAPTER_LOGGER)
    logger.addHandler(handler)
    try:
        yield records
    finally:
        logger.removeHandler(handler)


def _make_chain_repo(
    quest_node: dict | None,
    existing_state: dict | None = None,
) -> MagicMock:
    """Return a mock QuestChainGraphPort whose get_quest/get_quest_state return the given values."""
    repo = MagicMock()
    repo.get_quest = AsyncMock(return_value=quest_node)
    repo.get_quest_state = AsyncMock(return_value=existing_state)
    return repo


def _node(quest_id: str, definition: str | None = _DEFINITION_JSON) -> dict:
    return {"id": quest_id, "description": "node description", "definition": definition}


def _offer_service() -> MagicMock:
    service = MagicMock()
    service.offer_quest = AsyncMock(return_value={"status": "offered"})
    return service


@pytest.mark.asyncio
async def test_offer_quest_offers_with_definition_fields() -> None:
    """Adapter offers the quest with title, objectives, rewards, source, choices and target."""
    service = _offer_service()
    adapter = QuestChainOfferAdapter(offer_service=service, chain_repo=_make_chain_repo(_node("q-1")))

    result = await adapter.offer_quest(next_quest_id="q-1", player_id="player-1")

    assert result == {"status": "offered"}
    service.offer_quest.assert_awaited_once()
    kwargs = service.offer_quest.call_args.kwargs
    assert kwargs["quest_id"] == "q-1"
    assert kwargs["player_id"] == "player-1"
    assert kwargs["title"] == "Find the stolen goods"
    assert [o.objective_id for o in kwargs["objectives"]] == ["o1"]
    assert [(r.item_id, r.quantity) for r in kwargs["item_rewards"]] == [("sword", 2)]
    assert kwargs["currency_reward"].amount == 30
    assert kwargs["reward_source_id"] == "system"
    assert [c.choice_id for c in kwargs["choices"]] == ["return", "keep"]
    assert kwargs["deliver_to_id"] == "npc-mayor"


@pytest.mark.asyncio
async def test_offer_quest_without_currency_reward_passes_none() -> None:
    """A definition with no currency reward is offered with currency_reward=None."""
    definition = '{"title": "T", "objectives": [{"objective_id": "o1", "target_count": 1, "objective_type": "visit", "target_id": "loc"}]}'
    service = _offer_service()
    adapter = QuestChainOfferAdapter(
        offer_service=service, chain_repo=_make_chain_repo(_node("q-1", definition))
    )

    await adapter.offer_quest(next_quest_id="q-1", player_id="player-1")

    kwargs = service.offer_quest.call_args.kwargs
    assert kwargs["currency_reward"] is None
    assert kwargs["item_rewards"] == []
    assert kwargs["choices"] == []
    assert kwargs["deliver_to_id"] is None


@pytest.mark.asyncio
async def test_offer_quest_idempotency_key_is_deterministic() -> None:
    """Same quest_id + player_id must produce the same idempotency_key across calls."""
    service = _offer_service()
    adapter = QuestChainOfferAdapter(offer_service=service, chain_repo=_make_chain_repo(_node("q-2")))

    await adapter.offer_quest(next_quest_id="q-2", player_id="p-1")
    await adapter.offer_quest(next_quest_id="q-2", player_id="p-1")

    calls = service.offer_quest.call_args_list
    assert calls[0].kwargs["meta"].idempotency_key == calls[1].kwargs["meta"].idempotency_key


@pytest.mark.asyncio
async def test_offer_quest_raises_when_quest_not_found() -> None:
    """Adapter must raise QuestTransitionError(QUEST_NOT_FOUND) when the Quest node does not exist."""
    from npc_engine.utils.errors import QuestTransitionError

    service = MagicMock()
    adapter = QuestChainOfferAdapter(offer_service=service, chain_repo=_make_chain_repo(None))

    with pytest.raises(QuestTransitionError) as exc:
        await adapter.offer_quest(next_quest_id="ghost-quest", player_id="player-1")
    assert exc.value.code == "QUEST_NOT_FOUND"


@pytest.mark.asyncio
async def test_offer_quest_returns_existing_state_unchanged() -> None:
    """When the player already has a state for the quest, it is returned and nothing is offered."""
    existing = {"quest_id": "q-1", "player_id": "player-1", "status": "accepted", "title": "Already"}
    service = _offer_service()
    repo = _make_chain_repo(_node("q-1"), existing_state=existing)
    adapter = QuestChainOfferAdapter(offer_service=service, chain_repo=repo)

    result = await adapter.offer_quest(next_quest_id="q-1", player_id="player-1")

    assert result == existing
    service.offer_quest.assert_not_awaited()
    repo.get_quest_state.assert_awaited_once_with(quest_id="q-1", player_id="player-1")


@pytest.mark.asyncio
@pytest.mark.parametrize("definition", [None, ""])
async def test_offer_quest_without_definition_warns_and_returns_none(
    definition: str | None,
) -> None:
    """A quest with no definition is not offered: a warning is logged and None is returned."""
    service = _offer_service()
    adapter = QuestChainOfferAdapter(
        offer_service=service, chain_repo=_make_chain_repo(_node("q-1", definition))
    )

    with _captured_warnings() as records:
        result = await adapter.offer_quest(next_quest_id="q-1", player_id="player-1")

    assert result is None
    service.offer_quest.assert_not_awaited()
    assert any(r.levelno == logging.WARNING for r in records)
