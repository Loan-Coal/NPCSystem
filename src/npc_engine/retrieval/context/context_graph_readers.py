"""
Layer: retrieval
Purpose: Read-only graph and RAG fetches that source raw material for dialogue context tiers.
Does NOT: rank, score, budget or serialize context; no writes and no LLM calls.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

from neo4j import AsyncSession

from npc_engine.config import Settings
from npc_engine.graph.character.trait_queries import get_traits
from npc_engine.graph.economy.item_queries import get_items_for_character
from npc_engine.graph.economy.owes_queries import get_debts_for_character
from npc_engine.graph.gossip.rumor_queries import get_rumors_for_character
from npc_engine.graph.graph_rag_queries import get_rag_scope_ids_for_npc
from npc_engine.graph.graph_reader import (
    get_character_with_relations,
    get_events_for_npc,
    get_known_event_ids_for_npc,
    get_location_context,
    get_npc_player_edge,
)
from npc_engine.graph.group.group_queries import get_groups_for_character
from npc_engine.graph.intrigue.secret_queries import get_secrets_for_character
from npc_engine.graph.knowledge.belief_queries import get_beliefs_for_character
from npc_engine.graph.memory.memory_queries import (
    get_memories_for_character,
    get_player_memories_for_npc,
)
from npc_engine.graph.needs_goals.goal_queries import get_goals_for_character
from npc_engine.graph.needs_goals.need_queries import get_needs_for_character
from npc_engine.graph.political.pledge_queries import get_pledges_for_character
from npc_engine.graph.quest.quest_queries import get_active_quest_for_player
from npc_engine.graph.relations.trust_queries import get_second_hop_events, get_trust_scores_for_events
from npc_engine.graph.reputation.reputation_queries import (
    get_propagated_reputation_for_npc,
    get_reputation_context_for_npc,
)
from npc_engine.graph.world_state.world_state_reader import get_world_state
from npc_engine.retrieval.graph_rag.memory_temporal import annotate_memory_ages
from npc_engine.schema.npc_profile_data_models import NpcProfileData
from npc_engine.schema.retrieval_profile_models import RetrievalProfile
from npc_engine.world.time_utils import TimePoint

from .context_builder_helpers import expand_query, rerank_by_keyword
from .context_merger import ContextItem
from .context_need_models import NEED_UNMET_LEVEL_THRESHOLD, NeedSnapshot
from .context_profile_policy import tier_enabled
from .context_protocols import EmbeddingIndexProtocol, SessionFactory
from .context_utils import serialize_json


_T = TypeVar("_T")


async def _read(session_factory: SessionFactory, reader: Callable[[AsyncSession], Awaitable[_T]]) -> _T:
    """Run one graph read in a session of its own, so it can overlap any other (DEC-367)."""
    async with session_factory() as session:
        return await reader(session)


async def _fetch_top_unmet_need(
    session_factory: SessionFactory,
    npc_id: str,
) -> NeedSnapshot | None:
    """Return the most urgent unmet need for an NPC, or None if all needs are met.

    Uses the graph-side `below` + `limit` filter so no Python filtering is needed.
    A need is unmet when its level is strictly below NEED_UNMET_LEVEL_THRESHOLD.

    Args:
        session_factory: Callable returning one async session context manager per call.
        npc_id:          The NPC whose needs to inspect.

    Returns:
        NeedSnapshot of the highest-urgency unmet need, or None.
    """
    raw_needs = await _read(session_factory, lambda s: get_needs_for_character(
        session=s, character_id=npc_id, below=NEED_UNMET_LEVEL_THRESHOLD, limit=1,
    ))
    if not raw_needs:
        return None
    most_urgent = raw_needs[0]
    return NeedSnapshot(
        need_id=str(most_urgent.get("need_id", "")),
        kind=str(most_urgent.get("kind", "unknown")),
        level=int(most_urgent["level"]),
        character_id=npc_id,
    )


async def _fetch_base_graph_data(
    session_factory: SessionFactory,
    npc_id: str,
) -> tuple[dict[str, Any], Any, Any]:
    """Fetch character bundle, world state, and known event IDs for one NPC."""
    character_bundle, world_state, known_event_ids = await asyncio.gather(
        _read(session_factory, lambda s: get_character_with_relations(session=s, npc_id=npc_id)),
        _read(session_factory, lambda s: get_world_state(session=s)),
        _read(session_factory, lambda s: get_known_event_ids_for_npc(session=s, npc_id=npc_id)),
    )
    return character_bundle, world_state, known_event_ids


async def _fetch_rag_results(
    session_factory: SessionFactory,
    embedding_index: EmbeddingIndexProtocol,
    settings: Settings,
    player_message: str,
    session_turns: list[str],
    known_event_ids: set[str] | None,
    npc_id: str,
    game_time: TimePoint | None,
    skip_rag: bool,
    profile: RetrievalProfile,
) -> list[Any]:
    """Run vector-only or GraphRAG retrieval for Tier B/C items; return empty when out of scope.

    Graph and vector top-k come from the profile as SEPARATE fields. They were one
    Settings.RAG_TOP_K, which also governed event fetching, so a top-k experiment silently
    changed three things at once and no effect could be attributed to any of them.

    The candidate set is a SCOPE, not a whitelist (DEC-209). It was
    `known_event_ids if known_event_ids else None`, and both branches were wrong in
    opposite directions: the first restricted tier B to events the NPC already carries as
    tier-A `event:` items, making the tier redundant by construction and charging every
    hit twice; the second gave an empty set the run of the whole store, and 7 of 22 NPCs
    in the eval world know zero events. The scope is the NPC's 1-hop subgraph, location
    and faction MINUS its known events. An empty scope means no RAG, never all of it.
    """
    if skip_rag or profile.skip_rag:
        return []
    if not tier_enabled(profile, "tierB") and not tier_enabled(profile, "tierC"):
        return []
    rag_query = expand_query(player_message, session_turns)
    scope_ids = await _read(session_factory, lambda s: get_rag_scope_ids_for_npc(s, npc_id=npc_id))
    rag_scope = scope_ids - (known_event_ids or set())
    if not rag_scope:
        return []
    if settings.GRAPH_RAG_ENABLED:
        from npc_engine.retrieval.graph_rag.graph_rag import graph_rag_retrieve  # lazy: breaks circular import
        return await _read(session_factory, lambda s: graph_rag_retrieve(
            session=s, embedding_index=embedding_index, query=rag_query,
            npc_id=npc_id, scope_ids=rag_scope,
            top_k=profile.graph_rag_top_k, game_time=game_time,
        ))
    return await embedding_index.search(query=rag_query, top_k=profile.rag_top_k, filter_ids=rag_scope)


async def _fetch_npc_profile_data(
    session_factory: SessionFactory,
    npc_id: str,
    settings: Settings,
    player_id: str | None,
    location_id: str | None,
    profile: RetrievalProfile,
) -> NpcProfileData:
    """Fetch NPC profile: location, events, reputation, memories, items, groups, rumors, traits, pledges.

    Returns a named model rather than the 9-tuple this used to be: the tuple was unpacked
    positionally 300 lines away and cached anonymously, so adding a read meant editing both
    ends in lockstep and getting the order wrong was a silent mis-assignment.

    `events_limit` is a distinct profile field, not a RAG top-k, despite having shared
    Settings.RAG_TOP_K with vector and graph retrieval until this split.
    """
    # Two groups only because asyncio.gather is typed for at most six awaitables; all nine overlap.
    (location_context, events, reputation_items, memories), (
        owned_items, group_memberships, believed_rumors, traits, active_pledges,
    ) = await asyncio.gather(
        asyncio.gather(
            _read(session_factory, lambda s: get_location_context(session=s, location_id=location_id or "")),
            _read(session_factory, lambda s: get_events_for_npc(session=s, npc_id=npc_id, limit=profile.events_limit)),
            _read(session_factory, lambda s: get_reputation_context_for_npc(
                s, npc_id=npc_id, player_id=player_id or "", threshold=settings.REPUTATION_CONTEXT_THRESHOLD,
            )),
            _read(session_factory, lambda s: get_memories_for_character(s, character_id=npc_id, k=3)),
        ),
        asyncio.gather(
            _read(session_factory, lambda s: get_items_for_character(s, character_id=npc_id, k=10)),
            _read(session_factory, lambda s: get_groups_for_character(s, character_id=npc_id)),
            _read(session_factory, lambda s: get_rumors_for_character(s, character_id=npc_id, min_confidence=30)),
            _read(session_factory, lambda s: get_traits(s, character_id=npc_id)),
            _read(session_factory, lambda s: get_pledges_for_character(s, character_id=npc_id, active_only=True)),
        ),
    )
    return NpcProfileData(
        location_context=location_context, events=events, reputation_items=reputation_items,
        memories=memories, owned_items=owned_items, group_memberships=group_memberships,
        believed_rumors=believed_rumors, traits=traits, active_pledges=active_pledges,
    )


async def _fetch_beliefs_goals_data(
    session_factory: SessionFactory,
    npc_id: str,
) -> tuple[Any, ...]:
    """Fetch NPC beliefs, active goals, secrets, and obligations."""
    return await asyncio.gather(
        _read(session_factory, lambda s: get_beliefs_for_character(s, character_id=npc_id, k=10)),
        _read(session_factory, lambda s: get_goals_for_character(s, character_id=npc_id, k=10, status_filter="active")),
        _read(session_factory, lambda s: get_secrets_for_character(s, character_id=npc_id, k=10)),
        _read(session_factory, lambda s: get_debts_for_character(s, character_id=npc_id, k=5)),
    )


async def _fetch_player_data(
    session_factory: SessionFactory,
    npc_id: str,
    player_id: str | None,
    events: list[Any],
) -> tuple[Any, ...]:
    """Fetch trust scores, second-hop events, active quest, relation edge, propagated rep.

    All four player-scoped reads are skipped entirely on an anonymous turn: with no
    player there is no relation, no quest and no reputation to propagate, so issuing the
    round trips would buy nothing.
    """
    event_ids = [str(e["id"]) for e in events if e.get("id")]
    trust_read = _read(session_factory, lambda s: get_trust_scores_for_events(s, npc_id=npc_id, event_ids=event_ids))
    second_hop_read = _read(session_factory, lambda s: get_second_hop_events(s, npc_id=npc_id))
    if not player_id:
        trust_scores, second_hop_events = await asyncio.gather(trust_read, second_hop_read)
        return trust_scores, second_hop_events, None, None, []
    trust_scores, second_hop_events, active_quest, player_relation_edge, propagated_reputation = await asyncio.gather(
        trust_read,
        second_hop_read,
        _read(session_factory, lambda s: get_active_quest_for_player(s, player_id=player_id)),
        _read(session_factory, lambda s: get_npc_player_edge(s, npc_id=npc_id, player_id=player_id)),
        _read(session_factory, lambda s: get_propagated_reputation_for_npc(s, npc_id=npc_id, player_id=player_id)),
    )
    return trust_scores, second_hop_events, active_quest, player_relation_edge, propagated_reputation


async def _resolve_npc_context(
    session_factory: SessionFactory,
    npc_id: str,
    settings: Settings,
    player_id: str | None,
    location_id: str | None,
    player_message: str,
    retrieval_profile: RetrievalProfile,
) -> tuple[NpcProfileData, Any, Any, Any, Any]:
    """Fetch profile and beliefs/goals concurrently; return ranked beliefs/goals/secrets/obligations.

    Always fetches both — no cache branches. Rerank_by_keyword is applied to
    beliefs, goals and secrets before returning.
    """
    profile_data, bg_data = await asyncio.gather(
        _fetch_npc_profile_data(session_factory, npc_id, settings, player_id, location_id, retrieval_profile),
        _fetch_beliefs_goals_data(session_factory, npc_id),
    )
    beliefs, goals, secrets, obligations = bg_data
    return (
        profile_data,
        rerank_by_keyword(beliefs, "content", player_message, top_k=3),
        rerank_by_keyword(goals, "objective", player_message, top_k=3),
        rerank_by_keyword(secrets, "content", player_message, top_k=3),
        obligations,
    )


_TOP_NEED_TIER_B_PRIORITY = 55


async def _fetch_player_memory_item(
    session_factory: SessionFactory,
    npc_id: str,
    player_id: str | None,
    game_time: TimePoint | None,
) -> ContextItem | None:
    """Fetch player-scoped memories and return a Tier-A ContextItem, or None.

    Only executes the graph read when ``player_id`` is non-None.  Results are
    annotated with temporal age metadata before serialization.

    Args:
        session_factory: Callable returning one async session context manager per call.
        npc_id: ID of the NPC whose memories to query.
        player_id: ID of the player for whom to filter memories.  When None
            the function returns None immediately (no graph call).
        game_time: Current game-time snapshot used for age annotation.

    Returns:
        A ContextItem keyed ``"player_memories"`` when the NPC holds memories
        for that player; None otherwise.
    """
    if not player_id:
        return None
    raw = await _read(
        session_factory, lambda s: get_player_memories_for_npc(s, npc_id=npc_id, player_id=player_id, k=5)
    )
    if not raw:
        return None
    aged = annotate_memory_ages(raw, game_time)
    return ContextItem(key="player_memories", text=serialize_json(aged), tier="tierA", priority=91)
