"""
Module: test_replay_repetitions
Layer: tests
Purpose: Repeated runs are kept apart, thinking is switched off, and older saved replies still load.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx

from llm_lab.replay import Reply, Scene, play, run_replay

_SCENE = Scene(key="case_a", npc_id="berta", player_id="p", player_message="Hello?", context={"world": {}})
_ANSWER = {
    "response": json.dumps({"npc_response": "Aye."}), "done_reason": "stop", "eval_count": 40,
    "load_duration": 2_500_000_000,
}


def _client() -> tuple[httpx.Client, list[dict[str, Any]]]:
    bodies: list[dict[str, Any]] = []

    def handle(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json=_ANSWER)

    return httpx.Client(base_url="http://test", transport=httpx.MockTransport(handle)), bodies


def test_each_repetition_is_asked_once_and_then_reused(tmp_path: Path) -> None:
    client, bodies = _client()
    for repetition in (0, 1, 1):
        [reply] = run_replay([_SCENE], "m", "d", client, tmp_path / "r.jsonl", repetition=repetition)
        assert reply.repetition == repetition
    assert len(bodies) == 2


def test_a_thinking_model_is_told_not_to_think() -> None:
    client, bodies = _client()
    play(_SCENE, "m", "d", client, thinks=True)
    play(_SCENE, "m", "d", client)
    assert [body.get("think") for body in bodies] == [False, None]


def test_loading_time_and_length_are_kept() -> None:
    reply = play(_SCENE, "m", "d", _client()[0])
    assert (reply.load_seconds, reply.output_tokens) == (2.5, 40)


def test_a_model_that_thinks_anyway_is_flagged() -> None:
    def handle(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={**_ANSWER, "thinking": "Let me see"})

    client = httpx.Client(base_url="http://test", transport=httpx.MockTransport(handle))
    assert play(_SCENE, "m", "d", client, thinks=True).thought
    assert not play(_SCENE, "m", "d", _client()[0], thinks=True).thought


def test_a_line_torn_by_a_crash_is_asked_again(tmp_path: Path) -> None:
    path = tmp_path / "r.jsonl"
    path.write_text('{"scene": "case_a", "mod', encoding="utf-8")
    client, bodies = _client()
    for _ in range(2):
        assert run_replay([_SCENE], "m", "d", client, path)[0].text == "Aye."
    assert len(bodies) == 1


def test_replies_saved_before_repetitions_existed_still_load() -> None:
    old = {"scene": "a", "model": "m", "digest": "d", "request_sha": "s", "text": "Aye.", "problem": None,
           "prompt_tokens": 1, "seconds": 1.0}
    assert Reply.model_validate(old).repetition == 0
