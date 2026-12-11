"""
Layer: engines
Purpose: Handler for the ``move`` action: relocates the player and stamps the current tick.
Does NOT: open sessions or write Cypher; the repository does.
"""

from __future__ import annotations

from uuid import UUID

from npc_engine.engines.action.models import ActionResult, MoveAction
from npc_engine.engines.ports.clock_port import ClockPort
from npc_engine.graph.repositories.player_action_repository import Neo4jPlayerActionRepository


class MoveHandler:
    """Handler for the move action."""

    def __init__(self, repository: Neo4jPlayerActionRepository, clock: ClockPort) -> None:
        """Store collaborators."""
        self._repository = repository
        self._clock = clock

    async def handle(self, action_id: UUID, player_id: str, action: MoveAction) -> ActionResult:
        """Move the player to ``action.location_id`` at the current tick."""
        await self._repository.move_player(
            player_id=player_id,
            location_id=action.location_id,
            tick_id=self._clock.current_tick,
        )
        return ActionResult(action_id=action_id, type="move")
