"""
Layer: engines
Purpose: Resolves quest chain transitions — after a quest reaches a terminal outcome,
    offers the UNLOCKS successors plus the stored choice's successor (offer_next).

Does NOT: call the LLM, generate quests, or modify graph state directly.
    Does NOT: hold a Neo4j session (DEC-122 / SEV-24).
"""

from __future__ import annotations

from typing import Any, TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from npc_engine.engines.ports.quest_port import QuestChainGraphPort



class QuestOfferServiceProtocol(Protocol):
    """Minimal offer-service interface required by QuestChainResolver.

    Implementors must provide ``offer_quest`` with the simplified chain-offer
    signature. The full ``QuestOfferService`` is wrapped by a thin adapter in
    the composition root; for unit tests a mock suffices.
    """

    async def offer_quest(
        self,
        *,
        next_quest_id: str,
        player_id: str,
    ) -> dict[str, Any] | None:
        """Offer a quest to a player identified only by IDs.

        Args:
            next_quest_id: Quest node ID to offer.
            player_id: Player character ID.

        Returns:
            The player's quest state payload, or None when the quest has no definition.
        """
        ...


class QuestChainResolver:
    """Resolves UNLOCKS chains after a quest reaches a terminal outcome.

    Attributes:
        _offer_service: Injected offer-service adapter (QuestOfferServiceProtocol).
        _chain_repo: Graph port for chain reads (QuestChainGraphPort).
    """

    def __init__(
        self,
        offer_service: QuestOfferServiceProtocol,
        chain_repo: QuestChainGraphPort,
    ) -> None:
        """Initialise the resolver with an injected offer-service and chain repo.

        Args:
            offer_service: Adapter implementing QuestOfferServiceProtocol.
                Injected by the composition root; never instantiated internally.
            chain_repo: QuestChainGraphPort — graph port for UNLOCKS queries.
        """
        self._offer_service = offer_service
        self._chain_repo = chain_repo

    async def offer_next(
        self,
        *,
        quest_id: str,
        player_id: str,
        choice_id: str | None,
    ) -> list[str]:
        """Offer the complete-edge successors plus the stored choice's successor."""
        ids: list[str] = await self._chain_repo.get_unlocked_quests(quest_id=quest_id, outcome="complete")
        if choice_id is not None:
            chosen = await self._chain_repo.get_choice_unlocked_quest(quest_id=quest_id, choice_id=choice_id)
            if chosen is not None:
                ids = [*ids, chosen]
        offered: list[str] = []
        for next_quest_id in ids:
            if await self._offer_service.offer_quest(next_quest_id=next_quest_id, player_id=player_id) is not None:
                offered.append(next_quest_id)
        return offered
