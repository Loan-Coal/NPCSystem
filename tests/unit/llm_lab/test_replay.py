"""
Module: test_replay
Layer: tests
Purpose: Replayed scenes start without chat history, use the engine's prompt, and keep failures visible.
Dependencies: pytest, httpx, llm_lab.replay
Used by: pytest
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from llm_lab import replay, replay_command
from llm_lab.replay import Scene, build_request, load_scenes, play, run_replay
from llm_lab.replay_command import repeated_phrases

_GOOD = json.dumps({"npc_response": "Aye."})


def _row(case: str, message: str) -> dict[str, Any]:
    context = {
        "npc": {"profile": {"name": "Berta", "voice_descriptor": "Dry as hay."}},
        "player_relation": {"trust": 0, "fear": 0, "affection": 0, "interaction_count": 22},
        "recent_session_turns": ["player: LEAKED", "npc: LEAKED"],
        "world": {"epoch": "war"}, "npc_known_events": [],
    }
    return {
        "record_id": f"{case}:schema:0", "npc_id": "berta", "player_id": "p", "player_message": message,
        "retrieved_context": [{"key": k, "text": json.dumps(v)} for k, v in context.items()],
    }


@pytest.fixture
def scenes(tmp_path: Path) -> list[Scene]:
    path = tmp_path / "outputs.jsonl"
    rows = [_row("case_a", "Hello?"), _row("case_a", "Hello?"), _row("case_b", "Wool?")]
    path.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    return load_scenes(path)


def _client(*payloads: dict[str, Any] | int) -> tuple[httpx.Client, list[dict[str, Any]]]:
    queue, bodies = list(payloads), []

    def handle(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        answer = queue.pop(0)
        return httpx.Response(answer) if isinstance(answer, int) else httpx.Response(200, json=answer)

    return httpx.Client(base_url="http://test", transport=httpx.MockTransport(handle)), bodies


def test_scenes_are_unique_and_have_no_chat_history(scenes: list[Scene]) -> None:
    assert [scene.key for scene in scenes] == ["case_a", "case_b"]
    prompt = build_request(scenes[0], "m")["prompt"]
    assert "LEAKED" not in prompt
    assert '"interaction_count":0' in prompt


def test_the_request_uses_the_engines_prompt_and_settings(scenes: list[Scene]) -> None:
    body = build_request(scenes[0], "m")
    assert "VOICE_DESCRIPTOR=Dry as hay." in body["prompt"]
    assert "Hello?" in body["prompt"]
    assert body["options"]["num_predict"] == 250
    assert body["options"]["num_ctx"] == 12288
    assert "npc_response" in body["format"]["required"]


@pytest.mark.parametrize(
    ("answer", "text", "problem"),
    [
        ({"response": _GOOD, "done_reason": "stop"}, "Aye.", None),
        ({"response": '{"npc_resp', "done_reason": "length"}, None, "cut_off"),
        ({"response": "{}", "done_reason": "stop"}, None, "invalid"),
        (500, None, "http_error"),
    ],
)
def test_failures_are_named(scenes: list[Scene], answer: Any, text: str | None, problem: str | None) -> None:
    reply = play(scenes[0], "m", "d", _client(answer)[0])
    assert (reply.text, reply.problem) == (text, problem)


def test_a_second_run_only_repeats_failed_connections(scenes: list[Scene], tmp_path: Path) -> None:
    path = tmp_path / "replies.jsonl"
    cut = {"response": "{", "done_reason": "length"}
    run_replay(scenes, "m", "d", _client(cut, 500)[0], path)
    client, bodies = _client({"response": _GOOD})
    replies = run_replay(scenes, "m", "d", client, path)
    assert len(bodies) == 1
    assert [(r.problem, r.text) for r in replies] == [("cut_off", None), (None, "Aye.")]


def test_the_engine_next_to_the_lab_is_used() -> None:
    root = Path(replay.__file__).resolve().parent.parent
    assert Path(replay.build_dialogue_prompt.__code__.co_filename).is_relative_to(root)


def test_a_phrase_counts_once_per_reply() -> None:
    replies = ["In these uncertain times, no. In these uncertain times!", "In these uncertain times, yes.", "Hello."]
    assert repeated_phrases(replies, least=2) == [("in these uncertain times", 2)]
    assert repeated_phrases(["One hard winter could break.", "Aye, one hard winter could"], least=2) == [
        ("one hard winter could", 2)
    ]


@pytest.mark.parametrize("capabilities, think", [(["completion", "thinking"], False), (["completion"], None)])
def test_the_command_switches_thinking_off_only_where_it_exists(
    scenes: list[Scene], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capabilities: list[str], think: bool | None
) -> None:
    played: list[dict[str, Any]] = []

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "m", "digest": "d" * 64}]})
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"capabilities": capabilities})
        body = json.loads(request.content)
        if "prompt" in body:
            played.append(body)
        return httpx.Response(200, json={"response": _GOOD})

    client = httpx.Client(base_url="http://test", transport=httpx.MockTransport(handle))
    monkeypatch.setattr(replay_command.httpx, "Client", lambda **_: client)
    monkeypatch.setattr(replay_command, "default_lock_path", lambda: tmp_path / "gpu.lock")
    assert replay_command.replay_command("m", scenes, tmp_path / "replies.jsonl") == 0
    assert [body.get("think") for body in played] == [think] * len(scenes)
