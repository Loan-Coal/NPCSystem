"""Layer: tests.

Purpose: pin T49.4c — the modules evals still need live outside evals/judging/, with no import left behind.
"""

from __future__ import annotations

import importlib
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
MOVED = (
    "judge_config",
    "judge_identity",
    "verdict_sources",
    "headline_refusal",
    "scorer_trust_policy",
    "instrument_gate",
    "criteria_rendering",
)
_IMPORT = re.compile(r"^\s*(from|import) +judging\b")


def test_no_import_of_judging_outside_the_package() -> None:
    """RED anchor: nothing in evals/, e2e/ or scripts/ outside evals/judging imports `judging`."""
    offenders = []
    for root in ("evals", "e2e", "scripts"):
        for path in (REPO / root).rglob("*.py"):
            if path.parent == REPO / "evals" / "judging":
                continue
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if _IMPORT.match(line):
                    offenders.append(f"{path.relative_to(REPO)}:{n}")
    assert offenders == []


@pytest.mark.parametrize("name", MOVED)
def test_moved_module_lives_in_evals(name: str) -> None:
    """Each moved module exists at evals/<name>.py and no longer under evals/judging/."""
    assert (REPO / "evals" / f"{name}.py").is_file()
    assert not (REPO / "evals" / "judging" / f"{name}.py").exists()
    assert importlib.import_module(name).__file__ == str(REPO / "evals" / f"{name}.py")


def test_discover_generation_models_finds_the_engine_models() -> None:
    """With the moved _repo_root(), the generator models are found (empty means the check silently passes)."""
    judge_config = importlib.import_module("judge_config")
    assert judge_config._repo_root() == REPO
    assert judge_config.discover_generation_models() != ()


def test_pairwise_agreement_counts_pairs_and_skips_none() -> None:
    """Votes (T,T,F) give 1 agreeing of 3 pairs; None votes contribute no pairs."""
    from stats.panel_agreement import pairwise_agreement

    result = pairwise_agreement([[True, True, False], [True, None, None]])
    assert (result.agreeing_pairs, result.total_pairs) == (1, 3)
    assert result.rate == pytest.approx(1 / 3)


def test_pairwise_agreement_without_pairs_has_no_rate() -> None:
    """No comparable pair yields a None rate and CI."""
    from stats.panel_agreement import pairwise_agreement

    result = pairwise_agreement([[True, None]])
    assert (result.total_pairs, result.rate, result.ci_low, result.ci_high) == (0, None, None, None)


@pytest.mark.parametrize(
    ("score", "polarity", "expected"),
    [(True, "pass_on_yes", True), (False, "pass_on_yes", False), (False, "pass_on_no", True),
     (True, "pass_on_no", False), (None, "pass_on_yes", False), (None, "pass_on_no", False)],
)
def test_apply_polarity(score: bool | None, polarity: str, expected: bool) -> None:
    """Polarity maps raw YES/NO to pass/fail; an inconclusive score never passes."""
    from stats.panel_agreement import apply_polarity

    assert apply_polarity(score, polarity) is expected


def test_panel_metrics_uses_panel_agreement() -> None:
    """panel_metrics scores with the very functions and types stats.panel_agreement defines, not copies."""
    from stats import panel_agreement, panel_metrics

    for name in ("AgreementResult", "PanelScoredRecord", "apply_polarity", "pairwise_agreement"):
        assert getattr(panel_metrics, name) is getattr(panel_agreement, name)
