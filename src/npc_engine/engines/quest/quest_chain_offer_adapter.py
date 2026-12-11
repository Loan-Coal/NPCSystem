"""
Layer: engines
Purpose: Adapts QuestOfferService to the minimal QuestOfferServiceProtocol required
         by QuestChainResolver — resolves quest metadata from the graph and synthesises
         a system-level QuestTransitionMeta for chain-triggered offers.

Does NOT: call LLMs, implement state machine transitions, or hold a Neo4j session (DEC-122).
"""

from __future__ import annotations

import logging
import uuid
from typing import Any, TYPE_CHECKING

from npc_engine.engines.quest.models import QuestRewardCurrency, QuestTransitionMeta
from npc_engine.engines.quest.quest_definition import parse_quest_definition
from npc_engine.engines.quest.quest_offer_service import QuestOfferService
from npc_engine.utils.errors import QuestTransitionError

if TYPE_CHECKING:
    from npc_engine.engines.ports.quest_port import QuestChainGraphPort

_logger = logging.getLogger(__name__)

_CHAIN_ACTOR_ID = "chain_resolver"
_CHAIN_REASON = "quest_chain_unlock"
_CHAIN_NAMESPACE = uuid.UUID("a1b2c3d4-e5f6-7890-abcd-ef1234567890")


def _make_chain_meta(quest_id: str, player_id: str) -> QuestTransitionMeta:
    idempotency_key = f"chain:{quest_id}:{player_id}"
    return QuestTransitionMeta(
        request_id=str(uuid.uuid5(_CHAIN_NAMESPACE, idempotency_key)),
        actor_id=_CHAIN_ACTOR_ID,
        reason=_CHAIN_REASON,
        idempotency_key=idempotency_key,
        idempotency_request_hash=str(uuid.uuid5(_CHAIN_NAMESPACE, idempotency_key)),
    )


class QuestChainOfferAdapter:
    """Bridges QuestOfferService to the minimal QuestOfferServiceProtocol.

    On ``offer_quest(next_quest_id, player_id)``:
    1. Fetches the Quest node via ``chain_repo.get_quest`` and returns any existing player state.
    2. Parses the node's definition; with none, logs a warning and returns None.
    3. Calls ``offer_service.offer_quest`` with the definition's fields and a deterministic
       system QuestTransitionMeta.

    Attributes:
        _offer_service: Injected QuestOfferService.
        _chain_repo: Injected QuestChainGraphPort for quest node reads.
    """

    def __init__(
        self,
        offer_service: QuestOfferService,
        chain_repo: QuestChainGraphPort,
    ) -> None:
        """Initialise the adapter.

        Args:
            offer_service: QuestOfferService singleton (injected by composition root).
            chain_repo: QuestChainGraphPort — provides get_quest() for title resolution.
        """
        self._offer_service = offer_service
        self._chain_repo = chain_repo

    async def offer_quest(
        self,
        *,
        next_quest_id: str,
        player_id: str,
    ) -> dict[str, Any] | None:
        """Offer a chain-unlocked quest to a player from its stored definition.

        Args:
            next_quest_id: ID of the quest to offer.
            player_id: Player character ID.

        Returns:
            The player's existing state if one exists, the new offered state, or None
            when the quest has no definition.

        Raises:
            QuestTransitionError: If the Quest node does not exist.
        """
        quest_node = await self._chain_repo.get_quest(quest_id=next_quest_id)
        if quest_node is None:
            raise QuestTransitionError(
                code="QUEST_NOT_FOUND",
                detail=f"Chain-unlock target not found: quest_id={next_quest_id}",
            )
        existing = await self._chain_repo.get_quest_state(
            quest_id=next_quest_id, player_id=player_id
        )
        if existing is not None:
            return existing
        definition = parse_quest_definition(quest_node.get("definition"))
        if definition is None:
            _logger.warning(
                "quest_chain_offer_skipped_no_definition quest_id=%s player_id=%s",
                next_quest_id,
                player_id,
            )
            return None
        return await self._offer_service.offer_quest(
            quest_id=next_quest_id,
            player_id=player_id,
            title=definition.title,
            objectives=list(definition.objectives),
            item_rewards=list(definition.item_rewards),
            currency_reward=(
                QuestRewardCurrency(amount=definition.currency_reward)
                if definition.currency_reward is not None
                else None
            ),
            meta=_make_chain_meta(quest_id=next_quest_id, player_id=player_id),
            reward_source_id=definition.reward_source_id,
            choices=list(definition.choices),
            deliver_to_id=definition.deliver_to_id,
        )
