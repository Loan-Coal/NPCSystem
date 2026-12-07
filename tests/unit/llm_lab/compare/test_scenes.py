"""
Module: test_scenes
Layer: tests
Purpose: Captured prompts become scenes, and any difference between replay and the engine is named.
"""

from __future__ import annotations

from typing import Any

import pytest

from llm_lab.capture import Capture, CapturedCall
from llm_lab.compare.scenes import replay_differences, scenes_from_capture
from llm_lab.replay import Scene, build_request

_CONTEXT: dict[str, Any] = {
    "npc": {"profile": {"name": "Berta", "voice_descriptor": "Dry as hay."}}, "npc_known_events": [],
    "recent_session_turns": [], "world": {"epoch": "war"},
}


def _capture(**changes: Any) -> Capture:
    scene = Scene(key="case_a", npc_id="berta", player_id="p", player_message="Wool?", context=_CONTEXT)
    body = {**build_request(scene, "qwen2.5:7b"), "keep_alive": "30m", **changes}
    call = CapturedCall(**scene.model_dump(exclude={"context"}), prompt=body.pop("prompt"))
    return Capture(engine_sha="abc", captured_at="now", request=body, calls=(call,), skipped=())


def test_a_captured_prompt_becomes_the_scene_it_came_from() -> None:
    [scene] = scenes_from_capture(_capture())
    assert (scene.key, scene.npc_id, scene.player_message) == ("case_a", "berta", "Wool?")
    assert scene.context == _CONTEXT


def test_replay_matches_the_engine_when_only_the_model_and_its_unloading_differ() -> None:
    assert replay_differences(_capture(model="other")) == []


@pytest.mark.parametrize(
    ("changes", "expected"),
    [({"system": "old rules"}, "system"), ({"options": {"num_predict": 150}}, "options"), ({"think": True}, "think")],
)
def test_a_changed_setting_is_named(changes: dict[str, Any], expected: str) -> None:
    assert replay_differences(_capture(**changes)) == [expected]


def test_a_changed_prompt_names_its_case() -> None:
    capture = _capture()
    edited = capture.calls[0].model_copy(update={"prompt": capture.calls[0].prompt + "NEW_RULE=1"})
    assert replay_differences(capture.model_copy(update={"calls": (edited,)})) == ["prompt of case_a"]
