"""
Module: test_capture_file
Layer: tests
Purpose: A saved capture gives back the exact requests, and contaminated prompts are refused.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from llm_lab.capture.capture_file import Capture, CapturedCall, CaptureError, build_capture, check_clean, read_capture
from llm_lab.capture.capture_file import write_capture

_SHARED = {"model": "qwen2.5:7b", "system": "rules", "options": {"seed": 1}}


def _prompt(player: str = "player_00000000aa", **context: Any) -> str:
    full = {"npc": {"id": "mira"}, "recent_session_turns": [], "retrieved_context": [{"id": "inn"}], **context}
    return f"NPC_ID=mira\nPLAYER_ID={player}\nCONTEXT={json.dumps(full)}\nECHO_GUARD=x\n"


def _call(prompt: str, key: str = "case_a", player: str = "player_00000000aa") -> CapturedCall:
    return CapturedCall(key=key, npc_id="mira", player_id=player, player_message="Hello", prompt=prompt)


def _capture(*pairs: tuple[CapturedCall, dict[str, Any]]) -> Capture:
    return build_capture(list(pairs), engine_sha="abc1234", captured_at="2026-12-07T18:00:00+00:00", skipped=[])


def test_a_saved_capture_gives_back_the_exact_requests(tmp_path: Path) -> None:
    body = {**_SHARED, "prompt": _prompt()}
    path = tmp_path / "captures" / "abc1234.json"

    write_capture(path, _capture((_call(_prompt()), body)))

    loaded = read_capture(path)
    assert [loaded.request_for(call) for call in loaded.calls] == [body]


def test_the_context_is_read_from_the_prompt() -> None:
    assert _call(_prompt(world={"epoch": "war"})).context()["world"] == {"epoch": "war"}


def test_a_prompt_without_context_is_refused() -> None:
    with pytest.raises(CaptureError, match="case_a"):
        _call("NPC_ID=mira\n").context()


def test_settings_that_change_during_a_capture_are_refused() -> None:
    first = (_call(_prompt()), {**_SHARED, "prompt": _prompt()})
    second = (_call(_prompt(), key="case_b"), {**_SHARED, "system": "other rules", "prompt": _prompt()})
    with pytest.raises(CaptureError, match="case_b.*system"):
        _capture(first, second)


def test_an_empty_capture_is_refused() -> None:
    with pytest.raises(CaptureError, match="no prompts"):
        _capture()


def test_a_capture_without_any_search_results_is_refused() -> None:
    prompt = _prompt(retrieved_context=[])
    with pytest.raises(CaptureError, match="search index"):
        _capture((_call(prompt), {**_SHARED, "prompt": prompt}))


def test_a_first_meeting_is_clean() -> None:
    call = _call(_prompt())
    check_clean(call)
    assert call.context()["recent_session_turns"] == []


def test_earlier_chat_in_the_prompt_is_refused() -> None:
    with pytest.raises(CaptureError, match="earlier chat"):
        check_clean(_call(_prompt(recent_session_turns=["player: hi"])))


def test_another_case_player_in_the_prompt_is_refused() -> None:
    with pytest.raises(CaptureError, match="player_00000000bb"):
        check_clean(_call(_prompt(retrieved_context=[{"id": "player_00000000bb"}])))
