"""
Layer: engines
Purpose: Quest lifecycle state machine — orchestrates accept, objective-progress, and
    completion transitions for per-player quest state.

Does NOT: handle quest offer flow (see quest_offer_service.QuestOfferService).
          Does NOT: apply rewards (see quest_completion_service.QuestCompletionService).
          Does NOT: hold a Neo4j session (DEC-122 / SEV-24).

300-LINE WAIVER: one cohesive state machine; the offer and reward concerns are
already extracted (QuestOfferService / QuestCompletionService). Further splitting the
transition methods separates behaviour from shared state. See DEC-140.
"""

from __future__ import annotations

import logging
from typing import Any

from npc_engine.config import Settings
from npc_engine.engines.memory.memory_engine import MemoryEngine
from npc_engine.engines.ports.clock_port import ClockPort
from npc_engine.engines.ports.quest_port import QuestLifecycleGraphPort
from npc_engine.engines.quest.models import (
    QuestStateRecord,
    QuestStatus,
    QuestTransitionMeta,
)
from npc_engine.engines.quest.quest_engine_helpers import (
    build_lifecycle_event,
)
from npc_engine.engines.quest.quest_definition import (
    QuestDefinition,
    parse_quest_definition,
    state_from_definition,
)
from npc_engine.type_registry.contracts import TypeRegistry
from npc_engine.utils.errors import QuestTransitionError
from npc_engine.world.time_utils import TimePoint

_logger = logging.getLogger(__name__)


class QuestLifecycleEngine:
    """Quest lifecycle state machine — accept, objective progress, and completion transitions."""

    def __init__(
        self,
        settings: Settings,
        registry: TypeRegistry | None = None,
        memory_engine: MemoryEngine | None = None,
        quest_repo: QuestLifecycleGraphPort | None = None,
        clock: ClockPort | None = None,
    ) -> None:
        """Initialise the quest lifecycle engine.

        Args:
            settings: Application settings.
            registry: Type registry providing event node model; required.
            memory_engine: Optional injected MemoryEngine for commitment memory on accept.
            quest_repo: Graph port for quest state reads/writes (DEC-122 / SEV-24); required.
            clock: Read-only game clock stamping lifecycle events (ISSUE-165); required.

        Raises:
            ValueError: If registry, quest_repo, or clock is None.
        """
        self._settings = settings
        if registry is None:
            raise ValueError("QuestLifecycleEngine requires a TypeRegistry injected via __init__")
        if quest_repo is None:
            raise ValueError("QuestLifecycleEngine requires a QuestLifecycleGraphPort injected via __init__")
        if clock is None:
            raise ValueError("QuestLifecycleEngine requires a ClockPort injected via __init__")
        self._registry = registry
        self._clock = clock
        self._memory_engine = memory_engine
        self._quest_repo = quest_repo

    async def _form_commitment_memory(
        self,
        *,
        quest_id: str,
        player_id: str,
        quest_title: str,
    ) -> None:
        """Form a commitment memory on quest accept (EXP-214). Best-effort — skips on error."""
        if self._memory_engine is None:
            return
        try:
            world_state = await self._quest_repo.get_world_state()
            game_time = TimePoint(
                year=world_state.year,
                season=world_state.season,
                day=world_state.day,
                time_of_day=world_state.time_of_day,
            )
        except Exception:
            _logger.warning(
                "commitment_memory_skipped_no_world_state quest_id=%s player_id=%s",
                quest_id,
                player_id,
            )
            return
        content = f"Player accepted quest '{quest_title}' (id={quest_id})"
        await self._memory_engine.create_from_commitment(
            character_id=player_id,
            content=content,
            game_time=game_time,
            player_id=player_id,
        )

    async def _emit_lifecycle_event(
        self,
        *,
        quest_id: str,
        player_id: str,
        event_type: str,
        summary: str,
        meta: QuestTransitionMeta,
    ) -> None:
        event = build_lifecycle_event(
            registry=self._registry,
            quest_id=quest_id,
            player_id=player_id,
            event_type=event_type,
            summary=summary,
            meta=meta,
            tick_id=self._clock.current_tick,
        )
        await self._quest_repo.emit_lifecycle_event(event_node=event)

    async def _persist_state_and_event(
        self,
        *,
        quest_id: str,
        player_id: str,
        state_payload: dict[str, Any],
        event_type: str,
        summary: str,
        meta: QuestTransitionMeta,
    ) -> dict[str, Any]:
        event = build_lifecycle_event(
            registry=self._registry,
            quest_id=quest_id,
            player_id=player_id,
            event_type=event_type,
            summary=summary,
            meta=meta,
            tick_id=self._clock.current_tick,
        )
        return await self._quest_repo.persist_state_and_event(
            quest_id=quest_id,
            player_id=player_id,
            state_payload=state_payload,
            event_node=event,
        )

    async def accept_quest(
        self,
        *,
        quest_id: str,
        player_id: str,
        meta: QuestTransitionMeta,
    ) -> dict[str, Any]:
        """Accept a quest currently in offered state.

        Args:
            quest_id: Quest identifier.
            player_id: Player identifier.
            meta: Transition metadata for provenance and idempotency fields.

        Returns:
            Persisted quest state payload dict[str, Any] with status ``"accepted"``.

        Raises:
            QuestTransitionError: QUEST_NOT_FOUND, QUEST_HAS_NO_DEFINITION or QUEST_LOCKED when
                there is no stored state; QUEST_TRANSITION_INVALID if not offered or accepted.
        """
        payload = await self._quest_repo.get_quest_state(quest_id=quest_id, player_id=player_id)
        if payload is None:
            state = await self._state_from_unlocked_definition(quest_id=quest_id, player_id=player_id)
        else:
            state = QuestStateRecord.model_validate(payload)
            if state.status == QuestStatus.ACCEPTED:
                await self._emit_lifecycle_event(
                    quest_id=quest_id,
                    player_id=player_id,
                    event_type="quest_accepted",
                    summary=f"Quest accepted: {state.title}",
                    meta=meta,
                )
                return state.model_dump(mode="python")
            if state.status != QuestStatus.OFFERED:
                raise QuestTransitionError(
                    code="QUEST_TRANSITION_INVALID",
                    detail=f"Quest cannot be accepted from status={state.status}",
                )
            if not state.objectives:
                definition = await self._require_definition(quest_id=quest_id)
                state = state_from_definition(
                    quest_id=quest_id,
                    player_id=player_id,
                    definition=definition,
                    status=QuestStatus.OFFERED,
                )

        next_state = state.model_copy(
            update={"status": QuestStatus.ACCEPTED, "accepted_at_tick": self._clock.current_tick}
        )
        stored = await self._persist_state_and_event(
            quest_id=quest_id,
            player_id=player_id,
            state_payload=next_state.model_dump(mode="python"),
            event_type="quest_accepted",
            summary=f"Quest accepted: {next_state.title}",
            meta=meta,
        )
        await self._quest_repo.update_quest_node_status(quest_id=quest_id, status=QuestStatus.ACCEPTED)
        await self._form_commitment_memory(
            quest_id=quest_id,
            player_id=player_id,
            quest_title=next_state.title,
        )
        return stored

    async def _require_definition(self, *, quest_id: str) -> QuestDefinition:
        """Read the Quest node and return its definition; raise if node or definition is absent."""
        node = await self._quest_repo.get_quest(quest_id=quest_id)
        if node is None:
            raise QuestTransitionError(
                code="QUEST_NOT_FOUND",
                detail=f"Quest not found: quest_id={quest_id}",
            )
        definition = parse_quest_definition(node.get("definition"))
        if definition is None:
            raise QuestTransitionError(
                code="QUEST_HAS_NO_DEFINITION",
                detail=f"Quest has no definition: quest_id={quest_id}",
            )
        return definition

    async def _state_from_unlocked_definition(
        self, *, quest_id: str, player_id: str
    ) -> QuestStateRecord:
        definition = await self._require_definition(quest_id=quest_id)
        if await self._quest_repo.is_quest_locked(quest_id=quest_id, player_id=player_id):
            raise QuestTransitionError(
                code="QUEST_LOCKED",
                detail=f"Quest is locked: quest_id={quest_id}, player_id={player_id}",
            )
        return state_from_definition(
            quest_id=quest_id,
            player_id=player_id,
            definition=definition,
            status=QuestStatus.OFFERED,
        )
