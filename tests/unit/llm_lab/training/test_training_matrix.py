"""
Layer: tests
Purpose: One player line expands to several NPCs and contexts, each with good and bad replies.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from llm_lab import training
from llm_lab.replay import build_request
from llm_lab.training import __main__ as command
from llm_lab.training.checks import find_problems
from llm_lab.training.examples import load_examples, load_worlds, to_scene
from llm_lab.training.matrix import load_matrix

_FOLDER = Path(training.__file__).parent
_WORLDS = load_worlds(_FOLDER / "worlds.yaml")
_SMALL = """
- id: ship
  split: train
  source: opus
  player: "what happened?"
  variants:
    - id: cold
      npc: corwin_ashe
      tests: t
      target: {npc_response: "Ask someone else."}
      rejected:
        - {like: warm, flaw: ignores_context, note: n}
    - id: warm
      npc: corwin_ashe
      tests: t
      relation: [30, 0, 20]
      news: [{account: "The bell rang twice."}]
      target: {npc_response: "Sit... I heard the bell."}
      rejected:
        - {reply: "Nothing.", flaw: no_answer, note: n}
"""


def _load(tmp_path: Path, text: str):  # type: ignore[no-untyped-def]
    path = tmp_path / "matrix.yaml"
    path.write_text(text, encoding="utf-8")
    return load_matrix(path)


def test_variants_share_the_player_line_and_can_borrow_a_bad_reply(tmp_path: Path) -> None:
    cold, warm = _load(tmp_path, _SMALL)
    assert (cold.id, warm.id) == ("ship_cold", "ship_warm")
    assert cold.player == warm.player == "what happened?"
    assert cold.rejected[0].reply == warm.target.npc_response


def test_borrowing_from_an_unknown_variant_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="nobody"):
        _load(tmp_path, _SMALL.replace("like: warm", "like: nobody"))


def test_a_bad_reply_is_written_or_borrowed_but_not_both(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="either"):
        _load(tmp_path, _SMALL.replace("like: warm", "like: warm, reply: x"))


def test_a_variant_can_replace_what_the_npc_knows(tmp_path: Path) -> None:
    prompts = [build_request(to_scene(example, _WORLDS), "m")["prompt"] for example in _load(tmp_path, _SMALL)]
    assert "rowing boat" in prompts[0] and "The bell rang twice." not in prompts[0]
    assert "rowing boat" not in prompts[1] and "The bell rang twice." in prompts[1]


def test_an_ellipsis_does_not_end_a_sentence(tmp_path: Path) -> None:
    long = _SMALL.replace("Sit... I heard the bell.", "Well... now... let me see... aye. It rang. Twice?")
    examples = _load(tmp_path, long)
    assert not [p for p in find_problems(examples, {e.id: to_scene(e, _WORLDS) for e in examples}) if "sentences" in p]


def test_the_document_shows_why_each_reply_is_bad(tmp_path: Path) -> None:
    examples = _load(tmp_path, _SMALL)
    source = command.build_document(examples, {e.id: to_scene(e, _WORLDS) for e in examples})
    assert "Bad (no answer): Nothing." in source


def test_the_written_matrix_has_no_findings() -> None:
    examples = load_matrix(_FOLDER / "dialogue_matrix.yaml")
    scenes = {example.id: to_scene(example, _WORLDS) for example in examples}
    assert len(scenes) == len(examples)
    assert find_problems(examples, scenes) == []
    assert all(len(example.rejected) >= 2 for example in examples)
    assert all(bad.reply != example.target.npc_response for example in examples for bad in example.rejected)


def test_the_boundary_ladders_have_no_findings() -> None:
    examples = load_matrix(_FOLDER / "dialogue_ladders.yaml")
    scenes = {example.id: to_scene(example, _WORLDS) for example in examples}
    assert len(scenes) == len(examples) == 67
    assert find_problems(examples, scenes) == []
    assert all(len(example.rejected) >= 2 for example in examples)
    assert all(bad.reply != example.target.npc_response for example in examples for bad in example.rejected)


def test_all_example_files_together_have_no_findings() -> None:
    examples = [
        *load_matrix(_FOLDER / "dialogue_matrix.yaml"),
        *load_matrix(_FOLDER / "dialogue_ladders.yaml"),
        *load_examples(_FOLDER / "dialogue_pilot.yaml"),
    ]
    assert find_problems(examples, {example.id: to_scene(example, _WORLDS) for example in examples}) == []
