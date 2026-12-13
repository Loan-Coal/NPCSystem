"""
Layer: tests/unit/engines
Purpose: Pins T47.5 told-event detection: a reply that retells an NPC's own account of an event
         matches that event, small talk and replies about another event match nothing, and a
         failed graph write is logged without costing the player the reply.
Does NOT: touch Neo4j or an LLM; the graph is a mock repository.
"""

from __future__ import annotations

import logging
from typing import Any, TypedDict
from unittest.mock import AsyncMock

import pytest

from npc_engine.engines.dialogue.told_events import ToldEventRecorder, find_told_event_ids

_WAR_ID = "northern_war_begins"
_WAR_ACCOUNT = "The northern armies have crossed the border. We are at war."
_FEAST_ID = "harvest_cancelled"
_FEAST_ACCOUNT = "The harvest festival was cancelled because the drought ruined every orchard."
_RAID_ID = "caravan_raid"
_RAID_ACCOUNT = (
    "Brigands ambushed several caravans along the mountain road, stealing grain, timber, barrels,"
    " lanterns, blankets, saddles, wagons, barley, copper and pottery."
)
_ACCOUNTS = {_WAR_ID: _WAR_ACCOUNT, _FEAST_ID: _FEAST_ACCOUNT}
_SMALL_TALK = "Welcome, traveler! Warm hearth, cold ale, and a soft bed for the night."


class _Thresholds(TypedDict):
    min_shared_words: int
    min_share: float


_THREE_WORDS = _Thresholds(min_shared_words=3, min_share=0.25)


def _row(event_id: str, summary: str, distorted: str | None, level: int) -> dict[str, Any]:
    return {
        "event": {"id": event_id, "summary": summary},
        "knowledge_state": "rumor",
        "distorted_summary": distorted,
        "distortion_level": level,
    }


def _recorder(
    rows: list[dict[str, Any]], *, write_error: Exception | None = None
) -> tuple[ToldEventRecorder, AsyncMock]:
    repo = AsyncMock()
    repo.get_events_for_npc.return_value = rows
    repo.write_batch_knowledge_propagation.side_effect = write_error
    return ToldEventRecorder(repo, **_THREE_WORDS), repo


def _written(repo: AsyncMock) -> list[dict[str, Any]]:
    writes: list[dict[str, Any]] = []
    for call in repo.write_batch_knowledge_propagation.await_args_list:
        writes.extend(call.kwargs["writes"] if "writes" in call.kwargs else call.args[0])
    return writes


def test_reply_retelling_the_account_matches_that_event() -> None:
    """A reply that retells the war account in its own words matches only the war event."""
    reply = "Aye, the northern armies crossed the border last night."

    assert find_told_event_ids(reply, _ACCOUNTS, **_THREE_WORDS) == [_WAR_ID]


def test_matching_ignores_case() -> None:
    """Upper-case words in the reply count the same as lower-case ones."""
    reply = "NORTHERN ARMIES CROSSED THE BORDER"

    assert find_told_event_ids(reply, _ACCOUNTS, **_THREE_WORDS) == [_WAR_ID]


def test_small_talk_matches_nothing() -> None:
    """A reply about the weather and ale matches none of the NPC's events."""
    assert find_told_event_ids(_SMALL_TALK, _ACCOUNTS, **_THREE_WORDS) == []


def test_reply_about_another_event_does_not_match_the_first() -> None:
    """A reply retelling the harvest account matches the harvest event and not the war one."""
    reply = "They say the harvest festival was cancelled, the drought ruined the orchard."

    assert find_told_event_ids(reply, _ACCOUNTS, **_THREE_WORDS) == [_FEAST_ID]


def test_a_reply_can_retell_two_events() -> None:
    """A reply that retells both accounts matches both events."""
    reply = (
        "The northern armies crossed the border, and the harvest festival was cancelled"
        " because of the drought."
    )

    assert sorted(find_told_event_ids(reply, _ACCOUNTS, **_THREE_WORDS)) == sorted([_WAR_ID, _FEAST_ID])


def test_stopwords_do_not_count_as_shared_words() -> None:
    """Sharing only filler words with an account is not a telling."""
    accounts = {"tax_robbery": "Merchants from the harbour were robbed with that cruel tax."}
    reply = "They were with that from the road, and this then."

    assert find_told_event_ids(reply, accounts, **_THREE_WORDS) == []


def test_words_under_four_letters_do_not_count() -> None:
    """Sharing only words of three letters or fewer is not a telling, even at a threshold of one."""
    accounts = {"short_war": "We go to war at once, he said."}
    reply = "War, war, war: we go to war at it, he is on."

    assert find_told_event_ids(reply, accounts, min_shared_words=1, min_share=0.0) == []


def test_two_shared_words_fall_short_of_the_word_count_setting() -> None:
    """Two shared words match when the setting is 2 and not when it is 3."""
    reply = "Northern armies, they say."

    assert find_told_event_ids(reply, _ACCOUNTS, min_shared_words=3, min_share=0.25) == []
    assert find_told_event_ids(reply, _ACCOUNTS, min_shared_words=2, min_share=0.25) == [_WAR_ID]


def test_three_shared_words_of_a_long_account_fall_short_of_the_share_setting() -> None:
    """Three shared words of an 18-word account match at a share of 0.1 and not at 0.25."""
    accounts = {_RAID_ID: _RAID_ACCOUNT}
    reply = "Brigands ambushed caravans, nothing more."

    assert find_told_event_ids(reply, accounts, min_shared_words=3, min_share=0.25) == []
    assert find_told_event_ids(reply, accounts, min_shared_words=3, min_share=0.1) == [_RAID_ID]


@pytest.mark.asyncio
async def test_recorder_writes_the_npcs_own_account_and_distortion_level() -> None:
    """A telling is written with the player as receiver, the NPC as source and the NPC's account unchanged."""
    account = "Word reached me the northmen have poured through the pass, thousands dead."
    recorder, repo = _recorder(
        [_row(_WAR_ID, _WAR_ACCOUNT, account, 70), _row(_FEAST_ID, _FEAST_ACCOUNT, None, 0)]
    )

    told = await recorder.record(
        npc_id="old_henryk", player_id="player_demo",
        reply="Word is the northmen have poured through the pass, thousands dead.", tick_id=7,
    )

    (write,) = _written(repo)
    assert told == [_WAR_ID]
    assert write["receiver_id"] == "player_demo"
    assert write["source_character_id"] == "old_henryk"
    assert write["event_id"] == _WAR_ID
    assert write["distorted_summary"] == account
    assert write["distortion_level"] == 70
    assert write["tick_id"] == 7


@pytest.mark.asyncio
async def test_recorder_uses_the_event_summary_when_the_npc_has_no_distorted_account() -> None:
    """With no distorted_summary the event's own summary is the account written."""
    recorder, repo = _recorder([_row(_WAR_ID, _WAR_ACCOUNT, None, 0)])

    await recorder.record(
        npc_id="captain_sorn", player_id="player_demo",
        reply="The northern armies crossed the border, I saw it.", tick_id=3,
    )

    (write,) = _written(repo)
    assert write["event_id"] == _WAR_ID
    assert write["distorted_summary"] == _WAR_ACCOUNT
    assert write["distortion_level"] == 0


@pytest.mark.asyncio
async def test_recorder_writes_nothing_for_small_talk() -> None:
    """Small talk leaves no write behind."""
    recorder, repo = _recorder(
        [_row(_WAR_ID, _WAR_ACCOUNT, None, 0), _row(_FEAST_ID, _FEAST_ACCOUNT, None, 0)]
    )

    told = await recorder.record(
        npc_id="mira_innkeeper", player_id="player_demo", reply=_SMALL_TALK, tick_id=4
    )

    assert told == []
    assert _written(repo) == []


@pytest.mark.asyncio
async def test_recorder_writes_only_the_event_the_reply_is_about() -> None:
    """A reply about the harvest writes the harvest event and not the war one the NPC also knows."""
    recorder, repo = _recorder(
        [_row(_WAR_ID, _WAR_ACCOUNT, None, 0), _row(_FEAST_ID, _FEAST_ACCOUNT, None, 10)]
    )

    await recorder.record(
        npc_id="mira_innkeeper", player_id="player_demo",
        reply="The harvest festival was cancelled, the drought ruined the orchard.", tick_id=5,
    )

    assert [w["event_id"] for w in _written(repo)] == [_FEAST_ID]


@pytest.mark.asyncio
async def test_failed_write_is_logged_and_does_not_raise(caplog: pytest.LogCaptureFixture) -> None:
    """When the graph write fails the call returns normally and a warning or error is logged."""
    recorder, repo = _recorder(
        [_row(_WAR_ID, _WAR_ACCOUNT, None, 0)], write_error=RuntimeError("neo4j unavailable"),
    )

    with caplog.at_level(logging.WARNING):
        await recorder.record(
            npc_id="captain_sorn", player_id="player_demo",
            reply="The northern armies crossed the border, I saw it.", tick_id=3,
        )

    repo.write_batch_knowledge_propagation.assert_awaited_once()
    assert [r for r in caplog.records if r.levelno >= logging.WARNING]
