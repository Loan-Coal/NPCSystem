"""
Module: check_judge_agreement
Layer: evals (eval harness — not part of src/)
Purpose: Re-run the current judges over per-judge ground-truth YAML files and
         report per-judge agreement rate and Cohen's kappa. Reuses
         _kappa_from_matrix from calibration (rule 7 — one path per concept).
         Called by `make check-judge-agreement`. DEC-336, T31.4b.
Dependencies: argparse, dataclasses, json, logging, os, pathlib, sys, typing, yaml;
              calibration (_kappa_from_matrix, IN_SCOPE_SCORERS),
              judge_config (resolve_judge_model),
              matchers (evaluate, JudgeResult)
Used by: make check-judge-agreement (Makefile target), judge_agreement_run, T31.4b
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import yaml

from judging import judge_config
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


class JudgeInfraAbortError(RuntimeError):
    """Raised after several judge infra failures in a row (Ollama is down)."""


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


def load_ground_truth(judge: str, ground_truth_dir: Path = _GROUND_TRUTH_DIR) -> list[dict]:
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


def load_checkpoint(path: Path | None) -> dict[str, bool | None]:
    """Read a per-record checkpoint (JSONL of record_id/score); the last line per id wins.

    A torn final line (the run was killed mid-write) is ignored, so a Ctrl-C never
    corrupts a resume. A missing file is an empty checkpoint.

    Args:
        path: Checkpoint file, or None for no checkpoint.
    Returns:
        Mapping record_id -> score (None = infra failure, retried on resume).
    """
    if path is None or not path.exists():
        return {}
    verdicts: dict[str, bool | None] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        verdicts[str(row["record_id"])] = row["score"]
    return verdicts


def _append_checkpoint(path: Path, record_id: str, score: bool | None) -> None:
    torn = path.exists() and not path.read_bytes().endswith(b"\n") and path.stat().st_size > 0
    line = json.dumps({"record_id": record_id, "score": score}) + "\n"
    with path.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write("\n" + line if torn else line)
        fh.flush()
        os.fsync(fh.fileno())


def _score_records(
    records: list[dict],
    judge_fn: Callable[[str, str], JudgeResult],
    *,
    checkpoint: Path | None = None,
    on_record: Callable[[int, int], None] | None = None,
    max_consecutive_infra: int | None = None,
) -> dict[str, bool | None]:
    """Judge every record lacking a checkpointed verdict; return all verdicts by id.

    Raises:
        JudgeInfraAbortError: After max_consecutive_infra infra failures in a row.
    """
    verdicts = load_checkpoint(checkpoint)
    streak = 0
    for rec in records:
        rid = str(rec["record_id"])
        if verdicts.get(rid) is not None:
            continue
        verdicts[rid] = judge_fn(rec["criteria"], rec["npc_output"]).score
        if checkpoint is not None:
            _append_checkpoint(checkpoint, rid, verdicts[rid])
        streak = streak + 1 if verdicts[rid] is None else 0
        if max_consecutive_infra is not None and streak >= max_consecutive_infra:
            raise JudgeInfraAbortError(f"{streak} consecutive judge infra failures")
        if on_record is not None:
            done = sum(verdicts.get(str(r["record_id"])) is not None for r in records)
            on_record(done, len(records))
    return verdicts


def _tally(
    records: list[dict], verdicts: dict[str, bool | None]
) -> tuple[int, int, float | None, float | None]:
    """Return (n_infra_failure, n_scored, agreement, kappa) for verdicts vs labels.

    Infra failures (score None) are excluded from agreement and kappa. agreement and
    kappa are None when nothing was scored; kappa is None when undefined (Pe = 1).
    """
    tp = fp = fn = tn = n_infra = 0
    for rec in records:
        score = verdicts.get(str(rec["record_id"]))
        ground = bool(rec["label"])
        if score is None:
            n_infra += 1
        elif score:
            tp, fp = (tp + 1, fp) if ground else (tp, fp + 1)
        else:
            fn, tn = (fn + 1, tn) if ground else (fn, tn + 1)
    n_scored = tp + fp + fn + tn
    if n_scored == 0:
        return n_infra, 0, None, None
    try:
        kappa: float | None = _kappa_from_matrix(tp, fp, fn, tn)
    except UndefinedKappaError:
        kappa = None
    return n_infra, n_scored, (tp + tn) / n_scored, kappa


def _compute_agreement(
    records: list[dict], judge_fn: Callable[[str, str], JudgeResult]
) -> tuple[int, int, float | None, float | None]:
    """Score records without a checkpoint; return (n_infra, n_scored, agreement, kappa)."""
    return _tally(records, _score_records(records, judge_fn))


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def refuse_opus_model(model: str) -> None:
    """Raise OpusModelError when `model` is an Opus model (the Opus labels' labeller)."""
    if "opus" in model.lower():
        raise OpusModelError(model)


def run_agreement(
    judge: str,
    ground_truth_dir: Path = _GROUND_TRUTH_DIR,
    *,
    limit: int | None = None,
    offset: int = 0,
    judge_fn: Callable[[str, str], JudgeResult] | None = None,
    model: str | None = None,
    checkpoint: Path | None = None,
    on_record: Callable[[int, int], None] | None = None,
    max_consecutive_infra: int | None = None,
) -> AgreementReport:
    """Run judge over records[offset:][:limit]; return its AgreementReport.

    model feeds only the Opus guard; judge_fn defaults to eval_path_judge(judge). With a
    checkpoint, a re-run judges only records without a verdict (infra failures retried).
    Raises OpusModelError, FileNotFoundError (no YAML) or JudgeInfraAbortError.
    """
    refuse_opus_model(model if model is not None else judge_config.resolve_judge_model())
    records = load_ground_truth(judge, ground_truth_dir)[offset:]
    if limit is not None:
        records = records[:limit]
    verdicts = _score_records(
        records, judge_fn if judge_fn is not None else eval_path_judge(judge),
        checkpoint=checkpoint, on_record=on_record, max_consecutive_infra=max_consecutive_infra,
    )
    n_infra, n_scored, agreement, kappa = _tally(records, verdicts)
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
    print_fn(f"  Agreement : {format_stat(report.agreement)}")
    print_fn(f"  Cohen's κ : {format_stat(report.kappa)}")


def format_stat(value: float | None) -> str:
    """Format agreement or kappa to 3 places, or "undefined" when there is none."""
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
    parser.add_argument(
        "--offset", type=int, default=0, metavar="N", help="Skip the first N records."
    )
    parser.add_argument(
        "--checkpoint",
        type=Path,
        default=None,
        metavar="PATH",
        help="Per-record JSONL checkpoint; a re-run resumes from it.",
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
            report = run_agreement(
                judge, limit=args.limit, offset=args.offset, checkpoint=args.checkpoint
            )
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
