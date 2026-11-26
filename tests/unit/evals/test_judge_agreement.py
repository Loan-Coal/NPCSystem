"""
Module: test_judge_agreement
Layer: test (unit)
Purpose: Verify check_judge_agreement kappa computation and agreement report
         on a ~6-record fixture with a stub judge; also verifies Opus refusal
         (DEC-336, T31.4b).
Dependencies: pytest, yaml, check_judge_agreement, matchers (JudgeResult)
Used by: pytest (make check)
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from check_judge_agreement import (
    AgreementReport,
    OpusModelError,
    _compute_agreement,
    run_agreement,
)
from matchers import JudgeResult

# ---------------------------------------------------------------------------
# Shared fixture: 6 records, alternating labels True/False/True/False/True/False
# ---------------------------------------------------------------------------

_FIXTURE_RECORDS: list[dict] = [
    {
        "record_id": f"fix:{i}",
        "player_message": f"player_{i}",
        "npc_output": f"npc_output_{i}",
        "criteria": f"criteria_{i}",
        "label": i % 2 == 0,  # True, False, True, False, True, False
        "labeller": "human",
        "note": "",
    }
    for i in range(6)
]
# labels: [T, F, T, F, T, F] — 3 True, 3 False


def _ground_truth_stub(criteria: str, npc_output: str) -> JudgeResult:
    """Perfect stub: returns the fixture's label for each npc_output."""
    idx = int(npc_output.split("_")[-1])
    return JudgeResult(score=idx % 2 == 0)


def _always_true_stub(criteria: str, npc_output: str) -> JudgeResult:
    return JudgeResult(score=True)


def _infra_fail_stub(criteria: str, npc_output: str) -> JudgeResult:
    return JudgeResult(score=None, error="infra_failure")


# ---------------------------------------------------------------------------
# _compute_agreement
# ---------------------------------------------------------------------------


def test_compute_agreement_perfect_kappa() -> None:
    """Perfect agreement with 3T/3F labels → κ = 1.0."""
    n_infra, n_scored, agreement, kappa = _compute_agreement(
        _FIXTURE_RECORDS, _ground_truth_stub
    )
    assert n_infra == 0
    assert n_scored == 6
    assert agreement == pytest.approx(1.0)
    assert kappa == pytest.approx(1.0)


def test_compute_agreement_always_true_kappa() -> None:
    """Judge always returns True with 3T/3F ground truth.

    TP=3, FP=3, FN=0, TN=0 → po=0.5, pe=0.5 → κ=0.
    """
    n_infra, n_scored, agreement, kappa = _compute_agreement(
        _FIXTURE_RECORDS, _always_true_stub
    )
    assert n_infra == 0
    assert n_scored == 6
    assert agreement == pytest.approx(0.5)
    assert kappa == pytest.approx(0.0)


def test_compute_agreement_infra_failures_excluded() -> None:
    """Infra failures (score=None) are counted separately and excluded from kappa."""
    n_infra, n_scored, agreement, kappa = _compute_agreement(
        _FIXTURE_RECORDS, _infra_fail_stub
    )
    assert n_infra == 6
    assert n_scored == 0


# ---------------------------------------------------------------------------
# run_agreement
# ---------------------------------------------------------------------------


def test_run_agreement_with_perfect_stub(tmp_path: Path) -> None:
    """run_agreement returns AgreementReport with κ=1.0 when stub is perfect."""
    gt_dir = tmp_path / "ground_truth"
    gt_dir.mkdir()
    (gt_dir / "tone_judge.yaml").write_text(
        yaml.dump({"records": _FIXTURE_RECORDS}), encoding="utf-8"
    )
    report = run_agreement(
        "tone_judge", gt_dir, judge_fn=_ground_truth_stub, model="mixtral:8x7b"
    )
    assert isinstance(report, AgreementReport)
    assert report.judge == "tone_judge"
    assert report.n_total == 6
    assert report.n_scored == 6
    assert report.agreement == pytest.approx(1.0)
    assert report.kappa == pytest.approx(1.0)


def test_run_agreement_limit_truncates_records(tmp_path: Path) -> None:
    """--limit N restricts processing to the first N records."""
    gt_dir = tmp_path / "ground_truth"
    gt_dir.mkdir()
    (gt_dir / "tone_judge.yaml").write_text(
        yaml.dump({"records": _FIXTURE_RECORDS}), encoding="utf-8"
    )
    report = run_agreement(
        "tone_judge", gt_dir, limit=3, judge_fn=_ground_truth_stub, model="mixtral:8x7b"
    )
    assert report.n_total == 3
    assert report.n_scored == 3


def test_run_agreement_opus_model_refused(tmp_path: Path) -> None:
    """Opus judge models are refused with OpusModelError before any scoring."""
    gt_dir = tmp_path / "ground_truth"
    gt_dir.mkdir()
    (gt_dir / "tone_judge.yaml").write_text(
        yaml.dump({"records": _FIXTURE_RECORDS}), encoding="utf-8"
    )
    with pytest.raises(OpusModelError, match="opus"):
        run_agreement(
            "tone_judge", gt_dir, judge_fn=_ground_truth_stub, model="claude-opus-4-5"
        )
