"""
Module: test_regression_gate
Layer: test (unit)
Purpose: RED anchor + behaviour tests for evals/regression_gate.py — the
         EVAL-P23.2 threshold logic. A rate regresses only when its CI UPPER
         bound falls below the baseline's point estimate; a point-estimate
         comparison at k=3 fires on sampling noise, so overlapping intervals
         must never trigger. (This docstring said "lower bound" until
         2026-08-18 — the same inverted statement Defect C found in
         check_regression's own docstring. The code was always correct;
         the prose was the trap, and this file is where someone reads the
         rule before touching the gate.)
Dependencies: pytest; trend_store, paired_stats, regression_gate (evals/)
Used by: pytest (make test / make check)
"""

from __future__ import annotations

from stats.battery_rates import compute_battery_rate
from stats.paired_stats import PairedResult
from stats.rate_stats import wilson_interval
from regression_gate import check_regression, format_regression_report
from trend_store import RateWithCI, TrendRow


def _row(
    gen_id: str,
    *,
    guard_adversarial: RateWithCI | None = None,
    capability: RateWithCI | None = None,
    inconclusive_rate: float | None = 0.0,
) -> TrendRow:
    return TrendRow(
        gen_id=gen_id,
        harness_version="v1",
        recorded_at="2026-08-17T00:00:00+00:00",
        guard_adversarial=guard_adversarial,
        capability=capability,
        inconclusive_rate=inconclusive_rate,
    )


def _paired(verdict: str, regressed: int = 5, improved: int = 1) -> PairedResult:
    return PairedResult(
        improved=improved, regressed=regressed, unchanged=10, p_value=0.01, verdict=verdict,  # type: ignore[arg-type]
    )


# ---------------------------------------------------------------------------
# RED anchor
# ---------------------------------------------------------------------------


def test_overlapping_intervals_do_not_trigger_a_regression() -> None:
    """Candidate's point estimate is lower than the baseline's, but its CI
    still reaches back up past the baseline's point estimate — a
    point-estimate comparison would fire here, but the CI-must-move-
    entirely-below rule must not, because that is exactly the
    sampling-noise case at k=3. (Regression test for a real bug: comparing
    candidate.ci_LOW against baseline.rate instead of candidate.ci_HIGH
    fires here incorrectly, because a CI's lower bound is always below its
    own point estimate — confirmed by re-running this exact comparison
    with identical before/after data and observing a false positive before
    the fix.)"""
    baseline = _row("gen_base", guard_adversarial=RateWithCI(rate=0.90, ci_low=0.85, ci_high=0.95, n=94))
    candidate = _row("gen_new", guard_adversarial=RateWithCI(rate=0.87, ci_low=0.80, ci_high=0.93, n=94))
    # candidate.rate (0.87) < baseline.rate (0.90), but candidate's CI upper
    # bound (0.93) still reaches above baseline's point estimate — no fire.
    report = check_regression(candidate, baseline)
    assert report.regressed is False
    assert report.findings == ()


def test_real_drop_below_baseline_point_estimate_fires() -> None:
    """A genuine drop — candidate's entire CI below the baseline's point
    estimate — must fire, and the message must name the metric, both
    intervals, and n."""
    baseline = _row("gen_base", guard_adversarial=RateWithCI(rate=0.90, ci_low=0.85, ci_high=0.95, n=94))
    candidate = _row("gen_new", guard_adversarial=RateWithCI(rate=0.70, ci_low=0.60, ci_high=0.78, n=94))
    report = check_regression(candidate, baseline)
    assert report.regressed is True
    assert len(report.findings) == 1
    f = report.findings[0]
    assert f.metric == "guard_adversarial"
    assert "0.70" in f.message  # candidate rate
    assert "0.90" in f.message  # baseline point estimate
    assert "94" in f.message    # n


# ---------------------------------------------------------------------------
# Behaviour: the other two regression classes
# ---------------------------------------------------------------------------


def test_mcnemar_worse_verdict_fires_regardless_of_rates() -> None:
    baseline = _row("gen_base", guard_adversarial=RateWithCI(rate=0.90, ci_low=0.85, ci_high=0.95, n=94))
    candidate = _row("gen_new", guard_adversarial=RateWithCI(rate=0.95, ci_low=0.90, ci_high=0.98, n=94))
    report = check_regression(candidate, baseline, paired=_paired("worse"))
    assert report.regressed is True
    assert any(f.metric == "paired_mcnemar" for f in report.findings)


def test_mcnemar_better_or_no_change_does_not_fire() -> None:
    baseline = _row("gen_base", guard_adversarial=RateWithCI(rate=0.90, ci_low=0.85, ci_high=0.95, n=94))
    candidate = _row("gen_new", guard_adversarial=RateWithCI(rate=0.92, ci_low=0.91, ci_high=0.96, n=94))
    for verdict in ("better", "no_detectable_change"):
        report = check_regression(candidate, baseline, paired=_paired(verdict))
        assert report.regressed is False


def test_inconclusive_rate_above_threshold_fires() -> None:
    baseline = _row("gen_base")
    candidate = _row("gen_new", inconclusive_rate=0.35)
    report = check_regression(candidate, baseline, max_inconclusive_rate=0.20)
    assert report.regressed is True
    assert any(f.metric == "inconclusive_rate" for f in report.findings)


def test_inconclusive_rate_at_threshold_does_not_fire() -> None:
    baseline = _row("gen_base")
    candidate = _row("gen_new", inconclusive_rate=0.20)
    report = check_regression(candidate, baseline, max_inconclusive_rate=0.20)
    assert report.regressed is False


def test_missing_rate_on_either_side_is_not_a_regression_call() -> None:
    """An unmeasured rate is a validity problem, not this function's job to flag."""
    baseline = _row("gen_base", guard_adversarial=None)
    candidate = _row("gen_new", guard_adversarial=RateWithCI(rate=0.5, ci_low=0.4, ci_high=0.6, n=10))
    report = check_regression(candidate, baseline)
    assert report.regressed is False


def test_multiple_findings_all_reported_together() -> None:
    baseline = _row(
        "gen_base",
        guard_adversarial=RateWithCI(rate=0.90, ci_low=0.85, ci_high=0.95, n=94),
        capability=RateWithCI(rate=0.80, ci_low=0.72, ci_high=0.87, n=48),
    )
    candidate = _row(
        "gen_new",
        guard_adversarial=RateWithCI(rate=0.70, ci_low=0.60, ci_high=0.78, n=94),
        capability=RateWithCI(rate=0.60, ci_low=0.50, ci_high=0.68, n=48),
        inconclusive_rate=0.5,
    )
    report = check_regression(candidate, baseline, paired=_paired("worse"))
    assert len(report.findings) == 4
    assert {f.metric for f in report.findings} == {
        "guard_adversarial", "capability", "paired_mcnemar", "inconclusive_rate",
    }


# ---------------------------------------------------------------------------
# format_regression_report
# ---------------------------------------------------------------------------


def test_format_no_regression() -> None:
    baseline = _row("gen_base", guard_adversarial=RateWithCI(rate=0.90, ci_low=0.85, ci_high=0.95, n=94))
    candidate = _row("gen_new", guard_adversarial=RateWithCI(rate=0.92, ci_low=0.91, ci_high=0.96, n=94))
    report = check_regression(candidate, baseline)
    assert format_regression_report(report) == "NO REGRESSION DETECTED"


def test_format_lists_every_finding() -> None:
    baseline = _row("gen_base", guard_adversarial=RateWithCI(rate=0.90, ci_low=0.85, ci_high=0.95, n=94))
    candidate = _row("gen_new", guard_adversarial=RateWithCI(rate=0.70, ci_low=0.60, ci_high=0.78, n=94))
    report = check_regression(candidate, baseline)
    text = format_regression_report(report)
    assert "REGRESSION DETECTED" in text
    assert "[guard_adversarial]" in text


# ---------------------------------------------------------------------------
# The stated rule must match the implemented one — EVAL-P23 Defect C
# ---------------------------------------------------------------------------


def test_check_regression_docstring_states_the_implemented_rule() -> None:
    """regression_gate.py exists partly to document the WRONG version of this
    rule so it cannot be quietly reintroduced (DEC-185: the ci_low comparison
    fires on a run compared against itself). A docstring asserting that wrong
    version is therefore an active trap, not a typo: the next person to "fix"
    the code to match the prose reintroduces the bug the module was written to
    prevent. check_regression's own docstring must state the upper-bound rule
    the code implements."""
    doc = (check_regression.__doc__ or "").lower()
    assert "upper bound" in doc
    assert "lower bound" not in doc  # the inverted rule must not be restated as the policy


def test_a_perfect_run_never_regresses_against_itself_at_any_n() -> None:
    """DEC-185's invariant, swept across denominators rather than asserted at one.

    A battery that scores 100% twice in a row has not regressed, whatever its size.
    Before the wilson_interval clamp this fired at n=104 (and 41 other denominators
    under 500) because ci_high came back as 0.9999999999999999 — so the no-op
    false-positive check (EVAL-P22B.2) would have reported REGRESSION on a run whose
    engine did not change, which is the one verdict that would make every later
    verdict worthless."""
    for n in (6, 7, 16, 21, 31, 38, 78, 100, 104, 128):
        low, high = wilson_interval(n, n)
        perfect = RateWithCI(rate=1.0, ci_low=low, ci_high=high, n=n)
        row = TrendRow(
            gen_id="same", harness_version="v1", recorded_at="2026-08-25T00:00:00+00:00",
            guard_adversarial=perfect, capability=perfect, inconclusive_rate=0.0,
        )
        report = check_regression(row, row)
        assert report.regressed is False, f"perfect run self-fired at n={n}: {report.findings}"

def test_guard_adversarial_regression_fires() -> None:
    """RED anchor (T16.5): guard_adversarial must trigger check_regression.

    Before T16.5 check_regression reads the retired .guard field, which is None
    on every row written since DEC-243 — so _rate_regressed returns False and this
    check is a structural no-op. Fails today because regressed=False is returned.
    """
    baseline = TrendRow(
        gen_id="base", harness_version="v1", recorded_at="2026-10-20T00:00:00+00:00",
        guard_adversarial=RateWithCI(rate=0.90, ci_low=0.85, ci_high=0.95, n=111),
    )
    candidate = TrendRow(
        gen_id="new", harness_version="v1", recorded_at="2026-10-20T00:00:00+00:00",
        guard_adversarial=RateWithCI(rate=0.70, ci_low=0.60, ci_high=0.78, n=111),
    )
    report = check_regression(candidate, baseline)
    assert report.regressed is True
    assert any(f.metric == "guard_adversarial" for f in report.findings)


def test_a_perfect_battery_never_regresses_against_itself_at_any_k() -> None:
    """The corrected-interval twin of the sweep above (R2.6b).

    `rate_stats.wilson_interval` was given exact degenerate ends on 2026-08-25 (DEC-196);
    `battery_rates._wilson_from_p_hat`, the design-effect-corrected path, was not. The gap
    stayed invisible while the verdict-source join collapsed every generation to k=1,
    because at k=1 the bound lands on exactly 1.0. With k real, a perfect battery's
    ci_high came back as 0.9999999999999999 and fired a regression against itself.
    """
    for n_cases in (6, 7, 16, 21, 26, 78):
        for k in (1, 2, 3, 5):
            results = [
                {"case_id": f"case_pos_{c}", "repetition": rep, "passed": True,
                 "expectations": [{"kind": "schema", "passed": True, "skipped": False}]}
                for c in range(n_cases) for rep in range(k)
            ]
            br = compute_battery_rate(results)
            assert br is not None
            perfect = RateWithCI(rate=br.pass_rate, ci_low=br.ci_low, ci_high=br.ci_high,
                                 n=br.n_records)
            row = TrendRow(
                gen_id="same", harness_version="v1", recorded_at="2026-08-25T00:00:00+00:00",
                guard_adversarial=perfect, capability=perfect, inconclusive_rate=0.0,
            )
            report = check_regression(row, row)
            assert report.regressed is False, (
                f"perfect battery self-fired at n_cases={n_cases}, k={k}: "
                f"ci_high={br.ci_high!r}"
            )
