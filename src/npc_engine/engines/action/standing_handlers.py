"""
Layer: engines
Purpose: Handlers for the change_relationship and change_reputation actions.
Does NOT: open sessions or write Cypher; the repository does.
"""

from __future__ import annotations

from uuid import UUID

from npc_engine.engines.action.models import (
    ActionResult,
    ChangeRelationshipAction,
    ChangeReputationAction,
    RelationshipDelta,
)
from npc_engine.engines.ports.clock_port import ClockPort
from npc_engine.graph.repositories.player_action_repository import Neo4jPlayerActionRepository


class ChangeRelationshipHandler:
    """Handler for the change_relationship action."""

    def __init__(self, repository: Neo4jPlayerActionRepository, clock: ClockPort) -> None:
        """Store collaborators."""
        self._repository = repository
        self._clock = clock

    async def handle(
        self, action_id: UUID, player_id: str, action: ChangeRelationshipAction
    ) -> ActionResult:
        """Apply the three deltas to the NPC-to-player edge at the current tick."""
        values = await self._repository.change_relationship(
            player_id=player_id,
            npc_id=action.npc_id,
            deltas={"trust": action.trust, "fear": action.fear, "affection": action.affection},
            cause_id=f"action:{action_id}",
            tick_id=self._clock.current_tick,
        )
        return ActionResult(
            action_id=action_id,
            type="change_relationship",
            relationship=RelationshipDelta(**values),
        )


class ChangeReputationHandler:
    """Handler for the change_reputation action."""

    def __init__(self, repository: Neo4jPlayerActionRepository) -> None:
        """Store the repository."""
        self._repository = repository

    async def handle(
        self, action_id: UUID, player_id: str, action: ChangeReputationAction
    ) -> ActionResult:
        """Adjust the player's standing with the faction."""
        standing = await self._repository.change_reputation(
            player_id=player_id, faction_id=action.faction_id, delta=action.delta
        )
        return ActionResult(action_id=action_id, type="change_reputation", standing=standing)
