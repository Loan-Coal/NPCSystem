"""
Module: test_recorder
Layer: tests
Purpose: The stand-in for Ollama keeps every request and never changes an NPC.
"""

from __future__ import annotations

import json

import npc_engine.retrieval.dialogue_context  # noqa: F401  (must load first: the engine has an import cycle)
from npc_engine.engines.dialogue.dialogue_models import DialogueGeneration, generation_json_schema

from llm_lab.capture.recorder import Recorder


def test_a_dialogue_request_is_kept_and_gets_a_reply_that_changes_nothing() -> None:
    recorder = Recorder()
    body = {"model": "m", "prompt": "p", "format": generation_json_schema()}

    status, payload = recorder.answer(body)

    reply = DialogueGeneration.model_validate_json(payload["response"])
    assert status == 200
    assert (reply.relation_deltas.trust, reply.relation_deltas.fear, reply.relation_deltas.affection) == (0, 0, 0)
    assert reply.mood_update is None
    assert reply.action.type == "none"
    assert reply.learned_facts == ()
    assert recorder.take() == [body]


def test_the_fixed_reply_has_every_field_the_engine_asks_for() -> None:
    _, payload = Recorder().answer({"format": generation_json_schema()})
    assert set(json.loads(payload["response"])) == set(generation_json_schema()["required"])


def test_taking_the_requests_empties_the_recorder() -> None:
    recorder = Recorder()
    recorder.answer({"format": generation_json_schema()})
    recorder.take()
    assert recorder.take() == []


def test_a_request_that_is_not_dialogue_is_kept_but_refused() -> None:
    recorder = Recorder()
    status, payload = recorder.answer({"prompt": "summarise"})
    assert status == 503
    assert "dialogue" in payload["error"]
    assert recorder.take() == [{"prompt": "summarise"}]
