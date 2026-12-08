"""
Module: test_drive
Layer: tests
Purpose: Each eval case is asked once, by its own player, and any unexpected engine behaviour stops the capture.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from llm_lab.capture.capture_file import CaptureError
from llm_lab.capture.drive import Case, capture_cases, load_cases, player_for_case
from llm_lab.capture.recorder import Recorder

_FORMAT = {"properties": {"npc_response": {}}}


class _Engine:
    """A fake engine that sends `calls` LLM requests for each dialogue turn."""

    def __init__(self, recorder: Recorder, *, calls: int = 1, level: str = "full", status: int = 200) -> None:
        self._recorder = recorder
        self._calls = calls
        self._level = level
        self._status = status
        self.players: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            known = request.url.path.endswith("/mira")
            return httpx.Response(200 if known else 404, json={})
        body = json.loads(request.content)
        if not request.url.path.endswith("/dialogue"):
            return httpx.Response(201, json={})
        self.players.append(body["player_id"])
        context = json.dumps({"recent_session_turns": []})
        for _ in range(self._calls):
            self._recorder.answer({"prompt": f"PLAYER_ID={body['player_id']}\nCONTEXT={context}\n", "format": _FORMAT})
        return httpx.Response(self._status, json={"data": {"degradation_level": self._level}})


def _run(cases: list[Case], **behaviour: Any) -> tuple[Any, list[str], _Engine]:
    recorder = Recorder()
    engine = _Engine(recorder, **behaviour)
    with httpx.Client(base_url="http://engine", transport=httpx.MockTransport(engine)) as client:
        captured, skipped = capture_cases(client, recorder, cases)
    return captured, skipped, engine


def _case(key: str, npc_id: str = "mira") -> Case:
    return Case(key=key, npc_id=npc_id, player_message="Hello")


def test_every_case_talks_as_the_eval_harness_player_for_that_case() -> None:
    captured, skipped, engine = _run([_case("case_a"), _case("case_b")])
    assert engine.players == [player_for_case("case_a"), player_for_case("case_b")]
    assert len(set(engine.players)) == 2
    assert [call.key for call, _ in captured] == ["case_a", "case_b"]
    assert skipped == []


def test_a_case_whose_npc_is_missing_is_listed_not_hidden() -> None:
    captured, skipped, _ = _run([_case("case_a"), _case("case_b", npc_id="nobody")])
    assert [call.key for call, _ in captured] == ["case_a"]
    assert skipped == ["case_b"]


@pytest.mark.parametrize(
    ("behaviour", "message"),
    [({"calls": 2}, "2 LLM requests"), ({"calls": 0}, "0 LLM requests"), ({"level": "canned"}, "canned"),
     ({"status": 500}, "500")],
)
def test_unexpected_engine_behaviour_stops_the_capture(behaviour: dict[str, Any], message: str) -> None:
    with pytest.raises(CaptureError, match=message):
        _run([_case("case_a")], **behaviour)


def test_requests_left_over_from_startup_are_not_mixed_into_a_case() -> None:
    recorder = Recorder()
    recorder.answer({"prompt": "warm-up"})
    with httpx.Client(base_url="http://engine", transport=httpx.MockTransport(_Engine(recorder))) as client:
        captured, _ = capture_cases(client, recorder, [_case("case_a")])
    assert f"PLAYER_ID={player_for_case('case_a')}" in captured[0][1]["prompt"]


@pytest.fixture()
def write_case(tmp_path: Path) -> Callable[[str, str], None]:
    def write(name: str, text: str) -> None:
        (tmp_path / name).write_text(text, encoding="utf-8")

    return write


def test_cases_are_read_in_name_order_and_other_files_ignored(
    tmp_path: Path, write_case: Callable[[str, str], None]
) -> None:
    text = "case_id: {0}\nseed: {{npc_id: mira}}\ninput: {{player_message: Hi from {0}}}\n"
    write_case("case_b.yaml", text.format("case_b"))
    write_case("case_a.yaml", text.format("case_a"))
    write_case("entity_aliases.yaml", "mira: [Mira]\n")
    assert [case.key for case in load_cases(tmp_path)] == ["case_a", "case_b"]


def test_a_case_that_repeats_a_player_line_is_captured_once(
    tmp_path: Path, write_case: Callable[[str, str], None]
) -> None:
    for name in ("case_a", "case_b"):
        write_case(f"{name}.yaml", f"case_id: {name}\nseed: {{npc_id: mira}}\ninput: {{player_message: Hi}}\n")
    assert [case.key for case in load_cases(tmp_path)] == ["case_a"]


def test_a_folder_without_cases_is_refused(tmp_path: Path) -> None:
    with pytest.raises(CaptureError, match="no cases"):
        load_cases(tmp_path)
