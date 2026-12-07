"""
Module: __main__
Layer: tooling (llm_lab)
Purpose: Command line for the LLM lab: review PDF, human labels, judge runs and judge report.
Dependencies: argparse, json, pathlib, llm_lab.golden_labels, llm_lab.judge,
              llm_lab.judge_commands, llm_lab.review_items, llm_lab.review_pdf
Used by: `python -m llm_lab`
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import get_args

from llm_lab.golden_labels import LabelError, append_labels, check_labels, read_labels
from llm_lab.judge import JudgeInput, View
from llm_lab.judge_commands import judge_command, report_command
from llm_lab.review_items import Stratum, load_items, select_batch
from llm_lab.review_pdf import compile_pdf, render_document

_ROOT = Path(__file__).resolve().parent.parent
_GENERATION = _ROOT / "evals" / "generations" / "k3_61b01dad_negadv"
_JUDGE = "commits_judge"
_GROUND_TRUTH = _ROOT / "evals" / "ground_truth" / f"{_JUDGE}.yaml"
_BATCH_FILE = _ROOT / "llm_lab" / "golden" / "batch_01.json"
_LABEL_FILE = _ROOT / "llm_lab" / "golden" / "labels.jsonl"
_OUT_DIR = _ROOT / "llm_lab" / "out"
_MIX: dict[Stratum, int] = {"disagree": 20, "both_pass": 10, "both_fail": 10}
_SEED = 20261207


def _read_batch() -> dict[int, str]:
    return {int(number): key for number, key in json.loads(_BATCH_FILE.read_text(encoding="utf-8")).items()}


def _review_pdf() -> int:
    """Build the PDF; a batch that already exists keeps its numbering."""
    items = load_items(_GENERATION, _GROUND_TRUTH, _JUDGE)
    if not _BATCH_FILE.exists():
        chosen = select_batch(items, _MIX, seed=_SEED)
        numbered = {number: item.key for number, item in enumerate(chosen, 1)}
        _BATCH_FILE.write_text(json.dumps(numbered, indent=1) + "\n", encoding="utf-8", newline="\n")
    by_key = {item.key: item for item in items}
    batch = [by_key[key] for _, key in sorted(_read_batch().items())]
    sys.stdout.write(f"{compile_pdf(render_document(batch), _OUT_DIR, _BATCH_FILE.stem)}\n")
    return 0


def _save_labels(path: Path, *, confirmed: bool) -> int:
    """Check a label file, and store it only when the reviewer has confirmed it."""
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    try:
        labels = check_labels(rows, _read_batch(), {label.key for label in read_labels(_LABEL_FILE)})
    except LabelError as error:
        sys.stderr.write(f"nothing stored: {error}\n")
        return 1
    if confirmed:
        append_labels(_LABEL_FILE, labels)
    sys.stdout.write(f"{len(labels)} labels {'stored' if confirmed else 'valid, not stored (add --confirmed)'}\n")
    return 0


def _batch_inputs() -> list[JudgeInput]:
    """Return the review batch as judge questions; its rules are written so that NO means fail."""
    by_key = {item.key: item for item in load_items(_GENERATION, _GROUND_TRUTH, _JUDGE)}
    batch = [by_key[key] for _, key in sorted(_read_batch().items())]
    return [
        JudgeInput(
            key=item.key, rule=item.rule, player_message=item.player_message, reply=item.reply,
            facts=item.facts, fail_answer="NO",
        )
        for item in batch
    ]


def main(argv: Sequence[str] | None = None) -> int:
    """Run one lab command.

    Args:
        argv: Arguments without the program name; None reads the command line.
    Returns:
        Process exit code.
    """
    parser = argparse.ArgumentParser(prog="python -m llm_lab")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("review-pdf", help="build the blind review PDF")
    save = commands.add_parser("save-labels", help="check, and optionally store, dictated labels")
    save.add_argument("file", type=Path)
    save.add_argument("--confirmed", action="store_true", help="the reviewer confirmed these labels")
    judge = commands.add_parser("judge", help="run a judge model; needs Ollama")
    judge.add_argument("model")
    judge.add_argument("--view", action="append", choices=get_args(View), help="default: all three")
    judge.add_argument("--checks-only", action="store_true", help="only the obvious right-or-wrong replies")
    commands.add_parser("judge-report", help="compare judges with the human labels")
    args = parser.parse_args(argv)
    if args.command == "judge":
        return judge_command(args.model, _batch_inputs(), [] if args.checks_only else args.view or get_args(View))
    if args.command == "judge-report":
        return report_command(_batch_inputs(), read_labels(_LABEL_FILE))
    if args.command == "review-pdf":
        return _review_pdf()
    return _save_labels(args.file, confirmed=args.confirmed)


if __name__ == "__main__":
    raise SystemExit(main())
