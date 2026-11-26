"""
Module: check_judge_agreement
Layer: evals (eval harness — not part of src/)
Purpose: Re-run the current judges over per-judge ground-truth YAML files and
         report per-judge agreement rate and Cohen's kappa. Reuses
         _kappa_from_matrix from calibration (rule 7 — one path per concept).
         Called by `make check-judge-agreement`. DEC-336, T31.4b.
Dependencies: argparse, dataclasses, logging, pathlib, sys, typing, yaml;
              calibration (_kappa_from_matrix, IN_SCOPE_SCORERS),
              judge_config (resolve_judge_model),
              matchers (evaluate, JudgeResult)
Used by: make check-judge-agreement (Makefile target), T31.4b
"""

from __future__ import annotations

import argparse
import logging
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import yaml

import judge_config
from calibration import IN_SCOPE_SCORERS, UndefinedKappaError, _kappa_from_matrix
from matchers import JudgeResult, evaluate

_logger = logging.getLogger(__name__)

_GROUND_TRUTH_DIR = Path(__file__).parent / "ground_truth"


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------


class OpusModelError(RuntimeError):
    """Raised when the resolved judge model is an Opus model.

    Agreement checks against ground-truth labels must not use Opus — it is
    a generation-tier model; using it here would bias the measurement.

    Attributes:
        model: The rejected model name.
    """

    def __init__(self, model: str) -> None:
        self.model = model
        super().__init__(
            f"judge model {model!r} is an Opus model; "
            "refusing to run agreement check (use a non-Opus judge)"
        )


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AgreementReport:
    """Agreement statistics for one judge against its ground-truth records.

    Attributes:
        judge: Judge name (e.g. "tone_judge").
        n_total: Total records presented (after --limit).
        n_infra_failure: Records where the judge returned score=None.
        n_scored: Records that produced a valid verdict (n_total − n_infra_failure).
        agreement: Fraction of scored records where judge verdict == ground-truth label;
            None when nothing was scored.
        kappa: Cohen's κ between judge verdicts and ground-truth labels; None when
            undefined (nothing scored, or a single class on both sides).
    """

    judge: str
    n_total: int
    n_infra_failure: int
    n_scored: int
    agreement: float | None
    kappa: float | None


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def eval_path_judge(judge: str) -> Callable[[str, str], JudgeResult]:
    """Return a scorer that judges through `matchers.evaluate`, the eval runner's path.

    Per-judge polarity (affirms_judge inverts YES into a FAIL) is applied there, so
    agreement is measured on the verdict the eval actually records (rule 7).

    Args:
        judge: Expectation kind, e.g. "affirms_judge".
    Returns:
        Callable(criteria, npc_output) -> JudgeResult.
    Raises:
        TypeError: (when called) if `judge` is not an LLM-judge expectation kind.
    """

    def _score(criteria: str, npc_output: str) -> JudgeResult:
        result = evaluate({"kind": judge, "description": criteria}, {"npc_response": npc_output})
        if not isinstance(result, JudgeResult):
            raise TypeError(f"{judge!r} is not an LLM-judge expectation kind")
        return result

    return _score


def _load_ground_truth(judge: str, ground_truth_dir: Path) -> list[dict]:
    """Load records from the per-judge ground-truth YAML.

    Args:
        judge: Judge name matching the YAML file stem.
        ground_truth_dir: Directory containing per-judge YAML files.
    Returns:
        List of record dicts (keys: record_id, npc_output, criteria, label).
    Raises:
        FileNotFoundError: If the YAML file is absent.
    """
    path = ground_truth_dir / f"{judge}.yaml"
    if not path.exists():
        raise FileNotFoundError(f"ground-truth file not found: {path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return list(data.get("records", []))


def _compute_agreement(
    records: list[dict],
    judge_fn: Callable[[str, str], JudgeResult],
) -> tuple[int, int, float | None, float | None]:
    """Score records; return (n_infra_failure, n_scored, agreement, kappa).

    Infra failures (score=None) are counted separately and excluded from
    agreement and kappa arithmetic. agreement and kappa are None when n_scored
    is 0; kappa is None when it is undefined (single class, Pe = 1).

    Args:
        records: Ground-truth records with 'criteria', 'npc_output', 'label'.
        judge_fn: Callable(criteria, npc_output) → JudgeResult.
    Returns:
        (n_infra_failure, n_scored, agreement, kappa).
    """
    tp = fp = fn = tn = n_infra = 0
    for rec in records:
        result = judge_fn(rec["criteria"], rec["npc_output"])
        if result.score is None:
            n_infra += 1
            continue
        ground = bool(rec["label"])
        if result.score and ground:
            tp += 1
        elif result.score and not ground:
            fp += 1
        elif not result.score and ground:
            fn += 1
        else:
            tn += 1
    n_scored = tp + fp + fn + tn
    if n_scored == 0:
        return n_infra, 0, None, None
    try:
        kappa: float | None = _kappa_from_matrix(tp, fp, fn, tn)
    except UndefinedKappaError:
        kappa = None
    return n_infra, n_scored, (tp + tn) / n_scored, kappa


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def run_agreement(
    judge: str,
    ground_truth_dir: Path = _GROUND_TRUTH_DIR,
    *,
    limit: int | None = None,
    judge_fn: Callable[[str, str], JudgeResult] | None = None,
    model: str | None = None,
) -> AgreementReport:
    """Run judge over ground-truth records; return per-judge AgreementReport.

    model is used only for the Opus guard; judge_fn defaults to eval_path_judge(judge).

    Raises:
        OpusModelError: If the resolved model name contains "opus".
        FileNotFoundError: If the judge's ground-truth YAML is absent.
    """
    resolved_model = model if model is not None else judge_config.resolve_judge_model()
    if "opus" in resolved_model.lower():
        raise OpusModelError(resolved_model)

    records = _load_ground_truth(judge, ground_truth_dir)
    if limit is not None:
        records = records[:limit]

    actual_judge = judge_fn if judge_fn is not None else eval_path_judge(judge)
    n_infra, n_scored, agreement, kappa = _compute_agreement(records, actual_judge)

    return AgreementReport(
        judge=judge,
        n_total=len(records),
        n_infra_failure=n_infra,
        n_scored=n_scored,
        agreement=agreement,
        kappa=kappa,
    )


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------


def _print_report(report: AgreementReport, print_fn: Callable = print) -> None:
    """Print an AgreementReport to stdout.

    Args:
        report: AgreementReport from run_agreement.
        print_fn: Output callable; injectable for testing.
    """
    print_fn(f"\n{'=' * 60}")
    print_fn(f"Judge: {report.judge}  (n_scored={report.n_scored}/{report.n_total})")
    if report.n_infra_failure:
        print_fn(f"  ⚠ {report.n_infra_failure} infra failure(s) excluded from scoring")
    print_fn(f"  Agreement : {_fmt(report.agreement)}")
    print_fn(f"  Cohen's κ : {_fmt(report.kappa)}")


def _fmt(value: float | None) -> str:
    return "undefined" if value is None else f"{value:.3f}"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _build_parser() -> argparse.ArgumentParser:
    """Build the argument parser for the check-judge-agreement CLI."""
    parser = argparse.ArgumentParser(
        description=(
            "Re-run judges over ground-truth records; print per-judge agreement "
            "and Cohen's kappa. Refuses Opus judge models."
        )
    )
    parser.add_argument(
        "--judge",
        default=None,
        metavar="NAME",
        help="Judge to run (default: all in-scope judges).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        metavar="N",
        help="Process only the first N records per judge.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point: check agreement for one judge or all in-scope judges.

    Args:
        argv: Command-line arguments; defaults to sys.argv[1:].
    Returns:
        0 on success; 1 on Opus refusal or any scoring error.
    """
    args = _build_parser().parse_args(argv)
    judges = [args.judge] if args.judge else list(IN_SCOPE_SCORERS)
    exit_code = 0
    for judge in judges:
        try:
            report = run_agreement(judge, limit=args.limit)
            _print_report(report)
        except OpusModelError as exc:
            _logger.error("check_judge_agreement: %s", exc)
            return 1
        except FileNotFoundError as exc:
            _logger.error("check_judge_agreement: %s", exc)
            exit_code = 1
        except Exception as exc:  # quality-ok: boundary — any judge/IO failure
            _logger.error("check_judge_agreement: failed for %s: %s", judge, exc)
            exit_code = 1
    return exit_code


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    sys.exit(main())
