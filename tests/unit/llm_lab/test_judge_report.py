"""
Module: test_judge_report
Layer: tests
Purpose: Agreement uses only clear human labels and keeps missing verdicts visible.
Dependencies: llm_lab.judge_report, llm_lab.judge, llm_lab.golden_labels
Used by: pytest
"""

from __future__ import annotations

import pytest

from llm_lab.golden_labels import GoldenLabel
from llm_lab.judge import Verdict
from llm_lab.judge_report import agreement


def _verdict(case: int, passed: bool | None) -> Verdict:
    return Verdict(
        key=f"case_{case}:x#r0", judge="m", digest="d", view="reply", prompt_sha="s",
        passed=passed, reason="", problem=None if passed is not None else "cut_off", seconds=2.0,
    )


def _label(case: int, verdict: str) -> GoldenLabel:
    return GoldenLabel.model_validate({"key": f"case_{case}:x#r0", "verdict": verdict, "reason": ""})


def test_agreement_counts_both_kinds_of_error_separately() -> None:
    labels = [_label(1, "pass"), _label(2, "pass"), _label(3, "fail"), _label(4, "fail")]
    result = agreement([_verdict(1, True), _verdict(2, False), _verdict(3, False), _verdict(4, False)], labels)
    assert (result.scored, result.too_strict, result.too_lenient) == (4, 1, 0)
    assert result.kappa == pytest.approx(0.5)


def test_unclear_labels_and_missing_verdicts_are_not_scored() -> None:
    labels = [_label(1, "pass"), _label(2, "unsure"), _label(3, "bad rule"), _label(4, "fail")]
    result = agreement([_verdict(1, True), _verdict(2, True), _verdict(3, True), _verdict(4, None)], labels)
    assert (result.scored, result.no_verdict) == (1, 1)
    assert result.kappa is None


def test_judge_report_does_not_touch_sys_path_or_evals() -> None:
    from pathlib import Path

    import llm_lab.judge_report as module

    source = Path(module.__file__).read_text(encoding="utf-8")
    assert "sys.path" not in source
    assert "calibration_records" not in source
    assert "from calibration import" not in source


def test_judge_report_uses_lab_kappa() -> None:
    import llm_lab.agreement as lab
    import llm_lab.judge_report as module

    assert module.cohens_kappa is lab.cohens_kappa
    assert module.kappa_interval is lab.kappa_interval
