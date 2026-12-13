"""
Module: test_quest_chain_resolver
Layer: tests (unit)
Purpose: Unit tests for QuestChainResolver.offer_next — complete edges plus the stored choice's edge.

Does NOT: touch Neo4j, call the LLM, or exercise real graph queries.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from npc_engine.engines.quest.quest_chain_resolver import QuestChainResolver


def _make_chain_repo(
    unlocked: list[str] | None = None,
    choice_unlock: str | None = None,
) -> Any:
    """Return a mock QuestChainGraphPort with configurable return values."""
    repo = MagicMock()
    repo.get_unlocked_quests = AsyncMock(return_value=unlocked or [])
    repo.get_choice_unlocked_quest = AsyncMock(return_value=choice_unlock)
    return repo


# ---------------------------------------------------------------------------
# offer_next (DEC-384): complete edges plus the stored choice's edge
# ---------------------------------------------------------------------------


def _offer_service(skipped: set[str] | None = None) -> Any:
    skipped = skipped or set()
    service = MagicMock()

    async def _offer(*, next_quest_id: str, player_id: str) -> dict | None:
        return None if next_quest_id in skipped else {"quest_id": next_quest_id, "status": "offered"}

    service.offer_quest = AsyncMock(side_effect=_offer)
    return service


@pytest.mark.asyncio
async def test_offer_next_offers_complete_edges_then_the_choice_edge() -> None:
    service = _offer_service()
    repo = _make_chain_repo(unlocked=["quest_b"], choice_unlock="quest_c")
    resolver = QuestChainResolver(offer_service=service, chain_repo=repo)

    offered = await resolver.offer_next(quest_id="quest_a", player_id="p1", choice_id="left")

    assert offered == ["quest_b", "quest_c"]
    repo.get_unlocked_quests.assert_awaited_once_with(quest_id="quest_a", outcome="complete")
    repo.get_choice_unlocked_quest.assert_awaited_once_with(quest_id="quest_a", choice_id="left")
    assert [c.kwargs for c in service.offer_quest.await_args_list] == [
        {"next_quest_id": "quest_b", "player_id": "p1"},
        {"next_quest_id": "quest_c", "player_id": "p1"},
    ]


@pytest.mark.asyncio
async def test_offer_next_without_a_choice_skips_the_choice_edge() -> None:
    repo = _make_chain_repo(unlocked=["quest_b"], choice_unlock="quest_c")
    resolver = QuestChainResolver(offer_service=_offer_service(), chain_repo=repo)

    offered = await resolver.offer_next(quest_id="quest_a", player_id="p1", choice_id=None)

    assert offered == ["quest_b"]
    repo.get_choice_unlocked_quest.assert_not_awaited()


@pytest.mark.asyncio
async def test_offer_next_choice_with_no_edge_offers_only_complete_edges() -> None:
    repo = _make_chain_repo(unlocked=["quest_b"], choice_unlock=None)
    service = _offer_service()
    resolver = QuestChainResolver(offer_service=service, chain_repo=repo)

    offered = await resolver.offer_next(quest_id="quest_a", player_id="p1", choice_id="left")

    assert offered == ["quest_b"]
    service.offer_quest.assert_awaited_once()


@pytest.mark.asyncio
async def test_offer_next_leaves_out_quests_the_adapter_skipped() -> None:
    repo = _make_chain_repo(unlocked=["quest_b", "quest_nodef"], choice_unlock="quest_c")
    service = _offer_service(skipped={"quest_nodef"})
    resolver = QuestChainResolver(offer_service=service, chain_repo=repo)

    offered = await resolver.offer_next(quest_id="quest_a", player_id="p1", choice_id="left")

    assert offered == ["quest_b", "quest_c"]
    assert service.offer_quest.await_count == 3


@pytest.mark.asyncio
async def test_offer_next_skipped_choice_successor_is_left_out() -> None:
    repo = _make_chain_repo(unlocked=[], choice_unlock="quest_nodef")
    resolver = QuestChainResolver(offer_service=_offer_service(skipped={"quest_nodef"}), chain_repo=repo)

    assert await resolver.offer_next(quest_id="quest_a", player_id="p1", choice_id="left") == []


@pytest.mark.asyncio
async def test_offer_next_with_no_edges_offers_nothing() -> None:
    service = _offer_service()
    resolver = QuestChainResolver(offer_service=service, chain_repo=_make_chain_repo())

    assert await resolver.offer_next(quest_id="quest_a", player_id="p1", choice_id=None) == []
    service.offer_quest.assert_not_awaited()


@pytest.mark.asyncio
async def test_offer_next_returns_already_offered_quests() -> None:
    """The adapter hands back an existing state for a quest already offered; that id still counts."""
    service = MagicMock()
    service.offer_quest = AsyncMock(return_value={"quest_id": "quest_b", "status": "accepted"})
    resolver = QuestChainResolver(offer_service=service, chain_repo=_make_chain_repo(unlocked=["quest_b"]))

    assert await resolver.offer_next(quest_id="quest_a", player_id="p1", choice_id=None) == ["quest_b"]
