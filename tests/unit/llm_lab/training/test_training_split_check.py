"""
Layer: tests
Purpose: `splits.yaml` assigns every world and line group to one split, and `check-split` catches any example that disagrees.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from llm_lab import training
from llm_lab.training.split_check import check_split

_FOLDER = Path(training.__file__).parent
_ROOT = _FOLDER.parents[1]
_CLI_TIMEOUT_S = 180  # only stops a hang: the command takes 6-8 s, and far longer on a busy machine
_SPLITS = _FOLDER / "splits.yaml"
_WORLDS = _FOLDER / "worlds.yaml"
_MATRICES = [_FOLDER / "dialogue_matrix.yaml", _FOLDER / "dialogue_ladders.yaml"]
_REAL_WORLDS = yaml.safe_load(_WORLDS.read_text(encoding="utf-8"))
_NPC = "corwin_ashe"  # lives in greywick


def _group(group_id: str, split: str = "train") -> dict[str, Any]:
    return {
        "id": group_id, "split": split, "source": "opus", "player": "what happened?",
        "variants": [{"id": "a", "npc": _NPC, "tests": "t", "target": {"npc_response": "Ask someone else."}, "rejected": []}],
    }


def _splits(**overrides: Any) -> dict[str, Any]:
    base = {
        "worlds": {"train": ["greywick", "karrow", "thornmere"], "validation": [], "test": [], "never_train": ["demo"]},
        "line_groups": {"train": ["ship"], "validation": ["boat"], "test": []},
    }
    return base | overrides


def _check(tmp_path: Path, files: list[list[dict[str, Any]]], splits: dict[str, Any], worlds: dict[str, Any] | None = None) -> list[str]:
    paths = []
    for number, groups in enumerate(files):
        paths.append(tmp_path / f"m{number}.yaml")
        paths[-1].write_text(yaml.safe_dump(groups), encoding="utf-8")
    (tmp_path / "splits.yaml").write_text(yaml.safe_dump(splits), encoding="utf-8")
    (tmp_path / "worlds.yaml").write_text(yaml.safe_dump(worlds or _REAL_WORLDS), encoding="utf-8")
    return check_split(paths, tmp_path / "splits.yaml", tmp_path / "worlds.yaml")


def test_consistent_files_have_no_problems(tmp_path: Path) -> None:
    assert _check(tmp_path, [[_group("ship")]], _splits()) == []


def test_an_example_whose_world_is_in_another_split_is_reported(tmp_path: Path) -> None:
    splits = _splits(worlds={"train": ["karrow", "thornmere"], "validation": ["greywick"], "test": [], "never_train": ["demo"]})
    problems = _check(tmp_path, [[_group("ship", "train")]], splits)
    assert any("greywick" in line and "ship" in line for line in problems)


def test_a_line_group_in_another_split_than_assigned_is_reported(tmp_path: Path) -> None:
    problems = _check(tmp_path, [[_group("ship", "validation")]], _splits())
    assert any("ship" in line for line in problems)


def test_a_line_group_spanning_two_splits_is_reported(tmp_path: Path) -> None:
    problems = _check(tmp_path, [[_group("ship", "train")], [_group("ship", "validation")]], _splits())
    assert any("ship" in line and "train" in line and "validation" in line for line in problems)


def test_a_line_group_assigned_to_two_splits_is_reported(tmp_path: Path) -> None:
    splits = _splits(line_groups={"train": ["ship"], "validation": ["ship"], "test": []})
    assert any("ship" in line for line in _check(tmp_path, [[_group("ship")]], splits))


def test_a_line_group_missing_from_splits_is_reported(tmp_path: Path) -> None:
    assert any("other" in line for line in _check(tmp_path, [[_group("other")]], _splits()))


def test_a_world_missing_from_splits_is_reported(tmp_path: Path) -> None:
    splits = _splits(worlds={"train": ["greywick", "karrow"], "validation": [], "test": [], "never_train": ["demo"]})
    assert any("thornmere" in line for line in _check(tmp_path, [[_group("ship")]], splits))


def test_an_example_in_the_demo_world_is_reported(tmp_path: Path) -> None:
    worlds = {"demo": _REAL_WORLDS["greywick"], "karrow": _REAL_WORLDS["karrow"], "thornmere": _REAL_WORLDS["thornmere"]}
    splits = _splits(worlds={"train": ["karrow", "thornmere"], "validation": [], "test": [], "never_train": ["demo"]})
    problems = _check(tmp_path, [[_group("ship")]], splits, worlds)
    assert any("demo" in line for line in problems)


def test_the_real_assignment_puts_the_three_worlds_in_train_and_the_demo_world_out() -> None:
    worlds = yaml.safe_load(_SPLITS.read_text(encoding="utf-8"))["worlds"]
    assert sorted(worlds["train"]) == ["greywick", "karrow", "thornmere"]
    assert worlds["validation"] == [] and worlds["test"] == []
    assert "demo" in worlds["never_train"]


def test_the_real_assignment_covers_every_world_and_line_group_once() -> None:
    splits = yaml.safe_load(_SPLITS.read_text(encoding="utf-8"))
    assigned = [name for names in splits["worlds"].values() for name in names]
    assert sorted(set(assigned) - {"demo"}) == sorted(_REAL_WORLDS)
    assert len(assigned) == len(set(assigned))
    groups = [g["id"] for path in _MATRICES for g in yaml.safe_load(path.read_text(encoding="utf-8"))]
    listed = [name for names in splits["line_groups"].values() for name in names]
    assert sorted(listed) == sorted(groups)


def _cli(*paths: Path) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            [sys.executable, "-m", "llm_lab.training", "check-split", *map(str, paths)],
            capture_output=True, text=True, cwd=_ROOT, check=False, timeout=_CLI_TIMEOUT_S,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("`check-split` did not finish: it should only check, never build PDFs")


def test_the_real_matrix_files_pass_check_split() -> None:
    result = _cli(*_MATRICES)
    assert (result.returncode, result.stdout) == (0, "")


def test_check_split_exits_1_and_names_the_problem(tmp_path: Path) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text(yaml.safe_dump([_group("not_in_splits_yaml")]), encoding="utf-8")
    result = _cli(bad)
    assert result.returncode == 1
    assert "not_in_splits_yaml" in result.stdout + result.stderr
