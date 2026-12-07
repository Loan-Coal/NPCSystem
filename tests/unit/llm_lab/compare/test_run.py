"""
Module: test_run
Layer: tests
Purpose: Every run starts from a fresh load, memory is measured while the model runs, and finished work is kept.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from llm_lab.compare.run import Load, read_loads, run_model
from llm_lab.replay import Scene

_SCENES = [
    Scene(key=key, npc_id="berta", player_id="p", player_message=key, context={"world": {}}) for key in ("a", "b")
]
_GB = 1_000_000_000


class _Ollama:
    """A fake server that logs what it is asked to do."""

    def __init__(self, *, thinks: bool = False, loaded: bool = True, fails_at: int = 0) -> None:
        self.log: list[str] = []
        self.thinks = thinks
        self.loaded = loaded
        self.fails_at = fails_at

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "m", "digest": "d" * 64}]})
        if path == "/api/show":
            return httpx.Response(200, json={"capabilities": ["thinking"] if self.thinks else []})
        if path == "/api/ps":
            self.log.append("measure")
            models = [{"name": "m", "size": 5 * _GB, "size_vram": 4 * _GB}] if self.loaded else []
            return httpx.Response(200, json={"models": models})
        body: dict[str, Any] = json.loads(request.content)
        if "prompt" not in body:
            self.log.append("unload")
            return httpx.Response(200, json={"done": True})
        self.log.append(f"reply think={body.get('think')}")
        if len(self.log) == self.fails_at:
            return httpx.Response(500)
        return httpx.Response(200, json={"response": json.dumps({"npc_response": "Aye."}), "done_reason": "stop"})


def _run(server: _Ollama, folder: Path, runs: int = 2) -> None:
    with httpx.Client(base_url="http://test", transport=httpx.MockTransport(server)) as client:
        run_model("m", _SCENES, runs, client, folder)


def test_the_model_is_unloaded_between_runs_and_at_the_end(tmp_path: Path) -> None:
    server = _Ollama()
    _run(server, tmp_path)
    run = ["unload", "reply think=None", "reply think=None", "measure"]
    assert server.log == [*run, *run, "unload"]


def test_memory_is_measured_once_per_run(tmp_path: Path) -> None:
    _run(_Ollama(), tmp_path)
    assert [(load.repetition, load.gpu_bytes, load.total_bytes) for load in read_loads(tmp_path)] == [
        (0, 4 * _GB, 5 * _GB), (1, 4 * _GB, 5 * _GB),
    ]


def test_finished_runs_are_not_repeated(tmp_path: Path) -> None:
    _run(_Ollama(), tmp_path)
    again = _Ollama()
    _run(again, tmp_path)
    assert again.log == []


def test_thinking_is_switched_off(tmp_path: Path) -> None:
    server = _Ollama(thinks=True)
    _run(server, tmp_path, runs=1)
    assert "reply think=False" in server.log


def test_a_failed_reply_is_asked_again_and_nothing_else_is(tmp_path: Path) -> None:
    _run(_Ollama(fails_at=3), tmp_path, runs=1)
    assert read_loads(tmp_path) == []
    again = _Ollama()
    _run(again, tmp_path, runs=1)
    assert again.log == ["unload", "reply think=None", "measure", "unload"]


def test_a_lost_or_torn_memory_line_is_measured_again_without_saving_new_replies(tmp_path: Path) -> None:
    _run(_Ollama(), tmp_path, runs=1)
    saved = (tmp_path / "replies.jsonl").read_bytes()
    (tmp_path / "loads.jsonl").write_text('{"model": "m", "dig', encoding="utf-8")
    again = _Ollama()
    _run(again, tmp_path, runs=1)
    assert again.log == ["unload", "reply think=None", "measure", "unload"]
    assert (tmp_path / "replies.jsonl").read_bytes() == saved
    assert [load.total_bytes for load in read_loads(tmp_path)] == [5 * _GB]


def test_memory_measured_with_another_context_size_is_not_used(tmp_path: Path) -> None:
    old = Load(model="m", digest="d" * 12, repetition=0, context=99, gpu_bytes=9 * _GB, total_bytes=9 * _GB)
    (tmp_path / "loads.jsonl").write_text(old.model_dump_json(), encoding="utf-8")
    with httpx.Client(base_url="http://test", transport=httpx.MockTransport(_Ollama())) as client:
        _, loads = run_model("m", _SCENES, 1, client, tmp_path)
    assert [load.total_bytes for load in loads] == [5 * _GB]


def test_a_model_that_does_not_stay_loaded_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(LookupError, match="did not stay loaded"):
        _run(_Ollama(loaded=False), tmp_path)


def test_a_missing_model_is_an_error(tmp_path: Path) -> None:
    client = httpx.Client(base_url="http://test", transport=httpx.MockTransport(_Ollama()))
    with client, pytest.raises(LookupError, match="not installed"):
        run_model("nope", _SCENES, 1, client, tmp_path)
