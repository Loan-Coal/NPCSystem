"""
Layer: tests
Purpose: One to-do PDF holds every reply still to label, by blind stable integer id; dictated labels for it are
    stored per batch under the exact text that was judged.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from llm_lab import __main__ as cli
from llm_lab.golden_labels import LabelError, read_labels
from llm_lab.labels_todo import item_id, split_todo_rows
from tests.unit.llm_lab.test_golden_snapshot import _write_replies, lab  # noqa: F401  (lab is a fixture)

_Lab = Path


def _batches(lab: _Lab, *numbers: int) -> None:  # noqa: F811
    _write_replies(lab)
    for number in numbers:
        assert cli.main(["review-pdf", "--batch", str(number)]) == 0


def _dictate(lab: _Lab, rows: Sequence[Mapping[str, Any]]) -> Path:  # noqa: F811
    path = lab / "todo_labels.jsonl"
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return path


def _last_source() -> str:
    return str(cli._RENDERED[-1])  # type: ignore[attr-defined]


def _boxes(source: str) -> list[str]:
    return [line.removeprefix(r"\begin{example}{").split("}")[0] for line in source.splitlines()
            if line.startswith(r"\begin{example}")]


def _registry(lab: _Lab) -> dict[str, str]:  # noqa: F811
    registry: dict[str, str] = json.loads((lab / "golden" / "todo_ids.json").read_text(encoding="utf-8"))
    return registry


def _id_of(lab: _Lab, position: str) -> int:  # noqa: F811
    return next(int(key) for key, value in _registry(lab).items() if value == position)


def test_the_todo_lists_every_unlabelled_reply_in_id_order(lab: _Lab) -> None:  # noqa: F811
    _batches(lab, 3, 4)
    assert cli.main(["todo-pdf"]) == 0
    assert _boxes(_last_source()) == [str(n) for n in range(1, 61)]
    assert sorted(_registry(lab).values()) == sorted(f"{b}.{n}" for b in (3, 4) for n in range(1, 31))


def test_ids_survive_labelling_and_run_again_unchanged(lab: _Lab) -> None:  # noqa: F811
    _batches(lab, 3, 4)
    assert cli.main(["todo-pdf"]) == 0
    before = _registry(lab)
    labelled = _id_of(lab, "3.1")
    assert cli.main(["save-todo", str(_dictate(lab, [{"item": labelled, "verdict": "pass"}])), "--confirmed"]) == 0
    assert cli.main(["todo-pdf"]) == 0
    boxes = _boxes(_last_source())
    assert str(labelled) not in boxes and len(boxes) == 59
    assert boxes == [str(n) for n in range(1, 61) if n != labelled]
    assert _registry(lab) == before


def test_new_items_get_higher_ids_and_old_ids_never_change(lab: _Lab) -> None:  # noqa: F811
    _batches(lab, 3)
    assert cli.main(["todo-pdf"]) == 0
    before = _registry(lab)
    assert cli.main(["review-pdf", "--batch", "4"]) == 0
    assert cli.main(["todo-pdf"]) == 0
    after = _registry(lab)
    assert {key: after[key] for key in before} == before
    assert sorted(int(key) for key in after) == list(range(1, 61))
    assert all(after[str(n)].startswith("4.") for n in range(31, 61))


def test_ids_interleave_the_batches(lab: _Lab) -> None:  # noqa: F811
    _batches(lab, 3, 4)
    assert cli.main(["todo-pdf"]) == 0
    first = {_registry(lab)[str(n)].split(".")[0] for n in range(1, 11)}
    assert first == {"3", "4"}


def test_ids_are_the_same_on_every_machine(lab: _Lab) -> None:  # noqa: F811
    _batches(lab, 3, 4)
    assert cli.main(["todo-pdf"]) == 0
    first = _registry(lab)
    (lab / "golden" / "todo_ids.json").unlink()
    assert cli.main(["todo-pdf"]) == 0
    assert _registry(lab) == first


def test_save_todo_maps_ids_to_the_right_batch_keys(lab: _Lab) -> None:  # noqa: F811
    _batches(lab, 3, 4)
    assert cli.main(["todo-pdf"]) == 0
    in_three, in_four = _id_of(lab, "3.5"), _id_of(lab, "4.2")
    rows: list[dict[str, Any]] = [{"item": in_three, "verdict": "pass"},
            {"item": str(in_four), "verdict": "fail", "failed": ["voice"], "reason": "flat"}]
    assert cli.main(["save-todo", str(_dictate(lab, rows)), "--confirmed"]) == 0
    batch3 = json.loads((lab / "golden" / "batch_03.json").read_text())
    batch4 = json.loads((lab / "golden" / "batch_04.json").read_text())
    stored = {label.key: label for label in read_labels(lab / "golden" / "labels_v2.jsonl")}
    assert stored[batch3["5"]].verdict == "pass"
    assert stored[batch4["2"]].failed == ("voice",)


def test_an_unknown_id_is_refused_by_name_and_nothing_is_stored(
    lab: _Lab, capsys: pytest.CaptureFixture[str]  # noqa: F811
) -> None:
    _batches(lab, 3)
    assert cli.main(["todo-pdf"]) == 0
    rows = [{"item": 1, "verdict": "pass"}, {"item": 999, "verdict": "pass"}]
    assert cli.main(["save-todo", str(_dictate(lab, rows)), "--confirmed"]) == 1
    assert "999" in capsys.readouterr().err
    assert not (lab / "golden" / "labels_v2.jsonl").exists()


def test_one_bad_row_stores_nothing_from_any_batch(lab: _Lab, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: F811
    _batches(lab, 3, 4)
    assert cli.main(["todo-pdf"]) == 0
    rows = [{"item": _id_of(lab, "3.5"), "verdict": "pass"}, {"item": _id_of(lab, "4.2"), "verdict": "fail"}]
    assert cli.main(["save-todo", str(_dictate(lab, rows)), "--confirmed"]) == 1
    assert "must name the failed questions" in capsys.readouterr().err
    assert not (lab / "golden" / "labels_v2.jsonl").exists()


def test_without_confirmed_nothing_is_stored(lab: _Lab) -> None:  # noqa: F811
    _batches(lab, 3)
    assert cli.main(["todo-pdf"]) == 0
    assert cli.main(["save-todo", str(_dictate(lab, [{"item": 1, "verdict": "pass"}]))]) == 0
    assert not (lab / "golden" / "labels_v2.jsonl").exists()


def test_nothing_left_to_label_builds_no_pdf(lab: _Lab, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: F811
    _batches(lab, 3)
    assert cli.main(["todo-pdf"]) == 0
    rows = [{"item": n, "verdict": "pass"} for n in range(1, 31)]
    assert cli.main(["save-todo", str(_dictate(lab, rows)), "--confirmed"]) == 0
    before = len(cli._RENDERED)  # type: ignore[attr-defined]
    assert cli.main(["todo-pdf"]) == 0
    assert len(cli._RENDERED) == before  # type: ignore[attr-defined]
    assert "nothing left to label" in capsys.readouterr().out


def test_the_todo_does_not_reveal_the_source_of_a_reply(lab: _Lab) -> None:  # noqa: F811
    _batches(lab, 3)
    assert cli.main(["target-batch"]) == 0
    assert cli.main(["todo-pdf"]) == 0
    source = _last_source().lower()
    assert "opus" not in source and "qwen" not in source and "from small models" not in source
    assert "(12, " not in source and "3.12" not in source


def test_split_rows_groups_by_batch_and_keeps_the_rest_of_each_row() -> None:
    registry = {7: (3, 12), 8: (4, 1)}
    rows: list[dict[str, Any]] = [{"item": 7, "verdict": "pass"}, {"item": "8", "verdict": "pass", "reason": "ok"}]
    assert split_todo_rows(rows, registry) == {3: [{"number": 12, "verdict": "pass"}],
                                               4: [{"number": 1, "verdict": "pass", "reason": "ok"}]}


@pytest.mark.parametrize("bad", [{"verdict": "pass"}, {"item": "3.12", "verdict": "pass"}, {"item": True, "verdict": "pass"},
                                 {"item": 99, "verdict": "pass"}])
def test_split_rows_refuses_a_row_without_a_known_integer_item(bad: dict[str, object]) -> None:
    with pytest.raises(LabelError, match="item"):
        split_todo_rows([bad], {7: (3, 12)})


def test_item_id_is_the_registry_integer() -> None:
    from llm_lab.golden_snapshot import read_snapshot

    item = read_snapshot(Path(cli.__file__).parent / "golden" / "batch_04_scenes.jsonl")[6]
    assert item_id(item, {(4, 7): 17}) == "17"
    with pytest.raises(LabelError, match="batch 4 #7"):
        item_id(item, {})
