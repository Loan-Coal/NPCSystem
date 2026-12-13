"""
Layer: engines
Purpose: Detects which events an NPC's reply retold to the player and records them as HEARD_ACCOUNT.
Does NOT: call an LLM; distort the NPC's account.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from npc_engine.graph.repositories.dialogue_repository import Neo4jDialogueRepository

_logger = logging.getLogger(__name__)

_WORD = re.compile(r"[a-z]{4,}")
_STOPWORDS = frozenset(
    "about after again also because been before being both could does doing done down each even ever every "
    "from have having here into just like made make many more most much must only other over said same some "
    "such than that their them then there these they this those through very want well were what when where "
    "which while will with would your".split()
)


def _content_words(text: str) -> frozenset[str]:
    """Return the lower-case words of 4+ letters in ``text``, minus stopwords."""
    return frozenset(_WORD.findall(text.lower())) - _STOPWORDS


def find_told_event_ids(
    reply: str,
    accounts: Mapping[str, str],
    *,
    min_shared_words: int,
    min_share: float,
) -> list[str]:
    """Return the ids of events whose account the reply retells."""
    reply_words = _content_words(reply)
    told: list[str] = []
    for event_id, account in accounts.items():
        account_words = _content_words(account)
        shared = len(account_words & reply_words)
        if shared >= min_shared_words and shared > 0 and shared >= min_share * len(account_words):
            told.append(event_id)
    return told


class ToldEventRecorder:
    """Writes what an NPC told the player to the graph; never raises."""

    def __init__(
        self,
        repo: Neo4jDialogueRepository,
        *,
        min_shared_words: int,
        min_share: float,
    ) -> None:
        """Store the repository and the two matching thresholds."""
        self._repo = repo
        self._min_shared_words = min_shared_words
        self._min_share = min_share

    async def record(self, *, npc_id: str, player_id: str, reply: str, tick_id: int) -> list[str]:
        """Record every event the reply retold; return their ids."""
        try:
            return await self._record(npc_id=npc_id, player_id=player_id, reply=reply, tick_id=tick_id)
        except Exception:
            _logger.warning("told_event_record_failed", extra={"npc_id": npc_id, "player_id": player_id}, exc_info=True)
            return []

    async def _record(self, *, npc_id: str, player_id: str, reply: str, tick_id: int) -> list[str]:
        """Match the reply against the NPC's accounts and write one HEARD_ACCOUNT per match."""
        rows = {row["event"]["id"]: row for row in await self._repo.get_events_for_npc(npc_id)}
        accounts = {
            event_id: row["distorted_summary"] or row["event"].get("summary") or ""
            for event_id, row in rows.items()
        }
        told = find_told_event_ids(
            reply, accounts, min_shared_words=self._min_shared_words, min_share=self._min_share
        )
        if not told:
            return []
        await self._repo.write_batch_knowledge_propagation([
            {
                "receiver_id": player_id,
                "event_id": event_id,
                "knowledge_state": "rumor",
                "distortion_type": None,
                "distortion_level": rows[event_id].get("distortion_level") or 0,
                "distorted_summary": accounts[event_id],
                "tick_id": tick_id,
                "source_character_id": npc_id,
            }
            for event_id in told
        ])
        return told
