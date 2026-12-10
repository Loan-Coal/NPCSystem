"""
Layer: tests
Purpose: Written targets are frozen as their own batch under text-derived keys, so a label stays tied to the exact
    text judged even after the target is rewritten; the registry of to-do ids is append-only and checked.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from llm_lab import __main__ as cli
from llm_lab.golden_snapshot import read_snapshot
from llm_lab.target_batch import target_key
from llm_lab.todo_registry import (
    RegistryError, assign_ids, read_registry, registry_problems, write_registry,
)
from tests.unit.llm_lab.test_golden_snapshot import _write_replies, lab  # noqa: F401  (lab is a fixture)
from tests.unit.llm_lab.test_labels_todo import _dictate, _id_of

_Lab = Path


def _rewrite_first_target(lab: _Lab) -> tuple[str, str]:  # noqa: F811
    example = next(iter(cli._ladders()[0].values()))
    path = lab / "training" / "dialogue_ladders.yaml"
    text = path.read_text(encoding="utf-8")
    new = "A rewritten target reply."
    assert example.target.npc_response in text
    path.write_text(text.replace(example.target.npc_response, new, 1), encoding="utf-8", newline="\n")
    return example.id, new


def test_target_batch_freezes_every_target_under_an_opus_key(lab: _Lab, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: F811
    examples = cli._ladders()[0]
    assert cli.main(["target-batch"]) == 0
    assert "batch 3: 67 targets" in capsys.readouterr().out
    keys = json.loads((lab / "golden" / "batch_03.json").read_text())
    items = read_snapshot(lab / "golden" / "batch_03_scenes.jsonl")
    assert [item.number for item in items] == list(range(1, 68))
    assert list(keys.values()) == [target_key(example) for example in examples.values()]
    first = items[0]
    assert "@opus-" in first.key and first.model == "opus" and first.request_sha == "written"
    assert first.reply == next(iter(examples.values())).target.npc_response


def test_target_batch_takes_the_number_after_the_highest_batch(lab: _Lab, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: F811
    _write_replies(lab)
    assert cli.main(["review-pdf", "--batch", "3"]) == 0
    assert cli.main(["review-pdf", "--batch", "4"]) == 0
    assert cli.main(["target-batch"]) == 0
    assert "batch 5: 67 targets" in capsys.readouterr().out


def test_a_second_target_batch_writes_nothing(lab: _Lab, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: F811
    assert cli.main(["target-batch"]) == 0
    before = sorted(path.name for path in (lab / "golden").iterdir())
    capsys.readouterr()
    assert cli.main(["target-batch"]) == 0
    assert "no new targets" in capsys.readouterr().out
    assert sorted(path.name for path in (lab / "golden").iterdir()) == before


def test_a_rewritten_target_is_alone_in_the_next_batch_and_the_old_label_stays_covered(
    lab: _Lab, capsys: pytest.CaptureFixture[str]  # noqa: F811
) -> None:
    assert cli.main(["target-batch"]) == 0
    assert cli.main(["todo-pdf"]) == 0
    old_key = json.loads((lab / "golden" / "batch_03.json").read_text())["1"]
    rows = [{"item": _id_of(lab, "3.1"), "verdict": "fail", "failed": ["voice"], "reason": "flat"}]
    assert cli.main(["save-todo", str(_dictate(lab, rows)), "--confirmed"]) == 0
    scene, new_text = _rewrite_first_target(lab)
    capsys.readouterr()
    assert cli.main(["target-batch"]) == 0
    assert "batch 4: 1 targets" in capsys.readouterr().out
    (item,) = read_snapshot(lab / "golden" / "batch_04_scenes.jsonl")
    assert item.scene == scene and item.reply == new_text and item.key != old_key
    assert read_snapshot(lab / "golden" / "batch_03_scenes.jsonl")[0].key == old_key
    assert cli.main(["check-golden"]) == 0


def test_target_batch_reports_a_scene_it_cannot_freeze(lab: _Lab, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: F811
    from llm_lab.target_batch import target_batch

    examples, _, _ = cli._ladders()
    assert target_batch(lab / "golden", examples, {}) == 1
    assert "no batch built" in capsys.readouterr().err
    assert list((lab / "golden").iterdir()) == []


def test_assign_ids_keeps_old_ids_and_numbers_new_items_above_them() -> None:
    from llm_lab.golden_snapshot import SnapshotItem

    def item(batch: int, number: int) -> SnapshotItem:
        return SnapshotItem(batch=batch, number=number, key=f"k{batch}{number}", scene="s", model="m", npc_name="n",
                            player="p", reply="r", facts={}, context={}, request_sha="x", scene_sha="y")

    old = {4: (3, 1)}
    new = assign_ids(old, [item(3, 1), item(3, 2), item(4, 1)])
    assert new[4] == (3, 1) and sorted(new) == [4, 5, 6]
    assert set(new.values()) == {(3, 1), (3, 2), (4, 1)}


def test_the_registry_refuses_a_write_that_changes_an_existing_id(tmp_path: Path) -> None:
    path = tmp_path / "todo_ids.json"
    write_registry(path, {1: (3, 1), 2: (3, 2)})
    before = path.read_bytes()
    with pytest.raises(RegistryError, match="id 1"):
        write_registry(path, {1: (3, 2), 2: (3, 1)})
    with pytest.raises(RegistryError, match="id 2"):
        write_registry(path, {1: (3, 1)})
    assert path.read_bytes() == before and read_registry(path) == {1: (3, 1), 2: (3, 2)}
    assert [p.name for p in tmp_path.iterdir()] == ["todo_ids.json"]


def test_a_malformed_registry_is_a_problem(tmp_path: Path) -> None:
    path = tmp_path / "todo_ids.json"
    path.write_text('{"1": "three"}', encoding="utf-8")
    with pytest.raises(RegistryError):
        read_registry(path)
    assert "bad entry" in registry_problems(path, {(3, 1)})[0]


def test_check_golden_names_registry_entries_that_point_nowhere_or_twice(
    lab: _Lab, capsys: pytest.CaptureFixture[str]  # noqa: F811
) -> None:
    assert cli.main(["target-batch"]) == 0
    assert cli.main(["todo-pdf"]) == 0
    assert cli.main(["check-golden"]) == 0
    path = lab / "golden" / "todo_ids.json"
    registry = json.loads(path.read_text(encoding="utf-8"))
    registry["500"] = "9.9"
    registry["501"] = registry["1"]
    path.write_text(json.dumps(registry), encoding="utf-8")
    capsys.readouterr()
    assert cli.main(["check-golden"]) == 1
    err = capsys.readouterr().err
    assert "id 500 points at 9.9" in err and "ids 1 and 501 both point at" in err


def test_review_and_save_labels_accept_any_existing_batch_and_refuse_others(
    lab: _Lab, capsys: pytest.CaptureFixture[str]  # noqa: F811
) -> None:
    assert cli.main(["target-batch"]) == 0
    assert cli.main(["review-pdf", "--batch", "3"]) == 0
    capsys.readouterr()
    assert cli.main(["review-pdf", "--batch", "9"]) == 1
    assert "batch 9" in capsys.readouterr().err
    assert cli.main(["save-labels", str(_dictate(lab, [{"number": 1, "verdict": "pass"}])), "--batch", "9"]) == 1
    assert "batch 9" in capsys.readouterr().err
    row = {"number": 1, "verdict": "pass"}
    assert cli.main(["save-labels", str(_dictate(lab, [row])), "--batch", "3", "--confirmed"]) == 0
