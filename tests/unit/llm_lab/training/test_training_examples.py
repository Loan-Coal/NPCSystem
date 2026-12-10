"""
Module: test_training_examples
Layer: tests
Purpose: Training examples match the engine's context, stay out of the test worlds, and obey the checkable rules.
Dependencies: json, pytest, llm_lab.training
Used by: pytest
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from llm_lab import training
from llm_lab.replay import Scene, build_request, load_scenes
from llm_lab.training import __main__ as command
from llm_lab.training.checks import find_problems
from llm_lab.training.examples import Example, load_examples, load_worlds, to_scene

_FOLDER = Path(training.__file__).parent
_EVAL_RUN = _FOLDER.parents[1] / "evals" / "generations" / "k3_61b01dad_negadv" / "outputs.jsonl"
_WORLDS = load_worlds(_FOLDER / "worlds.yaml")
_PILOT = load_examples(_FOLDER / "dialogue_pilot.yaml")


def _example(reply: str, example_id: str = "one", **changes: Any) -> Example:
    raw = {"id": example_id, "split": "train", "source": "opus", "tests": "t", "npc": "corwin_ashe", "player": "Who was it?", "target": {"npc_response": reply}}
    return Example.model_validate(raw | changes)


def _problems(*examples: Example) -> list[str]:
    return find_problems(examples, {example.id: to_scene(example, _WORLDS) for example in examples})


def test_the_pilot_has_different_examples_without_findings() -> None:
    assert len({example.id for example in _PILOT}) == len(_PILOT) == 32
    assert _problems(*_PILOT) == []


@pytest.mark.parametrize(
    ("reply", "finding"),
    [
        ("One. Two things. Three. Four.", "more than 3 sentences"),
        ("It was old Marten, I think.", "'Marten' is not in the context"),
        ("I saw forty boats.", "'forty' is not in the context"),
    ],
)
def test_a_bad_target_is_found(reply: str, finding: str) -> None:
    assert finding in " / ".join(_problems(_example(reply)))


@pytest.mark.parametrize("action", ["propose_trade", "claim_completion"])
def test_an_action_the_scene_does_not_allow_is_found(action: str) -> None:
    target = {"npc_response": "Aye.", "action": {"type": action, "target_id": "x"}}
    assert len(_problems(_example("", target=target))) == 1


def test_names_from_the_context_are_allowed() -> None:
    assert _problems(_example("Someone rowed up to the Grey Gull.")) == []


def test_wording_shared_by_three_replies_is_found() -> None:
    replies = [_example("Mind the stairs going down.", str(n)) for n in range(3)]
    assert "3 replies share 'mind the stairs going'" in _problems(*replies)
    assert _problems(*replies[:2]) == []


def test_contexts_have_the_shape_of_recorded_ones() -> None:
    recorded = load_scenes(_EVAL_RUN)[0].context
    for example in _PILOT:
        context = to_scene(example, _WORLDS).context
        assert set(context) - {"active_negotiation"} == set(recorded)
        assert set(context["npc"]) == set(recorded["npc"])
        assert set(context["world"]) == set(recorded["world"])
        assert set(context["npc"]["profile"]) <= set(recorded["npc"]["profile"])


def test_training_and_test_worlds_share_no_npc() -> None:
    tested = {scene.npc_id for scene in load_scenes(_EVAL_RUN)}
    names = {scene.context["npc"]["profile"]["name"] for scene in load_scenes(_EVAL_RUN)}
    for world in _WORLDS.values():
        assert not tested & set(world.npcs)
        assert not names & {npc.name for npc in world.npcs.values()}


def test_the_engine_prompt_carries_relation_rumour_chat_and_trade() -> None:
    stock = [{"id": "i", "name": "Old Rope", "type": "rope", "price": 18}]
    example = _example(
        "Aye.", npc="brannoc_tull", relation=(-40, 5, -35), chat=["player: A", "npc: B"], stock=stock,
        trade={"item_id": "i", "current_offer": 12},
    )
    prompt = build_request(to_scene(example, _WORLDS), "m")["prompt"]
    for part in ("STANDING=HOSTILE", "HEARSAY_1=They say the lighthouse", "MY_ACCOUNT_1=The Grey Gull", '"npc: B"',
                 '"center_price":18', '"name":"Old Rope"'):
        assert part in prompt


def test_an_unknown_npc_is_refused() -> None:
    with pytest.raises(KeyError, match="nobody"):
        to_scene(_example("Aye.", npc="nobody"), _WORLDS)


def test_a_trade_for_an_item_that_is_not_in_stock_is_refused() -> None:
    with pytest.raises(ValueError, match="not in stock"):
        to_scene(_example("Aye.", trade={"item_id": "i", "current_offer": 1}), _WORLDS)


def test_a_misspelt_field_is_refused() -> None:
    with pytest.raises(ValidationError):
        _example("Aye.", chatt=[])


def test_the_document_shows_the_whole_output() -> None:
    target = {
        "npc_response": "Aye.", "relation_deltas": {"trust": -4}, "mood_update": "warm",
        "action": {"type": "claim_completion", "target_id": "q1"}, "learned_facts": ["It rains"],
        "facial_expression": {"type": "smile", "intensity": 20},
    }
    example = _example("", target=target, quest={"quest_id": "q1", "title": "Oil run", "status": "accepted"})
    scenes: dict[str, Scene] = {example.id: to_scene(example, _WORLDS)}
    source = command.build_document([example], scenes)
    for shown in ("trust -4", "mood: warm", "smile 20", "claim completion (q1)", "learned: It rains", "Oil run"):
        assert shown in source


def test_no_pdf_is_built_when_a_check_fails(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(command, "load_examples", lambda _path: [_example("It was old Marten.")])
    monkeypatch.setattr(command, "compile_pdf", lambda *_args: pytest.fail("built a PDF"))
    assert command.main() == 1
    assert "Marten" in capsys.readouterr().err


def test_targets_are_complete_json_outputs() -> None:
    fields = set(json.loads(_PILOT[0].target.model_dump_json()))
    assert fields == {"npc_response", "relation_deltas", "mood_update", "action", "facial_expression", "learned_facts"}


def test_an_example_can_change_the_world_and_the_memories() -> None:
    memory = {"content": "The roof fell last week.", "age": "recent"}
    scene = to_scene(
        _example("Aye.", epoch="plague", conditions=["fever_in_town"], memories=[memory]), _WORLDS
    )
    assert (scene.context["world"]["epoch"], scene.context["world"]["active_conditions"]) == ("plague", ["fever_in_town"])
    assert [m["content"] for m in scene.context["npc"]["memories"]] == ["The roof fell last week."]


def test_without_changes_the_world_and_memories_stay() -> None:
    scene = to_scene(_example("Aye."), _WORLDS)
    assert scene.context["world"]["epoch"] == "age_of_peace"
    assert len(scene.context["npc"]["memories"]) == 1
