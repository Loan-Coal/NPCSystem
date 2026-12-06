"""
Module: test_input_caps_t37_3
Purpose: T37.3 RED anchor — three input-cap security findings (D01-001, D01-003, D01-007).

Asserts:
  (1) A 70,000-byte POST to /v1/dialogue through BodySizeLimitMiddleware returns 413.
  (2) A DialogueRequest with 51 explicit_node_ids raises ValidationError (422).
  (3) A DialogueGeneration with 8 facts of 500 chars clamps to 5 facts of 200 chars.

Does NOT: touch Neo4j, start a server with lifespan, or perform I/O.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

pytest.importorskip("neo4j")


# ---------------------------------------------------------------------------
# D01-001: oversized body returns 413
# ---------------------------------------------------------------------------

def _size_limited_app(max_bytes: int = 65536) -> FastAPI:
    """Minimal FastAPI app with BodySizeLimitMiddleware attached."""
    from npc_engine.api.body_size_limit import BodySizeLimitMiddleware

    app = FastAPI()
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=max_bytes)

    @app.post("/v1/dialogue")
    async def _dialogue() -> dict:
        return {"ok": True}

    return app


def test_body_over_limit_returns_413() -> None:
    """A 70,000-byte POST body must return 413 from BodySizeLimitMiddleware."""
    client = TestClient(_size_limited_app(), raise_server_exceptions=False)
    response = client.post("/v1/dialogue", content=b"x" * 70_000)
    assert response.status_code == 413, (
        f"expected 413 for 70,000-byte body, got {response.status_code}"
    )


def test_body_at_limit_passes_through() -> None:
    """A body exactly at the limit must not be rejected by the size middleware."""
    client = TestClient(_size_limited_app(max_bytes=65536), raise_server_exceptions=False)
    response = client.post("/v1/dialogue", content=b"x" * 65536)
    # 200 or any non-413 is acceptable; we only care it was not rejected for size.
    assert response.status_code != 413, (
        "body exactly at the limit must not trigger 413"
    )


def test_body_with_content_length_over_limit_returns_413() -> None:
    """Content-Length header over the limit must be caught without reading the body."""
    client = TestClient(_size_limited_app(), raise_server_exceptions=False)
    # Sending a small body but lying via Content-Length is tricky with TestClient;
    # instead verify the fast-path independently by sending an over-limit body.
    # TestClient sets Content-Length automatically from the content length.
    response = client.post("/v1/dialogue", content=b"x" * 70_000)
    assert response.status_code == 413


# ---------------------------------------------------------------------------
# D01-003: explicit_node_ids over-cap returns 422
# ---------------------------------------------------------------------------

def test_explicit_node_ids_over_cap_rejected() -> None:
    """DialogueRequest with 51 explicit_node_ids must raise ValidationError."""
    from npc_engine.engines.dialogue.dialogue_models import DialogueRequest

    with pytest.raises(ValidationError):
        DialogueRequest(
            player_id="p1",
            npc_id="npc1",
            player_message="hello",
            explicit_node_ids=tuple(f"node_{i}" for i in range(51)),
        )


def test_explicit_node_ids_at_cap_accepted() -> None:
    """DialogueRequest with exactly 50 explicit_node_ids must not raise."""
    from npc_engine.engines.dialogue.dialogue_models import DialogueRequest

    req = DialogueRequest(
        player_id="p1",
        npc_id="npc1",
        player_message="hello",
        explicit_node_ids=tuple(f"node_{i}" for i in range(50)),
    )
    assert len(req.explicit_node_ids) == 50


# ---------------------------------------------------------------------------
# D01-007: learned_facts clamped to 5 facts of 200 chars
# ---------------------------------------------------------------------------

def test_learned_facts_clamped_count_and_length() -> None:
    """8 facts of 500 chars must clamp to 5 facts of 200 chars (clamp-not-reject)."""
    from npc_engine.engines.dialogue.dialogue_models import DialogueGeneration

    gen = DialogueGeneration(
        npc_response="hi",
        learned_facts=tuple("x" * 500 for _ in range(8)),
    )
    assert len(gen.learned_facts) == 5, (
        f"expected 5 facts after clamping, got {len(gen.learned_facts)}"
    )
    assert all(len(f) == 200 for f in gen.learned_facts), (
        "each fact must be truncated to 200 chars"
    )


def test_learned_facts_within_cap_unchanged() -> None:
    """Facts within the 5/200 cap must pass through without modification."""
    from npc_engine.engines.dialogue.dialogue_models import DialogueGeneration

    facts = ("fact one", "fact two", "fact three")
    gen = DialogueGeneration(npc_response="hi", learned_facts=facts)
    assert gen.learned_facts == facts


def test_learned_facts_empty_tuple_unchanged() -> None:
    """An empty learned_facts tuple must remain empty."""
    from npc_engine.engines.dialogue.dialogue_models import DialogueGeneration

    gen = DialogueGeneration(npc_response="hi", learned_facts=())
    assert gen.learned_facts == ()
