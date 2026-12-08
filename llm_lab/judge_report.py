"""
Module: judge_report
Layer: tooling (llm_lab)
Purpose: Measure how well a judge agrees with the human labels.
Dependencies: pydantic, evals/calibration (kappa and its interval), llm_lab.golden_labels, llm_lab.judge
Used by: llm_lab.__main__
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from llm_lab.golden_labels import GoldenLabel
from llm_lab.judge import Verdict

# The modules in evals/ import each other by bare name, so that folder must be importable.
sys.path.append(str(Path(__file__).resolve().parent.parent / "evals"))

from calibration import BOOTSTRAP_RESAMPLES, BOOTSTRAP_SEED, cohens_kappa, kappa_interval  # noqa: E402
from calibration_records import CalibrationLabel  # noqa: E402

_MIN_PAIRS = 2


class Agreement(BaseModel):
    """One judge compared with the human labels."""

    model_config = ConfigDict(frozen=True)

    scored: int
    no_verdict: int
    too_strict: int
    too_lenient: int
    kappa: float | None
    kappa_low: float | None
    kappa_high: float | None
    mean_seconds: float


def agreement(verdicts: Sequence[Verdict], labels: Sequence[GoldenLabel]) -> Agreement:
    """Compare one judge's verdicts with the human labels.

    Args:
        verdicts: One judge and view.
        labels: Human labels; only "pass" and "fail" are compared.
    Returns:
        Error counts, and kappa with its interval where they are defined.
    """
    human = {label.key: label.verdict == "pass" for label in labels if label.verdict in ("pass", "fail")}
    wanted = [verdict for verdict in verdicts if verdict.key in human]
    pairs = [(v.key, v.passed, human[v.key]) for v in wanted if v.passed is not None]
    kappa, low, high = _kappa(pairs)
    return Agreement(
        scored=len(pairs),
        no_verdict=len(wanted) - len(pairs),
        too_strict=sum(truth and not passed for _, passed, truth in pairs),
        too_lenient=sum(passed and not truth for _, passed, truth in pairs),
        kappa=kappa,
        kappa_low=low,
        kappa_high=high,
        mean_seconds=sum(v.seconds for v in verdicts) / len(verdicts) if verdicts else 0.0,
    )


def _kappa(pairs: Sequence[tuple[str, bool, bool]]) -> tuple[float | None, float | None, float | None]:
    """Return kappa and its 95% interval, or Nones when everything falls on one side."""
    if len(pairs) < _MIN_PAIRS:
        return None, None, None
    rows = [
        CalibrationLabel(
            record_id=key, scorer="llm_lab", output_text="", scorer_verdict=passed, pre_label=None,
            pre_labeller_model="", human_verdict=truth, adjudicated_at=None, notes="",
        )
        for key, passed, truth in pairs
    ]
    try:
        interval = kappa_interval(rows, BOOTSTRAP_RESAMPLES, BOOTSTRAP_SEED)
        return cohens_kappa(rows), interval.lo, interval.hi
    except ValueError:
        return None, None, None
