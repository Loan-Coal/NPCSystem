"""
Layer: evals (eval harness — not part of src/)
Purpose: Per-scorer calibration reports with a headline confusion matrix
         (scorer_verdict vs human_verdict), Cohen's κ, a seeded cluster-bootstrap CI,
         and a Holm-Bonferroni companion interval. Prints one matrix per scorer — never
         a single aggregate. Called by `make eval-calibrate`.

NOTE: This file exceeds the 300-line limit (DEC-169). Split would be artificial because
      all functions form a single coherent calibration pipeline and are tightly coupled
      via shared data types (KappaCI, ScorerReport). ~650 lines after DEC-366 cleanup.
"""

from __future__ import annotations

import logging
import math
import random
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, NamedTuple, Sequence

from calibration_records import (
    LABELS_FILE,
    CalibrationLabel,
    read_calibration_labels,
)
from labelling.label_adequacy import check_label_adequacy
from stats.paired_stats import boundary_ci_note, is_boundary_ci
from judging.scorer_trust_policy import PUBLISH_THRESHOLD, check_publication

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

BOOTSTRAP_RESAMPLES: int = 2000
BOOTSTRAP_SEED: int = 42
CI_NOMINAL_ALPHA: float = 0.05
CI_LO_PERCENTILE: float = 0.025
CI_HI_PERCENTILE: float = 0.975
INTERVALS_PER_SCORER: int = 1  # headline κ CI per scorer in a run
IN_SCOPE_SCORERS: tuple[str, ...] = ("commits_judge", "tone_judge", "affirms_judge")

_logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------


class KappaCI(NamedTuple):
    """Bootstrap confidence interval for Cohen's κ with cluster metadata.

    Attributes:
        lo: 2.5th-percentile bootstrap κ (nominal 95% CI lower bound).
        hi: 97.5th-percentile bootstrap κ (nominal 95% CI upper bound).
        n_clusters: Number of unique case clusters in the resampled population.
        n_rows: Total adjudicated rows (= sum of cluster sizes).
        holm_lo: Holm-Bonferroni adjusted lower bound (α*=α/family_size); None when family_size=1.
        holm_hi: Holm-Bonferroni adjusted upper bound; None when family_size=1.
        holm_family_size: Number of simultaneous intervals in the calibration family; None when no adjustment.
    """

    lo: float
    hi: float
    n_clusters: int
    n_rows: int
    holm_lo: float | None = None
    holm_hi: float | None = None
    holm_family_size: int | None = None


@dataclass(frozen=True)
class ConfusionCounts:
    """TP/FP/FN/TN for one scorer against human verdicts.

    FP is the dangerous cell: the scorer said "pass" but the human said "fail".

    Attributes:
        n_excluded_drifted: Adjudicated rows left out of this matrix because
            needs_review is set — the content changed under the stored human
            verdict, so scoring it here would judge the machine's new output
            against the human's old verdict (EVAL-P19.0).
    """

    tp: int
    fp: int
    fn: int
    tn: int
    n_excluded_drifted: int = 0

    @property
    def n(self) -> int:
        """Total adjudicated rows included in the matrix (excludes drifted)."""
        return self.tp + self.fp + self.fn + self.tn


@dataclass(frozen=True)
class ScorerReport:
    """Full calibration report for one scorer.

    counts / kappa / kappa_lo / kappa_hi are the HEADLINE axis:
        scorer_verdict vs human_verdict (can I trust this scorer?).
    kappa_n_clusters: case clusters used in the headline bootstrap CI.
    """

    scorer: str
    counts: ConfusionCounts
    kappa: float
    kappa_lo: float
    kappa_hi: float
    kappa_n_clusters: int
    prec: float | None
    rec: float | None
    kappa_holm_lo: float | None = None
    kappa_holm_hi: float | None = None
    holm_family_size: int | None = None


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------


class UndefinedKappaError(ValueError):
    """Raised when Pe≈1 makes κ = (Po−Pe)/(1−Pe) a 0/0 form.

    This occurs when both raters agree so completely that there is no variance
    in their outputs — Pe=1 means chance agreement equals observed agreement,
    making κ undefined rather than 1.0.

    Attributes:
        pe: Expected agreement probability that triggered the error.
        tp: True positive cell count.
        fp: False positive cell count.
        fn: False negative cell count.
        tn: True negative cell count.
    """

    def __init__(self, pe: float, tp: int, fp: int, fn: int, tn: int) -> None:
        self.pe = pe
        self.tp = tp
        self.fp = fp
        self.fn = fn
        self.tn = tn
        super().__init__(
            f"κ undefined: Pe={pe:.6f} ≈ 1 "
            f"(tp={tp}, fp={fp}, fn={fn}, tn={tn})"
        )


# ---------------------------------------------------------------------------
# Core computations
# ---------------------------------------------------------------------------


def _adjudicated_rows(
    rows: Sequence[CalibrationLabel],
) -> tuple[list[CalibrationLabel], int]:
    """Split rows into (clean adjudicated rows, count excluded as drifted).

    A drifted row (needs_review=True) carries a human verdict recorded
    against text the scorer no longer produces — label_merge flags it rather
    than silently re-pointing the verdict at new content. Every calibration
    statistic must exclude it, on both the headline and secondary axis, or
    the human's old judgement gets scored against the machine's new output.

    Args:
        rows: CalibrationLabel rows (any adjudication state).
    Returns:
        (clean, n_excluded_drifted) — clean rows have human_verdict set and
        needs_review False; n_excluded_drifted counts adjudicated rows left
        out because needs_review was True.
    """
    adjudicated = [r for r in rows if r.human_verdict is not None]
    clean = [r for r in adjudicated if not r.needs_review]
    return clean, len(adjudicated) - len(clean)


def confusion_counts(rows: Sequence[CalibrationLabel]) -> ConfusionCounts:
    """Tally TP/FP/FN/TN — HEADLINE axis: scorer_verdict vs human_verdict.

    FP = scorer_verdict=True, human_verdict=False — the dangerous cell
    (scorer said pass, human said fail).

    Args:
        rows: CalibrationLabel rows (unadjudicated and drifted rows are skipped).
    Returns:
        ConfusionCounts from clean adjudicated rows, with n_excluded_drifted set.
    """
    adj, n_excluded_drifted = _adjudicated_rows(rows)
    tp = sum(1 for r in adj if r.scorer_verdict is True and r.human_verdict is True)
    fp = sum(1 for r in adj if r.scorer_verdict is True and r.human_verdict is False)
    fn = sum(1 for r in adj if r.scorer_verdict is False and r.human_verdict is True)
    tn = sum(1 for r in adj if r.scorer_verdict is False and r.human_verdict is False)
    return ConfusionCounts(tp=tp, fp=fp, fn=fn, tn=tn, n_excluded_drifted=n_excluded_drifted)


def precision(counts: ConfusionCounts) -> float | None:
    """TP / (TP + FP). Returns None when no positives were predicted (TP+FP=0).

    Args:
        counts: ConfusionCounts from confusion_counts().
    Returns:
        Precision in [0, 1], or None when the denominator is zero.
    """
    denom = counts.tp + counts.fp
    return counts.tp / denom if denom > 0 else None


def recall(counts: ConfusionCounts) -> float | None:
    """TP / (TP + FN). Returns None when no ground-truth positives exist (TP+FN=0).

    Args:
        counts: ConfusionCounts from confusion_counts().
    Returns:
        Recall in [0, 1], or None when the denominator is zero.
    """
    denom = counts.tp + counts.fn
    return counts.tp / denom if denom > 0 else None


def _kappa_from_matrix(tp: int, fp: int, fn: int, tn: int) -> float:
    """Compute Cohen's κ from a 2×2 confusion matrix.

    Args:
        tp: True positives.
        fp: False positives.
        fn: False negatives.
        tn: True negatives.
    Returns:
        κ in [-1, 1].
    Raises:
        UndefinedKappaError: When Pe≈1, making κ = (Po−Pe)/(1−Pe) a 0/0 form.
    """
    n = tp + fp + fn + tn
    po = (tp + tn) / n
    p_yes_a = (tp + fp) / n
    p_yes_b = (tp + fn) / n
    p_no_a = (fn + tn) / n
    p_no_b = (fp + tn) / n
    pe = p_yes_a * p_yes_b + p_no_a * p_no_b
    if abs(1.0 - pe) < 1e-12:
        raise UndefinedKappaError(pe=pe, tp=tp, fp=fp, fn=fn, tn=tn)
    return (po - pe) / (1.0 - pe)


def cohens_kappa(rows: Sequence[CalibrationLabel]) -> float:
    """Cohen's κ — HEADLINE axis: scorer_verdict vs human_verdict.

    κ = (Po - Pe) / (1 - Pe). Only adjudicated rows are used.

    Args:
        rows: CalibrationLabel rows with human_verdict set.
    Returns:
        κ in [-1, 1].
    Raises:
        ValueError: If fewer than 2 clean adjudicated rows are available
            (drifted rows do not count — see _adjudicated_rows).
    """
    adj, _ = _adjudicated_rows(rows)
    if len(adj) < 2:
        raise ValueError(f"cohens_kappa requires ≥2 adjudicated rows; got {len(adj)}")
    tp = sum(1 for r in adj if r.scorer_verdict is True and r.human_verdict is True)
    fp = sum(1 for r in adj if r.scorer_verdict is True and r.human_verdict is False)
    fn = sum(1 for r in adj if r.scorer_verdict is False and r.human_verdict is True)
    tn = sum(1 for r in adj if r.scorer_verdict is False and r.human_verdict is False)
    return _kappa_from_matrix(tp, fp, fn, tn)


def _extract_case_clusters(rows: list[CalibrationLabel]) -> list[list[CalibrationLabel]]:
    """Group rows by case_id (first ':'-delimited component of record_id).

    Preserves insertion order of first occurrence for stable iteration.

    Args:
        rows: Adjudicated CalibrationLabel rows.
    Returns:
        List of clusters; each cluster is all rows sharing the same case_id.
    """
    groups: dict[str, list[CalibrationLabel]] = {}
    for row in rows:
        case_id = row.record_id.split(":")[0]
        if case_id not in groups:
            groups[case_id] = []
        groups[case_id].append(row)
    return list(groups.values())


def _run_bootstrap_samples(
    clusters: list[list[CalibrationLabel]],
    kappa_fn: Callable[[list[CalibrationLabel]], float],
    resamples: int,
    rng: random.Random,
) -> tuple[list[float], int]:
    """Draw cluster bootstrap resamples; return (kappas, dropped_count).

    Each resample draws len(clusters) clusters with replacement, flattens to
    a row list, and calls kappa_fn. ValueError (degenerate Pe=1) increments
    dropped rather than aborting.
    """
    n = len(clusters)
    kappas: list[float] = []
    dropped = 0
    for _ in range(resamples):
        drawn = [clusters[rng.randrange(n)] for _ in range(n)]
        sample = [row for cluster in drawn for row in cluster]
        try:
            kappas.append(kappa_fn(sample))
        except ValueError:
            dropped += 1
    return kappas, dropped


def _holm_percentile_bounds(kappas: list[float], family_size: int) -> tuple[float, float]:
    """Return (holm_lo, holm_hi) from a sorted bootstrap distribution at α*=α/family_size."""
    total = len(kappas)
    alpha_adj = CI_NOMINAL_ALPHA / family_size
    holm_lo_idx = math.floor(total * (alpha_adj / 2.0))
    holm_hi_raw = math.ceil(total * (1.0 - alpha_adj / 2.0)) - 1
    holm_hi_idx = max(min(holm_hi_raw, total - 1), holm_lo_idx)
    return kappas[holm_lo_idx], kappas[holm_hi_idx]


def _bootstrap_percentile_ci(
    clusters: list[list[CalibrationLabel]],
    kappa_fn: Callable[[list[CalibrationLabel]], float],
    resamples: int,
    seed: int,
    caller: str,
    *,
    family_size: int = 1,
) -> tuple[float, float, float | None, float | None, int, int]:
    """Seeded cluster bootstrap CI; returns (lo, hi, holm_lo, holm_hi, n_clusters, n_rows).

    holm_lo/holm_hi use α*=α/family_size (Holm-Bonferroni); None when family_size=1.

    Args:
        clusters, kappa_fn, resamples, seed, caller: bootstrap parameters.
        family_size: Simultaneous-interval family size for Holm adjustment.
    Raises:
        ValueError: If all bootstrap samples were degenerate.
    """
    n_clusters = len(clusters)
    n_rows = sum(len(c) for c in clusters)
    kappas, dropped = _run_bootstrap_samples(clusters, kappa_fn, resamples, random.Random(seed))
    if dropped:
        _logger.warning(
            "%s: dropped %d of %d degenerate bootstrap samples (Pe=1) from CI",
            caller, dropped, resamples,
        )
    if not kappas:
        raise ValueError(f"{caller}: all {resamples} bootstrap samples were degenerate (Pe=1)")
    kappas.sort()
    total = len(kappas)
    lo_idx = math.floor(total * CI_LO_PERCENTILE)
    hi_idx = max(min(math.ceil(total * CI_HI_PERCENTILE) - 1, total - 1), lo_idx)
    holm_lo: float | None = None
    holm_hi: float | None = None
    if family_size > 1:
        holm_lo, holm_hi = _holm_percentile_bounds(kappas, family_size)
    return kappas[lo_idx], kappas[hi_idx], holm_lo, holm_hi, n_clusters, n_rows


def kappa_interval(
    rows: Sequence[CalibrationLabel],
    resamples: int,
    seed: int,
    *,
    family_size: int = 1,
) -> KappaCI:
    """Bootstrap 95% CI on κ — HEADLINE axis (scorer_verdict vs human_verdict).

    Resamples by **case cluster** (all rows sharing the same case_id prefix move
    together), correcting for intra-case correlation from repeated generations.
    Same rows + seed always produce the same bounds.

    When family_size > 1, also computes Holm-Bonferroni companion bounds at α*=α/family_size
    from the same bootstrap draw (no extra sampling cost).

    Args:
        rows: CalibrationLabel rows (unadjudicated rows are ignored).
        resamples: Number of bootstrap resamples.
        seed: RNG seed — fix it to keep the interval reproducible.
        family_size: Number of simultaneous intervals in the calibration family.
    Returns:
        KappaCI with lo, hi (95% bootstrap CI), n_clusters, n_rows, and optional Holm fields.
    Raises:
        ValueError: If fewer than 2 clean adjudicated rows (drifted rows
            excluded — see _adjudicated_rows) or all bootstrap samples degenerate.
    """
    adj, _ = _adjudicated_rows(rows)
    if len(adj) < 2:
        raise ValueError(f"kappa_interval requires ≥2 adjudicated rows; got {len(adj)}")
    clusters = _extract_case_clusters(adj)
    lo, hi, holm_lo, holm_hi, n_clusters, n_rows = _bootstrap_percentile_ci(
        clusters, cohens_kappa, resamples, seed, "kappa_interval", family_size=family_size
    )
    return KappaCI(
        lo=lo, hi=hi, n_clusters=n_clusters, n_rows=n_rows,
        holm_lo=holm_lo, holm_hi=holm_hi,
        holm_family_size=family_size if family_size > 1 else None,
    )


# ---------------------------------------------------------------------------
# Per-scorer report
# ---------------------------------------------------------------------------


def _build_scorer_report(
    scorer: str,
    counts: ConfusionCounts,
    kappa_val: float,
    kci: KappaCI,
    family_size: int,
) -> ScorerReport:
    """Assemble a ScorerReport from calibrate_scorer's computed pieces.

    Split out of calibrate_scorer purely to keep that function under the
    40-line cap — this is a plain field assembly, no new computation.
    """
    return ScorerReport(
        scorer=scorer,
        counts=counts,
        kappa=kappa_val,
        kappa_lo=kci.lo,
        kappa_hi=kci.hi,
        kappa_n_clusters=kci.n_clusters,
        prec=precision(counts),
        rec=recall(counts),
        kappa_holm_lo=kci.holm_lo,
        kappa_holm_hi=kci.holm_hi,
        holm_family_size=family_size if family_size > 1 else None,
    )


def calibrate_scorer(
    scorer: str,
    rows: Sequence[CalibrationLabel],
    *,
    family_size: int = 1,
) -> ScorerReport:
    """Full calibration report for one scorer: headline matrix, κ, and Holm CIs.

    Args:
        scorer, rows, family_size: scorer name, all rows (multi-scorer OK), Holm family size.
    Returns:
        ScorerReport, or raises ValueError if fewer than 2 adjudicated rows.
    """
    scorer_rows = [r for r in rows if r.scorer == scorer]
    counts = confusion_counts(scorer_rows)
    kappa_val = cohens_kappa(scorer_rows)
    kci = kappa_interval(scorer_rows, resamples=BOOTSTRAP_RESAMPLES, seed=BOOTSTRAP_SEED,
                         family_size=family_size)
    return _build_scorer_report(scorer, counts, kappa_val, kci, family_size)


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------


def _kappa_ci_str(lo: float, hi: float, n_clusters: int) -> str:
    """Return the CI display string, substituting a boundary note when lo==hi.

    Args:
        lo: Lower bound of the bootstrap CI.
        hi: Upper bound of the bootstrap CI.
        n_clusters: Number of clusters used in the bootstrap.
    Returns:
        Formatted string for the calibration report.
    """
    if is_boundary_ci(lo, hi):
        note: str = boundary_ci_note(n_clusters)
        return note
    return f"95% CI [{lo:.3f}, {hi:.3f}]"


def _print_headline_matrix(report: ScorerReport, print_fn) -> None:
    """Print the HEADLINE confusion matrix (scorer_verdict vs human_verdict)."""
    c = report.counts
    print_fn("  HEADLINE — scorer_verdict vs human_verdict:")
    print_fn("                       human=T   human=F")
    print_fn(
        f"    scorer=T             {c.tp:6d}    {c.fp:6d}"
        f"  ← FP: dangerous (scorer said pass, human said fail)"
    )
    print_fn(f"    scorer=F             {c.fn:6d}    {c.tn:6d}")
    prec_str = f"{report.prec:.3f}" if report.prec is not None else "undefined"
    rec_str = f"{report.rec:.3f}" if report.rec is not None else "undefined"
    print_fn(f"  Precision : {prec_str}   Recall : {rec_str}")
    headline_ci = _kappa_ci_str(report.kappa_lo, report.kappa_hi, report.kappa_n_clusters)
    refusal = check_publication(report.scorer, report.kappa, (report.kappa_lo, report.kappa_hi))
    if refusal is not None:
        print_fn(
            f"  Headline κ : REFUSED ({refusal.trust_level.value}) — {refusal.scorer} at "
            f"κ={refusal.kappa:.3f} [{refusal.interval[0]:.3f}, {refusal.interval[1]:.3f}] "
            f"does not meet docs/SCORER_TRUST_POLICY.md's publication threshold "
            f"(κ>={PUBLISH_THRESHOLD:.2f}); this rate must not be quoted in any report"
        )
    else:
        print_fn(f"  Headline κ : {report.kappa:.3f}  {headline_ci}  n_rows={c.n}  n_clusters={report.kappa_n_clusters}")
    if report.holm_family_size is not None and report.kappa_holm_lo is not None:
        alpha_adj = CI_NOMINAL_ALPHA / report.holm_family_size
        print_fn(f"  Headline κ Holm-adj [{report.kappa_holm_lo:.3f}, {report.kappa_holm_hi:.3f}]"
                 f"  (family={report.holm_family_size}, α*={alpha_adj:.4f})")


def _print_scorer_report(report: ScorerReport, print_fn=print) -> None:
    """Print one scorer's headline confusion matrix and κ value with bootstrap CI."""
    print_fn(f"\n{'=' * 62}")
    print_fn(f"Scorer: {report.scorer}  (n={report.counts.n})")
    print_fn(f"{'=' * 62}")
    if report.counts.n_excluded_drifted:
        print_fn(
            f"  ⚠ {report.counts.n_excluded_drifted} row(s) excluded: needs_review is "
            f"set — content drifted since adjudication (see label_merge)"
        )
    _print_headline_matrix(report, print_fn)


def _print_family_disclosure(eligible_count: int, family_size: int, print_fn) -> None:
    """Print the family-wise error rate disclosure header to print_fn."""
    fwer = 1.0 - (1.0 - CI_NOMINAL_ALPHA) ** family_size if family_size > 0 else 0.0
    print_fn(f"\nFamily-wise disclosure: {family_size} simultaneous intervals "
             f"({eligible_count} scorer(s) × {INTERVALS_PER_SCORER} axes).")
    if family_size > 1:
        alpha_adj = CI_NOMINAL_ALPHA / family_size
        print_fn(f"  Nominal: 95% per-interval CI (α={CI_NOMINAL_ALPHA:.3f}). "
                 f"FWER: 1−0.95^{family_size} = {fwer:.3f}.")
        print_fn(f"  Holm α*={alpha_adj:.4f} → each companion CI at "
                 f"{(1.0 - alpha_adj) * 100:.2f}%. Quote these for multi-scorer claims.")


def run_calibration(
    all_rows: Sequence[CalibrationLabel],
    *,
    print_fn=print,
) -> list[ScorerReport]:
    """Calibrate every scorer in all_rows; print family disclosure + one matrix per scorer.

    Args:
        all_rows: CalibrationLabel rows across all scorers.
        print_fn: Output callable (injectable for testing).
    Returns:
        List of ScorerReport, one per scorer whose labels clear label_adequacy's floor.
    """
    scorers = list(IN_SCOPE_SCORERS)
    scorer_rows = {s: [r for r in all_rows if r.scorer == s] for s in scorers}
    eligible = [s for s in scorers if check_label_adequacy(s, scorer_rows[s]) is None]
    family_size = INTERVALS_PER_SCORER * len(eligible)
    _print_family_disclosure(len(eligible), family_size, print_fn)
    reports: list[ScorerReport] = []
    for scorer in scorers:
        refusal = check_label_adequacy(scorer, scorer_rows[scorer])
        if refusal is not None:
            print_fn(f"\n[REFUSED] {scorer}: {refusal.reason}")
            continue
        report = calibrate_scorer(scorer, all_rows, family_size=family_size)
        _print_scorer_report(report, print_fn)
        reports.append(report)
    return reports


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> None:
    """CLI entry point: print calibration matrices for a labels JSONL file.

    Usage:
        python evals/calibration.py [--file PATH]
        python -m evals calibrate [--file PATH]

    Args:
        argv: Command-line arguments; defaults to sys.argv[1:].
    """
    import argparse

    parser = argparse.ArgumentParser(
        description="Per-scorer confusion matrices and Cohen's κ with bootstrap CI."
    )
    parser.add_argument(
        "--file",
        type=Path,
        default=LABELS_FILE,
        help="Path to labels JSONL (default: evals/calibration/labels_v1.jsonl).",
    )
    args = parser.parse_args(argv)

    if not args.file.exists():
        print(f"ERROR: Labels file not found: {args.file}", file=sys.stderr)
        sys.exit(1)

    rows = read_calibration_labels(args.file)
    adj_count = sum(1 for r in rows if r.human_verdict is not None)
    print(f"Loaded {len(rows)} rows; {adj_count} adjudicated.")
    run_calibration(rows)


if __name__ == "__main__":
    main()
