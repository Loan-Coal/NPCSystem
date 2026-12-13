"""
dialogue_handler.py - Orchestrates context, prompting, parsing, mutation, and emotion update.
Layer: engines
Purpose: Per-request dialogue orchestrator; delegates all graph I/O to injected ports.

Does NOT: implement HTTP transport concerns; hold AsyncSession; open Neo4j sessions.


300-LINE WAIVER: This file is the central orchestrator for the dialogue turn pipeline.
A split would be artificial — all methods belong to a single handler class. The file
was already 312 lines before EXP-53 added 27 lines (DI wiring + guarded call block).
Splitting DialogueHandler across files would harm cohesion with no meaningful gain.
Ref: DECISIONS.md (DEC-072 OCP note).
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

from pydantic import ValidationError

from npc_engine.engines.dialogue.dialogue_models import DialogueRequest, DialogueResponse
from npc_engine.config import Settings
from npc_engine.engines.dialogue.action_resolver import resolve_action
from npc_engine.engines.dialogue.bargaining import SaleTerms, update_bargain
from npc_engine.engines.dialogue.llm_client import DialogueLLMClient
from npc_engine.engines.dialogue.prompt_builder import build_dialogue_prompt, build_system_prompt
from npc_engine.engines.dialogue.response_parser import parse_dialogue_response
from npc_engine.engines.dialogue.session_store import SessionStore
from npc_engine.engines.dialogue.told_events import ToldEventRecorder
from npc_engine.engines.emotion.emotion_updater import EmotionUpdater
from npc_engine.engines.emotion.emotion_state import EmotionState
from npc_engine.engines.llm.protocols import LLMClientProtocol
from npc_engine.engines.llm_config_models import EngineModelConfig
from npc_engine.engines.ports.clock_port import ClockPort
from npc_engine.engines.routine.routine_engine import HOME_LOCATION
from npc_engine.utils.errors import LLMOutputError, LLMTimeoutError
from npc_engine.graph.repositories.dialogue_repository import Neo4jDialogueRepository
from npc_engine.retrieval.dialogue_context.dialogue_context_adapter import Neo4jDialogueContextAdapter
from npc_engine.engines.relationship.phase_transition_applier import apply_phase_transition
from npc_engine.engines.tts.protocols import TTSClientProtocol
from npc_engine.engines.tts.voice_modulator import modulate as modulate_voice
from npc_engine.engines.tts.voice_params import VoiceParams
from npc_engine.retrieval.context.context_receipt import ContextReceipt
from npc_engine.schema.context_config_models import LLMConfig
from npc_engine.utils.metrics import increment_metric
from npc_engine.engines.knowledge_learning.knowledge_extraction_engine import (
    KnowledgeExtractionEngine,
)
from npc_engine.config import ContentRating
from npc_engine.services.moderation import InputModerationService, OutputModerationService
from npc_engine.world.time_utils import TimePoint
from npc_engine.world.world_state import WorldState
from npc_engine.engines.dialogue.negotiation_context import inject_active_negotiation

if TYPE_CHECKING:
    from collections.abc import Mapping

    from npc_engine.engines.dialogue.system_state_context import SystemStateContext
    from npc_engine.engines.interaction.negotiation_store import NegotiationStore
    from npc_engine.engines.memory.memory_engine import MemoryEngine
    from npc_engine.graph.repositories.relation_phase_write_repository import Neo4jRelationPhaseWriteRepository
    from npc_engine.engines.ports.relation_read_port import RelationReadPort


_logger = logging.getLogger(__name__)

LLM_VALIDATION_FAILURES_METRIC = "llm_validation_failures_total"
TTS_FAILURES_METRIC = "tts_failures_total"
HIGH_AROUSAL_THRESHOLD = 70
LOW_VALENCE_THRESHOLD = -60
# Game ticks (not seconds) a withdrawn NPC stays at "home" after a low-valence turn.
# Previously `tick_id + 5` against a wall-clock tick, i.e. 5 real seconds regardless of
# game time, which routine_engine then compared against a game tick — so the override
# never expired (ISSUE-165).
LOW_VALENCE_ROUTINE_OVERRIDE_TICKS = 5


def _selected_receipt(
    request: DialogueRequest, receipt: ContextReceipt | None,
) -> ContextReceipt | None:
    """Return the receipt when the request opts in, or None.

    Withheld entirely unless the request asked for it, so an ordinary response is unchanged.

    Args:
        request: The dialogue request, carrying the opt-in flag.
        receipt: The context receipt from this turn's single assembly, or None on cache hit.
    Returns:
        The receipt, or None when not requested or when no assembly happened.
    """
    if not request.include_context_receipt:
        return None
    return receipt


def resolve_log_prompts(settings: Settings) -> bool:
    """Return True only when prompt logging is enabled AND environment is dev.

    Per project security rules, prompt/response logging must be suppressed in
    staging and prod even when the LOG_LLM_PROMPTS flag is set to True.

    Args:
        settings: Application settings instance.

    Returns:
        True when LOG_LLM_PROMPTS is True and ENV equals "dev"; False otherwise.
    """
    return settings.LOG_LLM_PROMPTS and settings.ENV == "dev"


class DialogueHandler:
    """Dialogue engine orchestrator.

    Holds no AsyncSession — all graph I/O is delegated to Neo4jDialogueRepository
    (for pure graph ops) and Neo4jDialogueContextAdapter (for the retrieval pipeline).
    """

    def __init__(
        self, settings: Settings, llm_client: LLMClientProtocol,
        llm_config: LLMConfig, engine_model_config: EngineModelConfig, session_store: SessionStore,
        emotion_updater: EmotionUpdater,
        input_mod: InputModerationService, output_mod: OutputModerationService,
        dialogue_repo: Neo4jDialogueRepository,
        dialogue_context: Neo4jDialogueContextAdapter,
        clock: ClockPort,
        effective_rating: ContentRating = "mature",
        tts_client: TTSClientProtocol | None = None,
        knowledge_engine: KnowledgeExtractionEngine | None = None,
        negotiation_store: NegotiationStore | None = None,
        relation_reader: RelationReadPort | None = None,
        relation_phase_writer: Neo4jRelationPhaseWriteRepository | None = None,
        memory_engine: MemoryEngine | None = None,
        told_recorder: ToldEventRecorder | None = None,
    ) -> None:
        """Initialise with all engine dependencies injected.

        Args:
            dialogue_repo: Repository for pure graph operations (archetype, voice, relation deltas, etc.).
            dialogue_context: Retrieval pipeline adapter for the serialized context.
            clock: Read-only game clock; the authoritative tick stamped on every write
                this turn makes (relation deltas, phase, emotion, knowledge, routine
                override). Replaces the wall-clock timestamp of ISSUE-165.
            input_mod: Checks player input against the content ceiling (S16.2).
            output_mod: Flags NPC responses that exceed the content ceiling (S16.3).
            effective_rating: The active content ceiling; informs the system prompt (S16.3).
            knowledge_engine: Optional; persists player facts as BELIEVES nodes (EXP-53), guarded by KNOWLEDGE_LEARNING_ENABLED.
            negotiation_store: Optional; injects an active barter session into the dialogue context so the NPC reflects live trade reality (S22.4, ISSUE-071).
        """
        self._settings = settings
        self._llm_config = llm_config
        self._engine_model_config = engine_model_config
        self._session_store = session_store
        self._emotion_updater = emotion_updater
        self._tts_client = tts_client
        self._knowledge_engine = knowledge_engine
        self._input_mod = input_mod
        self._output_mod = output_mod
        self._effective_rating = effective_rating
        self._negotiation_store = negotiation_store
        self._dialogue_repo = dialogue_repo
        self._dialogue_context = dialogue_context
        self._clock = clock
        self._relation_reader, self._relation_phase_writer, self._memory_engine = relation_reader, relation_phase_writer, memory_engine
        self._told_recorder = told_recorder
        self._llm = self._build_llm_client(llm_client)
        self._system_prompt = build_system_prompt(content_rating=effective_rating)

    def _build_llm_client(self, llm_client: LLMClientProtocol) -> DialogueLLMClient:
        """Construct DialogueLLMClient from stored settings and engine config."""
        cfg = self._engine_model_config.llm
        return DialogueLLMClient(
            llm_client=llm_client,
            max_tokens=cfg.max_tokens,
            temperature=cfg.temperature,
            top_p=cfg.top_p,
            stop_sequences=list(cfg.stop_sequences),
            log_prompts=resolve_log_prompts(self._settings),
            seed=cfg.seed,
        )

    def _check_output_ceiling(self, parsed: DialogueResponse, npc_id: str) -> None:
        """Raise LLMOutputError when NPC output exceeds the content ceiling (DEC-381)."""
        if not self._output_mod.is_over_ceiling(parsed.npc_response):
            return
        _logger.warning("output_ceiling_violation", extra={"npc_id": npc_id, "rating": self._effective_rating})
        raise LLMOutputError(
            model=self._llm._llm_client.model_name(),
            detail="over_ceiling",
            reason="blocked",
        )

    async def handle(
        self,
        request: DialogueRequest,
        system_state_context: SystemStateContext | None = None,
        sale_terms: Mapping[str, SaleTerms] | None = None,
    ) -> DialogueResponse:
        """Execute the full dialogue turn and return the response (DEC-381).

        A failed turn raises; nothing is written to any store on error.

        Raises:
            ContentRatingViolationError: When input exceeds the content ceiling (→ HTTP 422).
            LLMTimeoutError: When the pipeline exceeds its full-tier timeout.
            LLMRequestError: On LLM transport or HTTP error.
            LLMOutputError: When the LLM output is invalid or blocked by content policy.

        Args:
            request: Incoming dialogue request from the player.
            system_state_context: Optional engine-resolved live facts (ISSUE-071).
            sale_terms: What the NPC sells and at what prices; defaults to the state context's.

        Returns:
            DialogueResponse with resolved action, updated session_id,
            and memories_recalled listing which Memory node IDs appeared in context (ISSUE-107).
        """
        self._input_mod.check(
            player_message=request.player_message,
            player_id=request.player_id,
        )
        turns = await self._session_store.get_turns(player_id=request.player_id, npc_id=request.npc_id)
        current_emotion = await self._emotion_updater.get_state(npc_id=request.npc_id)
        memory_ids_captured: list[str] = []
        receipt_captured: list[ContextReceipt] = []
        timeout_s = self._engine_model_config.timeouts_ms.full / 1000.0

        try:
            parsed_response = await asyncio.wait_for(
                self._run_llm_pipeline(
                    request=request,
                    turns=turns,
                    current_emotion=current_emotion,
                    system_state_context=system_state_context,
                    memory_ids_out=memory_ids_captured,
                    receipt_out=receipt_captured,
                ),
                timeout=timeout_s,
            )
        except TimeoutError:
            raise LLMTimeoutError(
                model=self._llm._llm_client.model_name(),
                timeout_s=timeout_s,
            )

        self._check_output_ceiling(parsed_response, request.npc_id)
        resolved_action = resolve_action(action=parsed_response.action)
        receipt = receipt_captured[0] if receipt_captured else None
        final_response = parsed_response.model_copy(update={
            "action": resolved_action,
            "session_id": request.session_id or f"{request.player_id}:{request.npc_id}",
            "cached": False,
            "memories_recalled": tuple(memory_ids_captured),
            "context_receipt": _selected_receipt(request, receipt),
        })
        tick_id = self._clock.current_tick
        new_emotion = await self._apply_relation_and_emotion(
            request=request, response=final_response, tick_id=tick_id,
        )
        self._update_bargain(request, final_response, sale_terms, system_state_context)
        await self._record_told_events(request, final_response, tick_id)
        world_state = await self._maybe_load_world_state(response=final_response, new_emotion=new_emotion)
        await self._apply_arousal_memory(request=request, response=final_response, new_emotion=new_emotion, world_state=world_state)
        await self._apply_knowledge_and_routine(request=request, response=final_response, new_emotion=new_emotion, tick_id=tick_id, world_state=world_state)
        if getattr(self._settings, "TTS_ENABLED", False) and getattr(self, "_tts_client", None) is not None:
            final_response = await self._synthesize_audio(response=final_response, npc_id=request.npc_id)
        return final_response

    async def _record_told_events(self, request: DialogueRequest, response: DialogueResponse, tick_id: int) -> None:
        """Record which events the reply retold to the player; a failure never costs the reply."""
        recorder = getattr(self, "_told_recorder", None)
        if recorder is None:
            return
        await recorder.record(
            npc_id=request.npc_id, player_id=request.player_id, reply=response.npc_response, tick_id=tick_id,
        )

    def _update_bargain(
        self,
        request: DialogueRequest,
        response: DialogueResponse,
        sale_terms: Mapping[str, SaleTerms] | None,
        system_state_context: SystemStateContext | None,
    ) -> None:
        """Move or open the player's bargain with this NPC after the relation deltas (DEC-403)."""
        store = getattr(self, "_negotiation_store", None)
        if store is None:
            return
        if sale_terms is None:
            sale_terms = system_state_context.sale_terms if system_state_context is not None else {}
        deltas = response.relation_deltas
        update_bargain(
            store=store, player_id=request.player_id, npc_id=request.npc_id,
            action=response.action, trust=deltas.trust, affection=deltas.affection, sale_terms=sale_terms,
        )

    async def _apply_relation_and_emotion(self, *, request: DialogueRequest, response: DialogueResponse, tick_id: int) -> EmotionState:
        """Apply relation deltas and update NPC emotion; return new emotion state."""
        await self._dialogue_repo.apply_relation_deltas(
            npc_id=request.npc_id,
            player_id=request.player_id,
            relation_deltas=response.relation_deltas,
            cause_id=f"dialogue:{request.player_id}:{request.npc_id}",
            tick_id=tick_id,
            settings=self._settings,
        )
        if self._relation_reader is not None and self._relation_phase_writer is not None:
            await apply_phase_transition(
                self._relation_reader, self._relation_phase_writer,
                src_id=request.npc_id, dst_id=request.player_id, tick=tick_id,
            )
        return await self._emotion_updater.apply_dialogue_mood(
            npc_id=request.npc_id,
            mood_update=response.mood_update,
            tick=tick_id,
        )

    def _needs_world_state(self, *, response: DialogueResponse, new_emotion: EmotionState) -> bool:
        """True when either the arousal-memory or knowledge-learning branch will fire (ISSUE-087)."""
        arousal_branch = getattr(new_emotion, "arousal", 0) > HIGH_AROUSAL_THRESHOLD
        knowledge_branch = (
            self._knowledge_engine is not None
            and getattr(self._settings, "KNOWLEDGE_LEARNING_ENABLED", False)
            and bool(response.learned_facts)
        )
        return arousal_branch or knowledge_branch

    async def _maybe_load_world_state(self, *, response: DialogueResponse, new_emotion: EmotionState) -> WorldState | None:
        """Fetch world state once iff a downstream branch needs it; avoids the double read (ISSUE-087)."""
        if not self._needs_world_state(response=response, new_emotion=new_emotion):
            return None
        return await self._dialogue_repo.get_world_state(self._settings.WORLD_ID)

    async def _apply_arousal_memory(self, *, request: DialogueRequest, response: DialogueResponse, new_emotion: EmotionState, world_state: WorldState | None) -> None:
        """Create an episodic memory when NPC arousal exceeds the high-arousal threshold."""
        if self._memory_engine is None or world_state is None or getattr(new_emotion, "arousal", 0) <= HIGH_AROUSAL_THRESHOLD:
            return
        game_time = TimePoint(year=world_state.year, season=world_state.season, day=world_state.day, time_of_day=world_state.time_of_day)
        await self._memory_engine.create_from_arousal(
            character_id=request.npc_id, arousal=new_emotion.arousal,
            content=f"{request.player_message} — {response.npc_response}", game_time=game_time,
        )

    async def _apply_knowledge_and_routine(self, *, request: DialogueRequest, response: DialogueResponse, new_emotion: EmotionState, tick_id: int, world_state: WorldState | None) -> None:
        """Process knowledge learning, routine override, and session-turn bookkeeping."""
        if (self._knowledge_engine is not None and getattr(self._settings, "KNOWLEDGE_LEARNING_ENABLED", False) and response.learned_facts and world_state is not None):
            game_time_str = f"Year {world_state.year} {world_state.season} Day {world_state.day} {world_state.time_of_day}"
            await self._knowledge_engine.process(
                npc_id=request.npc_id, player_id=request.player_id,
                tick=tick_id, learned_facts=list(response.learned_facts), game_time_str=game_time_str,
            )
        if new_emotion.valence < LOW_VALENCE_THRESHOLD:
            await self._dialogue_repo.set_routine_override(
                character_id=request.npc_id, location_id=HOME_LOCATION,
                expires_at_tick=tick_id + LOW_VALENCE_ROUTINE_OVERRIDE_TICKS,
            )
        await self._session_store.append_turns(
            player_id=request.player_id, npc_id=request.npc_id,
            new_turns=[f"player: {request.player_message}", f"npc: {response.npc_response}"],
        )

    async def _synthesize_audio(
        self, response: DialogueResponse, npc_id: str
    ) -> DialogueResponse:
        """Call the TTS backend and attach audio bytes to the response.

        Fetches the NPC's voice_descriptor from the graph to build VoiceParams.
        On TTS failure the original response (without audio) is returned so the
        dialogue turn is never blocked by a TTS outage.

        Args:
            response: The fully resolved dialogue response awaiting audio.
            npc_id: NPC identifier used to look up voice configuration.

        Returns:
            Response with audio_bytes populated, or original on synthesis error.
        """
        voice_descriptor = await self._dialogue_repo.get_npc_voice_descriptor(npc_id)
        base_params = VoiceParams(voice_id=voice_descriptor or "default")
        current_emotion = await self._emotion_updater.get_state(npc_id=npc_id)
        voice_params = modulate_voice(base_params=base_params, emotion_state=current_emotion)
        try:
            audio = await self._tts_client.synthesize(  # type: ignore[union-attr]
                text=response.npc_response, voice_params=voice_params
            )
            return response.model_copy(update={"audio_bytes": audio})
        except Exception as exc:
            _logger.warning(
                "tts_failure",
                extra={"npc_id": npc_id, "error": str(exc)},
                exc_info=True,
            )
            increment_metric(TTS_FAILURES_METRIC)
            return response

    async def _run_llm_pipeline(
        self,
        *,
        request: DialogueRequest,
        turns: list[str],
        current_emotion: EmotionState,
        system_state_context: SystemStateContext | None = None,
        memory_ids_out: list[str] | None = None,
        receipt_out: list[ContextReceipt] | None = None,
    ) -> DialogueResponse:
        """Build context, call LLM, and parse response.

        Args:
            memory_ids_out: When provided, populated in-place with the Memory node IDs
                that made it into the final context (ISSUE-107).
            receipt_out: When provided, appended in-place with this turn's context receipt.
        """
        prompt, memory_ids, receipt = await self._build_dialogue_prompt(
            request=request,
            turns=turns,
            current_emotion=current_emotion,
            system_state_context=system_state_context,
        )
        if memory_ids_out is not None:
            memory_ids_out.extend(memory_ids)
        if receipt_out is not None and receipt is not None:
            receipt_out.append(receipt)
        raw_response = await self._llm.generate_response(prompt=prompt, system=self._system_prompt)
        try:
            return parse_dialogue_response(payload=raw_response)
        except ValidationError:
            increment_metric(metric=LLM_VALIDATION_FAILURES_METRIC, labels={"engine": "dialogue"})
            raise LLMOutputError(model="dialogue", detail="parse_response_validation")

    async def _build_dialogue_prompt(
        self,
        request: DialogueRequest,
        turns: list[str],
        current_emotion: EmotionState,
        skip_rag: bool = False,
        system_state_context: SystemStateContext | None = None,
    ) -> tuple[str, list[str], ContextReceipt | None]:
        """Build serialized context and prompt; return (prompt_str, memory_ids, receipt).

        Returns:
            memory_ids are the Memory node IDs that appeared in the final context
            (ISSUE-107); receipt describes what actually reached the model, and is None
            when the context came from cache and no assembly happened.
        """
        session_id = request.session_id or f"{request.player_id}:{request.npc_id}"
        serialized_context, memory_ids, receipt = await self._dialogue_context.build_context(
            npc_id=request.npc_id,
            player_message=request.player_message,
            session_turns=turns,
            emotion_state={"current_mood": current_emotion.label},
            session_id=session_id,
            skip_rag=skip_rag,
            player_id=request.player_id,
            explicit_node_ids=frozenset(request.explicit_node_ids),
            system_state_context=system_state_context,
            retrieval_profile=request.retrieval_profile,
        )
        serialized_context = self._with_active_negotiation(serialized_context, request)
        prompt = build_dialogue_prompt(request=request, serialized_context=serialized_context)
        return prompt, memory_ids, receipt

    def _with_active_negotiation(self, serialized_context: str, request: DialogueRequest) -> str:
        """Merge any active barter session for this (npc, player) into the context (S22.4)."""
        if self._negotiation_store is None:
            return serialized_context
        session = self._negotiation_store.get(request.player_id)
        return inject_active_negotiation(serialized_context, session, request.npc_id)
