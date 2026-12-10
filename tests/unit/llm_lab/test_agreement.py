"""Pins llm_lab.agreement to the same maths as evals/calibration.py."""

from __future__ import annotations

import pytest
from calibration import BOOTSTRAP_RESAMPLES as EVALS_RESAMPLES
from calibration import BOOTSTRAP_SEED as EVALS_SEED
from calibration import UndefinedKappaError
from calibration import cohens_kappa as evals_kappa
from calibration import kappa_interval as evals_interval
from calibration_records import CalibrationLabel

from llm_lab import agreement

_PERFECT = ([True, True, False, False, True, False], [True, True, False, False, True, False])
_CHANCE = ([True, True, False, False], [True, False, True, False])
_INVERTED = ([True, True, False, False, True, False], [False, False, True, True, False, True])


def _rows(scorer: list[bool], human: list[bool]) -> list[CalibrationLabel]:
    return [
        CalibrationLabel(
            record_id=f"case{i}:0", scorer="llm_lab", output_text="", scorer_verdict=s, pre_label=None,
            pre_labeller_model="", human_verdict=h, adjudicated_at=None, notes="",
        )
        for i, (s, h) in enumerate(zip(scorer, human))
    ]


@pytest.mark.parametrize(("labels", "expected"), [(_PERFECT, 1.0), (_CHANCE, 0.0), (_INVERTED, -1.0)])
def test_cohens_kappa_matches_evals(labels: tuple[list[bool], list[bool]], expected: float) -> None:
    rows = _rows(*labels)
    assert agreement.cohens_kappa(rows) == pytest.approx(evals_kappa(rows))
    assert agreement.cohens_kappa(rows) == pytest.approx(expected)


def test_cohens_kappa_needs_two_rows() -> None:
    with pytest.raises(ValueError):
        agreement.cohens_kappa(_rows([True], [True]))


def test_cohens_kappa_all_one_side_is_undefined() -> None:
    with pytest.raises((ValueError, UndefinedKappaError)):
        agreement.cohens_kappa(_rows([True, True, True], [True, True, True]))


def test_kappa_interval_matches_evals() -> None:
    rows = _rows(*_INVERTED[:1], [True, False, False, True, True, False])
    ours = agreement.kappa_interval(rows, 200, 7)
    theirs = evals_interval(rows, 200, 7)
    assert (ours.lo, ours.hi) == (theirs.lo, theirs.hi)


def test_kappa_interval_needs_two_rows() -> None:
    with pytest.raises(ValueError):
        agreement.kappa_interval(_rows([True], [True]), 10, 1)


def test_bootstrap_constants_unchanged() -> None:
    assert agreement.BOOTSTRAP_RESAMPLES == EVALS_RESAMPLES
    assert agreement.BOOTSTRAP_SEED == EVALS_SEED
