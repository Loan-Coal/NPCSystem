"""
Layer: engines
Purpose: Structural Protocols for the quest graph domain — lifecycle state machine,
         offer flow, and chain resolution. Engines import these ports
         and hold no Neo4j session; the adapter (graph/repositories/quest_repository.py)
         owns session-per-call and atomic run_in_tx operations.
Does NOT: open sessions, run Cypher, or contain engine logic.
"""

from __future__ import annotations

from typing import Protocol, Any

from npc_engine.world.world_state import WorldState


# ---------------------------------------------------------------------------
# Shared mixin protocols — single declaration for methods used by ≥2 siblings.
# Inheriting from a mixin is the canonical fix for redeclared-method drift.
# ---------------------------------------------------------------------------

class _QuestStateMixin(Protocol):
    """get_quest_state used by QuestLifecycleGraphPort."""

    async def get_quest_state(self, *, quest_id: str, player_id: str) -> dict[str, Any] | None:
        """Return the persisted QuestState dict[str, Any] or None if absent."""
        ...


class _QuestNodeStatusMixin(Protocol):
    """update_quest_node_status used by QuestLifecycleGraphPort and QuestOfferGraphPort."""

    async def update_quest_node_status(self, *, quest_id: str, status: str) -> None:
        """Update the Quest node's status field."""
        ...


class _QuestEventMixin(Protocol):
    """emit_lifecycle_event used by QuestLifecycleGraphPort."""

    async def emit_lifecycle_event(self, *, event_node: dict[str, Any]) -> None:
        """Atomically write one quest lifecycle event node."""
        ...


class _QuestReadMixin(Protocol):
    """get_quest used by QuestOfferGraphPort and QuestChainGraphPort."""

    async def get_quest(self, *, quest_id: str) -> dict[str, Any] | None:
        """Return the Quest node dict[str, Any] or None."""
        ...


# ---------------------------------------------------------------------------
# Public protocols — inherit shared mixins; declare only role-specific methods.
# ---------------------------------------------------------------------------

class QuestLifecycleGraphPort(
    _QuestStateMixin, _QuestReadMixin, _QuestEventMixin, _QuestNodeStatusMixin, Protocol
):
    """Read quest state, atomically persist state+event, and update node status."""

    async def persist_state_and_event(
        self,
        *,
        quest_id: str,
        player_id: str,
        state_payload: dict[str, Any],
        event_node: dict[str, Any],
    ) -> dict[str, Any]:
        """Atomically upsert quest state and emit a lifecycle event; return stored state."""
        ...

    async def get_world_state(self, *, world_id: str = "world") -> WorldState:
        """Return the singleton WorldState (used for commitment-memory TimePoint)."""
        ...

    async def is_quest_locked(self, *, quest_id: str, player_id: str) -> bool:
        """Return True when the quest is gated by UNLOCKS edges the player has not satisfied."""
        ...


class QuestOfferGraphPort(_QuestReadMixin, _QuestNodeStatusMixin, Protocol):
    """Quest node reads, status updates, and atomic offer creation."""

    async def offer_quest_atomic(
        self,
        *,
        quest_id: str,
        player_id: str,
        state_payload: dict[str, Any],
        event_node: dict[str, Any],
    ) -> dict[str, Any]:
        """Atomically create-if-absent QuestState and emit offered event; return stored state."""
        ...


class QuestChainGraphPort(_QuestStateMixin, _QuestReadMixin, Protocol):
    """Quest chain reads — UNLOCKS edges and Quest node lookup for chain resolution."""

    async def get_unlocked_quests(self, *, quest_id: str, outcome: str) -> list[str]:
        """Return IDs of quests unlocked by quest_id at the given outcome."""
        ...

    async def get_choice_unlocked_quest(
        self, *, quest_id: str, choice_id: str
    ) -> str | None:
        """Return the quest ID unlocked by a specific player choice, or None."""
        ...
