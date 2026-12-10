"""
Layer: tests
Purpose: One to-do PDF holds every reply still to label, by stable id; dictated labels for it are stored per batch.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from llm_lab import __main__ as cli
from llm_lab.golden_labels import LabelError, read_labels
from llm_lab.labels_todo import item_id, split_todo_rows
from tests.unit.llm_lab.test_golden_snapshot import _write_replies, lab  # noqa: F401  (lab is a fixture)


def _batches(lab: Path, *numbers: int) -> None:  # noqa: F811
    _write_replies(lab)
    for number in numbers:
        assert cli.main(["review-pdf", "--batch", str(number)]) == 0


def _dictate(lab: Path, rows: list[dict[str, object]]) -> Path:  # noqa: F811
    path = lab / "todo_labels.jsonl"
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return path


def _last_source(lab: Path) -> str:  # noqa: F811
    return cli._RENDERED[-1]  # type: ignore[attr-defined]


def _boxes(source: str) -> list[str]:
    return [line.removeprefix(r"\begin{example}{").split("}")[0] for line in source.splitlines()
            if line.startswith(r"\begin{example}")]


def test_the_todo_lists_every_unlabelled_reply_of_every_batch_by_stable_id(lab: Path) -> None:  # noqa: F811
    _batches(lab, 3, 4)
    assert cli.main(["save-todo", str(_dictate(lab, [{"item": "3.1", "verdict": "pass"}])), "--confirmed"]) == 0
    assert cli.main(["todo-pdf"]) == 0
    boxes = _boxes(_last_source(lab))
    assert "3.1" not in boxes
    assert boxes[:2] == ["3.2", "3.3"]
    assert "4.30" in boxes
    assert len(boxes) == 59


def test_save_todo_stores_each_label_under_its_own_batch_key(lab: Path) -> None:  # noqa: F811
    _batches(lab, 3, 4)
    rows = [{"item": "3.5", "verdict": "pass"}, {"item": "4.2", "verdict": "fail", "failed": ["voice"], "reason": "flat"}]
    assert cli.main(["save-todo", str(_dictate(lab, rows)), "--confirmed"]) == 0
    batch3 = json.loads((lab / "golden" / "batch_03.json").read_text())
    batch4 = json.loads((lab / "golden" / "batch_04.json").read_text())
    stored = {label.key: label for label in read_labels(lab / "golden" / "labels_v2.jsonl")}
    assert stored[batch3["5"]].verdict == "pass"
    assert stored[batch4["2"]].failed == ("voice",)


def test_one_bad_row_stores_nothing_from_any_batch(lab: Path, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: F811
    _batches(lab, 3, 4)
    rows = [{"item": "3.5", "verdict": "pass"}, {"item": "4.2", "verdict": "fail"}]
    assert cli.main(["save-todo", str(_dictate(lab, rows)), "--confirmed"]) == 1
    assert "must name the failed questions" in capsys.readouterr().err
    assert not (lab / "golden" / "labels_v2.jsonl").exists()


def test_without_confirmed_nothing_is_stored(lab: Path) -> None:  # noqa: F811
    _batches(lab, 3)
    assert cli.main(["save-todo", str(_dictate(lab, [{"item": "3.1", "verdict": "pass"}]))]) == 0
    assert not (lab / "golden" / "labels_v2.jsonl").exists()


def test_an_item_of_a_batch_that_does_not_exist_is_refused(lab: Path, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: F811
    _batches(lab, 3)
    assert cli.main(["save-todo", str(_dictate(lab, [{"item": "9.1", "verdict": "pass"}])), "--confirmed"]) == 1
    assert "batch 9" in capsys.readouterr().err


def test_nothing_left_to_label_builds_no_pdf(lab: Path, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: F811
    _batches(lab, 3)
    rows = [{"item": f"3.{n}", "verdict": "pass"} for n in range(1, 31)]
    assert cli.main(["save-todo", str(_dictate(lab, rows)), "--confirmed"]) == 0
    before = len(cli._RENDERED)  # type: ignore[attr-defined]
    assert cli.main(["todo-pdf"]) == 0
    assert len(cli._RENDERED) == before  # type: ignore[attr-defined]
    assert "nothing left to label" in capsys.readouterr().out


def test_split_rows_groups_by_batch_and_keeps_the_rest_of_each_row() -> None:
    rows = [{"item": "3.12", "verdict": "pass"}, {"item": "4.1", "verdict": "pass", "reason": "ok"}]
    assert split_todo_rows(rows) == {3: [{"number": 12, "verdict": "pass"}],
                                     4: [{"number": 1, "verdict": "pass", "reason": "ok"}]}


@pytest.mark.parametrize("bad", [{"verdict": "pass"}, {"item": "12", "verdict": "pass"}, {"item": "3.x", "verdict": "pass"}])
def test_split_rows_refuses_a_row_without_a_batch_dot_number_item(bad: dict[str, object]) -> None:
    with pytest.raises(LabelError, match="item"):
        split_todo_rows([bad])


def test_item_id_is_batch_dot_number() -> None:
    from llm_lab.golden_snapshot import read_snapshot

    item = read_snapshot(Path(cli.__file__).parent / "golden" / "batch_04_scenes.jsonl")[6]
    assert item_id(item) == "4.7"
