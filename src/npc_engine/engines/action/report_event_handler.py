"""
Layer: engines
Purpose: Handler for the report_event action: builds the event and hands it to the repository.
Does NOT: open sessions or write Cypher; the repository does.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from uuid import UUID

from npc_engine.engines.action.models import ActionResult, ReportEventAction
from npc_engine.engines.ports.clock_port import ClockPort
from npc_engine.graph.repositories.reported_event_repository import Neo4jReportedEventRepository
from npc_engine.services.moderation import InputModerationService
from npc_engine.type_registry.registry import TypeRegistry
from npc_engine.type_registry.node_validator import validate_node_write

_LINE_BREAKS = re.compile(r"\r\n|[\r\n]")


class ReportEventHandler:
    """Handler for the report_event action."""

    def __init__(
        self,
        repository: Neo4jReportedEventRepository,
        clock: ClockPort,
        registry: TypeRegistry,
        moderation: InputModerationService,
    ) -> None:
        """Store collaborators."""
        self._repository = repository
        self._clock = clock
        self._registry = registry
        self._moderation = moderation

    async def handle(
        self, action_id: UUID, player_id: str, action: ReportEventAction
    ) -> ActionResult:
        """Moderate the summary, build the event and store it."""
        summary = _LINE_BREAKS.sub(" ", action.summary)
        self._moderation.check(summary, player_id)
        tick = self._clock.current_tick
        now = datetime.now(timezone.utc).isoformat()
        props = validate_node_write(
            self._registry,
            "event",
            {
                "id": f"action:{action_id}",
                "src_character_id": player_id,
                "summary": summary,
                "severity": action.severity,
                "location_id": action.location_id,
                "event_type": action.event_type,
                "tick_id": tick,
                "occurred_at": now,
                "last_graph_updated_at": now,
                "is_public": True,
                "is_canonical": False,
                "producer": "action",
                "origin_engine": "action",
            },
        )
        event = self._registry.node_models["event"](**props)
        event_id = await self._repository.report_event(
            event=event, player_id=player_id, witness_ids=action.witness_ids, tick_id=tick
        )
        return ActionResult(action_id=action_id, type="report_event", event_id=event_id)


