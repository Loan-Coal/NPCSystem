"""
Layer: tests
Purpose: Every training example records its split and source, and `validate` reports problems in files.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from llm_lab import training
from llm_lab.training.examples import Example, load_examples
from llm_lab.training.matrix import load_matrix

_FOLDER = Path(training.__file__).parent
_CLI_TIMEOUT_S = 180  # only stops a hang: the command takes 6-8 s, and far longer on a busy machine
_FILES = [_FOLDER / name for name in ("dialogue_matrix.yaml", "dialogue_ladders.yaml", "dialogue_pilot.yaml")]
_GROUP = {
    "id": "ship", "split": "validation", "source": "owner", "player": "what happened?",
    "variants": [
        {"id": "a", "npc": "corwin_ashe", "tests": "t", "target": {"npc_response": "Ask someone else."}, "rejected": []},
        {"id": "b", "npc": "corwin_ashe", "tests": "t", "target": {"npc_response": "Sit down."}, "rejected": []},
    ],
}
_EXAMPLE = {"id": "one", "split": "train", "source": "opus", "tests": "t", "npc": "corwin_ashe", "player": "Hi",
            "target": {"npc_response": "Ask someone else."}}


def _write(tmp_path: Path, data: object) -> Path:
    path = tmp_path / "file.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


def _validate(*paths: Path) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            [sys.executable, "-m", "llm_lab.training", "validate", *map(str, paths)],
            capture_output=True, text=True, cwd=_FOLDER.parents[1], check=False, timeout=_CLI_TIMEOUT_S,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("`validate` did not finish: it should only check, never build PDFs")


@pytest.mark.parametrize("field", ["split", "source"])
def test_a_group_without_the_field_is_refused(tmp_path: Path, field: str) -> None:
    group = {key: value for key, value in _GROUP.items() if key != field}
    with pytest.raises(ValidationError, match=rf"(?s){field}.*Field required"):
        load_matrix(_write(tmp_path, [group]))


@pytest.mark.parametrize("field", ["split", "source"])
def test_an_example_without_the_field_is_refused(field: str) -> None:
    raw = {key: value for key, value in _EXAMPLE.items() if key != field}
    with pytest.raises(ValidationError, match=rf"(?s){field}.*Field required"):
        Example.model_validate(raw)


@pytest.mark.parametrize(("field", "value"), [("split", "dev"), ("source", "gpt")])
def test_a_value_outside_the_set_is_refused(field: str, value: str) -> None:
    with pytest.raises(ValidationError, match=rf"(?s){field}.*Input should be"):
        Example.model_validate(_EXAMPLE | {field: value})


@pytest.mark.parametrize("split", ["train", "validation", "test"])
@pytest.mark.parametrize("source", ["opus", "owner", "play_session", "knudge"])
def test_every_listed_value_is_accepted(split: str, source: str) -> None:
    example = Example.model_validate(_EXAMPLE | {"split": split, "source": source})
    assert (example.split, example.source) == (split, source)


def test_the_matrix_copies_split_and_source_to_every_variant(tmp_path: Path) -> None:
    examples = load_matrix(_write(tmp_path, [_GROUP]))
    assert [(e.split, e.source) for e in examples] == [("validation", "owner")] * 2


def test_a_pilot_example_without_split_is_refused(tmp_path: Path) -> None:
    raw = {key: value for key, value in _EXAMPLE.items() if key != "split"}
    with pytest.raises(ValidationError, match="split"):
        load_examples(_write(tmp_path, [raw]))


def test_the_pilot_sets_the_fields_per_example(tmp_path: Path) -> None:
    other = _EXAMPLE | {"id": "two", "split": "test", "source": "knudge"}
    examples = load_examples(_write(tmp_path, [_EXAMPLE, other]))
    assert [(e.split, e.source) for e in examples] == [("train", "opus"), ("test", "knudge")]


@pytest.mark.parametrize("path", _FILES, ids=lambda p: p.name)
def test_every_existing_example_is_train_and_opus(path: Path) -> None:
    loader = load_examples if "pilot" in path.name else load_matrix
    examples = loader(path)
    assert examples
    assert {(e.split, e.source) for e in examples} == {("train", "opus")}


def test_validate_passes_the_three_files() -> None:
    result = _validate(*_FILES)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == ""


def test_validate_prints_one_line_per_problem_and_exits_1(tmp_path: Path) -> None:
    bad = [_EXAMPLE | {"id": "x", "target": {"npc_response": "It was old Marten, I think."}}]
    result = _validate(_write(tmp_path, bad))
    assert result.returncode == 1
    lines = (result.stdout + result.stderr).strip().splitlines()
    assert lines
    assert all(line.strip() for line in lines)
