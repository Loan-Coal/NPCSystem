"""
Module: test_golden_labels
Layer: tests
Purpose: Dictated labels are validated against their batch before anything is stored.
Dependencies: llm_lab.golden_labels
Used by: pytest
"""

from __future__ import annotations

import pytest

from llm_lab.golden_labels import LabelError, check_labels

_BATCH = {1: "case_a#r0", 2: "case_b#r1"}


def test_valid_labels_carry_the_record_key() -> None:
    labels = check_labels([{"number": 2, "verdict": "bad rule", "reason": "two rules"}], _BATCH, set())
    assert (labels[0].key, labels[0].verdict, labels[0].reason) == ("case_b#r1", "bad rule", "two rules")


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ([{"number": 3, "verdict": "pass"}], "not in this batch"),
        ([{"number": 1, "verdict": "pass"}, {"number": 1, "verdict": "fail"}], "twice"),
        ([{"number": 1, "verdict": "maybe"}], "verdict"),
        ([{"verdict": "pass"}], "number"),
    ],
)
def test_bad_rows_are_refused(rows: list[dict[str, object]], message: str) -> None:
    with pytest.raises(LabelError, match=message):
        check_labels(rows, _BATCH, set())


def test_an_already_stored_example_is_refused() -> None:
    with pytest.raises(LabelError, match="already"):
        check_labels([{"number": 1, "verdict": "pass"}], _BATCH, {"case_a#r0"})


def test_a_spoiled_example_can_be_marked_as_not_blind() -> None:
    labels = check_labels([{"number": 1, "verdict": "fail", "blind": False}, {"number": 2, "verdict": "pass"}], _BATCH, set())
    assert [label.blind for label in labels] == [False, True]


def test_named_problems_are_stored_with_a_fail() -> None:
    labels = check_labels([{"number": 1, "verdict": "fail", "problems": ["invents", "voice"]}], _BATCH, set())
    assert labels[0].problems == ("invents", "voice")


@pytest.mark.parametrize(
    "row",
    [
        {"number": 1, "verdict": "pass", "problems": ["invents"]},
        {"number": 1, "verdict": "fail", "problems": ["boring"]},
    ],
)
def test_a_pass_with_a_problem_or_an_unknown_problem_is_refused(row: dict[str, object]) -> None:
    with pytest.raises(LabelError, match="problem"):
        check_labels([row], _BATCH, set())


def test_a_seven_question_label_keeps_the_failed_questions() -> None:
    rows = [{"number": 1, "verdict": "fail", "failed": ["certainty", "voice"], "reason": "sure of a rumour"}]
    labels = check_labels(rows, _BATCH, set(), need_failed=True)
    assert labels[0].failed == ("certainty", "voice")


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ({"number": 1, "verdict": "pass", "failed": ["facts"]}, "cannot list"),
        ({"number": 1, "verdict": "fail", "failed": ["tone"]}, "failed"),
        ({"number": 1, "verdict": "fail"}, "name the failed questions"),
    ],
)
def test_seven_question_rows_are_refused_when_inconsistent(row: dict[str, object], message: str) -> None:
    with pytest.raises(LabelError, match=message):
        check_labels([row], _BATCH, set(), need_failed=True)
