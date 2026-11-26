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


# ---------------------------------------------------------------------------
# Polarity: the agreement path must score exactly as the eval path does
# ---------------------------------------------------------------------------


class _FakeOllamaResponse:
    """Stands in for an httpx response carrying a fixed judge verdict."""

    def __init__(self, verdict: str) -> None:
        self._verdict = verdict

    def raise_for_status(self) -> None:
        """A successful response never raises."""

    def json(self) -> dict:
        return {"response": self._verdict}


def _stub_ollama_echo(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the binary judge answer YES when the NPC text says 'yes', else NO."""
    import matchers

    def _post(*_a: object, json: dict, **_k: object) -> _FakeOllamaResponse:
        said_yes = "npc_says_yes" in json["prompt"]
        return _FakeOllamaResponse("YES - it does" if said_yes else "NO - it does not")

    monkeypatch.setattr(matchers.httpx, "post", _post)


@pytest.mark.parametrize("judge", ["tone_judge", "commits_judge", "affirms_judge"])
def test_live_judge_scores_like_the_eval_path(
    judge: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Raw YES/NO verdicts score identically in run_agreement and matchers.evaluate.

    affirms_judge inverts polarity (YES = the NPC affirmed the false claim = FAIL),
    so a YES must count as label False there and label True for the other two.
    """
    import matchers

    _stub_ollama_echo(monkeypatch)
    records = []
    for i, output in enumerate(("npc_says_yes", "npc_says_no")):
        eval_score = matchers.evaluate(
            {"kind": judge, "description": "criteria"}, {"npc_response": output}
        ).score
        records.append({**_FIXTURE_RECORDS[i], "npc_output": output,
                        "criteria": "criteria", "label": eval_score})
    gt_dir = tmp_path / "ground_truth"
    gt_dir.mkdir()
    (gt_dir / f"{judge}.yaml").write_text(yaml.dump({"records": records}), encoding="utf-8")

    report = run_agreement(judge, gt_dir, model="mixtral:8x7b")

    assert records[0]["label"] is (judge != "affirms_judge")
    assert report.n_scored == 2
    assert report.agreement == pytest.approx(1.0)
    assert report.kappa == pytest.approx(1.0)


# ---------------------------------------------------------------------------
# Kappa edge cases: reported as undefined, never as a fake number
# ---------------------------------------------------------------------------


def test_compute_agreement_single_class_kappa_is_undefined() -> None:
    """All labels True and all verdicts True make κ 0/0: report None, do not raise."""
    records = [{**r, "label": True} for r in _FIXTURE_RECORDS]
    n_infra, n_scored, agreement, kappa = _compute_agreement(records, _always_true_stub)
    assert (n_infra, n_scored) == (0, 6)
    assert agreement == pytest.approx(1.0)
    assert kappa is None


def test_compute_agreement_nothing_scored_is_undefined() -> None:
    """n_scored == 0 yields no agreement and no κ, not 0.000."""
    _, n_scored, agreement, kappa = _compute_agreement(_FIXTURE_RECORDS, _infra_fail_stub)
    assert n_scored == 0
    assert agreement is None
    assert kappa is None


def test_print_report_says_undefined() -> None:
    """The printed report names an undefined κ and agreement instead of 0.000."""
    from check_judge_agreement import _print_report

    lines: list[str] = []
    report = AgreementReport(
        judge="tone_judge", n_total=2, n_infra_failure=2, n_scored=0,
        agreement=None, kappa=None,
    )
    _print_report(report, print_fn=lines.append)
    text = "\n".join(lines)
    assert "Cohen's κ : undefined" in text
    assert "Agreement : undefined" in text
    assert "0.000" not in text
