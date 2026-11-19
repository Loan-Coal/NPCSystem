"""
Module: memory_engine
Layer: engines
Purpose: Rules-based engine for forming memories from high-arousal moments, commitment
    events, and running daily vividness decay (EXP-212, EXP-214).
Does NOT: query or persist state directly — all I/O is delegated to a Neo4jMemoryRepository.
Dependencies: graph.repositories.memory_repository, world.time_utils
Dependencies injected: Neo4jMemoryRepository (via __init__; DEC-122 / SEV-24 — no session).
Used by: engines.dialogue.dialogue_handler, api.routes.clock,
         engines.quest.quest_lifecycle_engine
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from npc_engine.world.time_utils import TimePoint

if TYPE_CHECKING:
    from npc_engine.graph.repositories.memory_repository import Neo4jMemoryRepository

# ---------------------------------------------------------------------------
# Memory kind constants (DEC-100 — values must match memory.yaml schema).
# ---------------------------------------------------------------------------

MEMORY_KIND_COMMITMENT: str = "commitment"

# ---------------------------------------------------------------------------
# Arousal / semantic formation thresholds
# ---------------------------------------------------------------------------

_HIGH_AROUSAL_THRESHOLD = 70
_HIGH_AROUSAL_VIVIDNESS = 80
_COMMITMENT_VIVIDNESS = 100
_COMMITMENT_EMOTIONAL_CHARGE = 50
_DECAY_BASE_RATE = 5
_DECAY_CHARGE_DIVISOR = 20


class MemoryEngine:
    """Rules-based engine for memory formation and vividness decay.

    Memory formation triggers when NPC arousal exceeds the high-arousal
    threshold after a dialogue exchange. Vividness decay runs once per
    day advance, reducing all memory vividness by a fixed amount.

    Persistence is delegated to an injected Neo4jMemoryRepository; the engine holds
    no Neo4j session (DEC-122 / SEV-24).
    """

    def __init__(self, memory_repo: Neo4jMemoryRepository) -> None:
        """Initialise with the memory repository.

        Args:
            memory_repo: Neo4jMemoryRepository implementing create_memory + the two decays.
        """
        self._repo: Neo4jMemoryRepository = memory_repo

    async def create_from_arousal(
        self,
        *,
        character_id: str,
        arousal: int,
        content: str,
        game_time: TimePoint,
        player_id: str | None = None,
    ) -> str | None:
        """Create a memory if arousal exceeds the high-arousal threshold.

        When ``player_id`` is supplied the memory is tagged with
        ``subject_player_id`` so it can be retrieved via player-scoped
        queries (EXP-211).

        Args:
            character_id: ID of the NPC who formed the memory.
            arousal: Current arousal level (0–100).
            content: Description of the memorable moment.
            game_time: Game-time snapshot at moment of formation.
            player_id: Optional player whose interaction triggered this
                memory.  Stored as ``subject_player_id`` on the node.

        Returns:
            Memory ID string if a memory was created, else None.
        """
        if arousal <= _HIGH_AROUSAL_THRESHOLD:
            return None
        return await self._repo.create_memory(
            character_id=character_id,
            content=content,
            vividness=_HIGH_AROUSAL_VIVIDNESS,
            emotional_charge=min(100, arousal - 50),
            game_time=game_time,
            subject_player_id=player_id,
        )

    async def create_from_commitment(
        self,
        *,
        character_id: str,
        content: str,
        game_time: TimePoint,
        player_id: str | None = None,
    ) -> str:
        """Create a commitment memory for a promise made between NPC and player.

        Commitment memories are always formed at maximum vividness and tagged with
        ``kind=MEMORY_KIND_COMMITMENT`` so they can be recalled distinctly from
        arousal-formed episodic memories.  They are never gated by an arousal
        threshold — any quiet promise is remembered.

        Args:
            character_id: ID of the NPC who witnessed / made the commitment.
            content: Description of the promise or agreement.
            game_time: Game-time snapshot at moment of formation.
            player_id: Optional player whose commitment this records.  Stored as
                ``subject_player_id`` so the memory can be retrieved via
                player-scoped queries (EXP-211).

        Returns:
            Memory ID string of the newly created node.
        """
        return await self._repo.create_memory(
            character_id=character_id,
            content=content,
            vividness=_COMMITMENT_VIVIDNESS,
            emotional_charge=_COMMITMENT_EMOTIONAL_CHARGE,
            game_time=game_time,
            subject_player_id=player_id,
            kind=MEMORY_KIND_COMMITMENT,
        )

    async def decay_vividness(self) -> int:
        """Reduce all memory vividness by the default daily decay amount.

        Returns:
            Number of Memory nodes updated.
        """
        return await self._repo.decay_all_vividness()

    async def decay_vividness_weighted(self) -> int:
        """Reduce memory vividness using a charge-weighted rate.

        High emotional_charge memories decay slower; trivial memories decay faster.
        Uses _DECAY_BASE_RATE and _DECAY_CHARGE_DIVISOR module constants.

        Returns:
            Number of Memory nodes whose vividness was reduced.
        """
        return await self._repo.decay_all_vividness_weighted(
            base_decay=_DECAY_BASE_RATE,
            charge_divisor=_DECAY_CHARGE_DIVISOR,
        )
