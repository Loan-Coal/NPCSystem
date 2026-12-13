"""
Module: conftest (tests/unit)
Layer: test (unit)
Purpose: Enforce the "unit tests do no I/O, no DB, no network" rule for everything
         under tests/unit/ by blocking real socket connects for the whole session.
         Also provides the shared `patch_graph_calls` factory fixture for context
         assembly tests in retrieval/ and engines/.
Dependencies: pytest, socket, threading, unittest.mock.
Used by: pytest — collected automatically for every test under tests/unit/.

Why a socket patch and not an httpx patch: httpx is imported lazily inside three
separate function bodies in evals/engine_adapter.py, so a module-attribute patch would
miss a future fourth. Every outbound TCP call funnels through socket.socket.connect
regardless of which client library makes it.

Why socketpair() is exempt: on Windows asyncio has no os-level socketpair, so every
event loop builds its wakeup self-pipe out of a loopback socket pair. Those connects
are process-internal by construction — they never leave the machine and never reach a
service — so permitting them inside socket.socketpair() costs nothing. The exemption is
scoped to that one call, not to loopback addresses in general; a probe of
http://localhost:11434 is still blocked, which is the whole point.
"""

from __future__ import annotations

import socket
import threading
from collections.abc import Callable
from contextlib import asynccontextmanager
from typing import Any, Iterator
from unittest.mock import AsyncMock, MagicMock

import pytest


@asynccontextmanager
async def _null_session_ctx():
    """Yield None as a fake Neo4j session (for use with mocked graph functions)."""
    yield None


def null_session_factory() -> Any:
    """Return one async context manager per call; session is None (all callers are mocked)."""
    return _null_session_ctx()

_REAL_CONNECT = socket.socket.connect
_REAL_SOCKETPAIR = socket.socketpair
_permitted = threading.local()


class NetworkAccessInUnitTestError(RuntimeError):
    """Raised when a unit test attempts a real network connection.

    Unit tests must mock all infrastructure (CLAUDE.md, "Test layout"). A live call
    makes the test slow and dependent on a service being up — the exact failure mode
    R2.1 fixes, where tests/unit/evals/test_run_config.py spent 152 s probing an
    absent Ollama. Inject a fake for the dependency instead of reaching the network.
    """

    def __init__(self, address: Any) -> None:
        self.address = address
        super().__init__(
            f"Unit test attempted a network connection to {address!r}. Unit tests "
            f"must not perform I/O — inject a fake or stub for this dependency."
        )


def _blocked_connect(self: socket.socket, address: Any) -> Any:
    if getattr(_permitted, "socketpair", False):
        return _REAL_CONNECT(self, address)
    raise NetworkAccessInUnitTestError(address)


def _permitted_socketpair(*args: Any, **kwargs: Any) -> Any:
    """Run socket.socketpair() with the connect block lifted for this thread only."""
    _permitted.socketpair = True
    try:
        return _REAL_SOCKETPAIR(*args, **kwargs)
    finally:
        _permitted.socketpair = False


@pytest.fixture
def patch_graph_calls(monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    """Factory fixture: patch all graph calls used by build_serialized_context_with_receipt.

    Call the returned function with optional `tier_a_items` to configure what
    `assemble_tier_a_context` returns.  Individual tests may override specific
    patches afterwards.
    """
    from npc_engine.world.world_state import WorldState

    def _apply(tier_a_items: list | None = None) -> None:
        _items = tier_a_items if tier_a_items is not None else []
        monkeypatch.setattr(
            "npc_engine.retrieval.context.context_graph_readers.get_world_state",
            AsyncMock(return_value=WorldState(epoch="age_of_peace")),
        )
        monkeypatch.setattr(
            "npc_engine.retrieval.context.context_graph_readers.get_character_with_relations",
            AsyncMock(side_effect=lambda session, npc_id: {
                "character": {"id": npc_id, "current_mood": "anxious"},
                "relations": [],
            }),
        )
        monkeypatch.setattr(
            "npc_engine.retrieval.context.context_builder.get_npc_location_id",
            AsyncMock(return_value=""),
        )
        monkeypatch.setattr(
            "npc_engine.retrieval.context.context_graph_readers.get_location_context",
            AsyncMock(return_value={}),
        )
        monkeypatch.setattr(
            "npc_engine.retrieval.context.context_graph_readers.get_events_for_npc",
            AsyncMock(return_value=[]),
        )
        monkeypatch.setattr(
            "npc_engine.retrieval.context.context_graph_readers.get_reputation_context_for_npc",
            AsyncMock(return_value=[]),
        )
        monkeypatch.setattr(
            "npc_engine.retrieval.context.context_graph_readers.get_known_event_ids_for_npc",
            AsyncMock(return_value=set()),
        )
        monkeypatch.setattr(
            "npc_engine.retrieval.context.context_graph_readers.get_rag_scope_ids_for_npc",
            AsyncMock(return_value={"scope_node_1"}),
        )
        monkeypatch.setattr(
            "npc_engine.retrieval.context.context_tier_builders.assemble_tier_a_context",
            MagicMock(return_value=_items),
        )
        monkeypatch.setattr(
            "npc_engine.retrieval.context.context_graph_readers.get_memories_for_character",
            AsyncMock(return_value=[]),
        )
        monkeypatch.setattr(
            "npc_engine.retrieval.context.context_graph_readers.get_beliefs_for_character",
            AsyncMock(return_value=[]),
        )
        monkeypatch.setattr(
            "npc_engine.retrieval.context.context_graph_readers.get_goals_for_character",
            AsyncMock(return_value=[]),
        )
        monkeypatch.setattr(
            "npc_engine.retrieval.context.context_graph_readers.get_items_for_character",
            AsyncMock(return_value=[]),
        )
        monkeypatch.setattr(
            "npc_engine.retrieval.context.context_graph_readers.get_secrets_for_character",
            AsyncMock(return_value=[]),
        )
        monkeypatch.setattr(
            "npc_engine.retrieval.context.context_graph_readers.get_debts_for_character",
            AsyncMock(return_value=[]),
        )
        monkeypatch.setattr(
            "npc_engine.retrieval.context.context_graph_readers.get_groups_for_character",
            AsyncMock(return_value=[]),
        )
        monkeypatch.setattr(
            "npc_engine.retrieval.context.context_graph_readers.get_rumors_for_character",
            AsyncMock(return_value=[]),
        )
        monkeypatch.setattr(
            "npc_engine.retrieval.context.context_graph_readers.get_traits",
            AsyncMock(return_value=[]),
        )
        monkeypatch.setattr(
            "npc_engine.retrieval.context.context_graph_readers.get_pledges_for_character",
            AsyncMock(return_value=[]),
        )
        monkeypatch.setattr(
            "npc_engine.retrieval.context.context_graph_readers.get_trust_scores_for_events",
            AsyncMock(return_value={}),
        )
        monkeypatch.setattr(
            "npc_engine.retrieval.context.context_graph_readers.get_second_hop_events",
            AsyncMock(return_value=[]),
        )
        monkeypatch.setattr(
            "npc_engine.retrieval.context.context_graph_readers.get_active_quest_for_player",
            AsyncMock(return_value=None),
        )
        monkeypatch.setattr(
            "npc_engine.retrieval.context.context_graph_readers.get_propagated_reputation_for_npc",
            AsyncMock(return_value=[]),
        )
        monkeypatch.setattr(
            "npc_engine.retrieval.context.context_graph_readers.get_npc_player_edge",
            AsyncMock(return_value=None),
        )
        monkeypatch.setattr(
            "npc_engine.retrieval.context.context_graph_readers.get_needs_for_character",
            AsyncMock(return_value=[]),
        )
        monkeypatch.setattr(
            "npc_engine.retrieval.context.context_graph_readers.get_player_memories_for_npc",
            AsyncMock(return_value=[]),
        )

    return _apply


@pytest.fixture(scope="session", autouse=True)
def _no_network() -> Iterator[None]:
    """Block real socket connects for the duration of the unit-test session."""
    socket.socket.connect = _blocked_connect  # type: ignore[method-assign]
    socket.socketpair = _permitted_socketpair  # type: ignore[assignment]
    try:
        yield
    finally:
        socket.socket.connect = _REAL_CONNECT  # type: ignore[method-assign]
        socket.socketpair = _REAL_SOCKETPAIR  # type: ignore[assignment]


@pytest.fixture(autouse=True)
def _engine_logger_propagates() -> Iterator[None]:
    """Let caplog see engine warnings even after an earlier test ran configure_logging."""
    import logging

    engine_logger = logging.getLogger("npc_engine")
    before = engine_logger.propagate
    engine_logger.propagate = True
    yield
    engine_logger.propagate = before
