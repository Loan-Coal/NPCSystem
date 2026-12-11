"""
Module: judge_commands
Layer: tooling (llm_lab)
Purpose: The `judge` and `judge-report` commands.
Dependencies: os, pathlib, httpx, and the llm_lab judge, label, lock and store modules
Used by: llm_lab.__main__, llm_lab.replay_command
"""

from __future__ import annotations

import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import get_args

import httpx
import yaml

from llm_lab.checks import load_checks
from llm_lab.golden_labels import GoldenLabel
from llm_lab.golden_snapshot import SnapshotItem
from llm_lab.gpu_lock import GpuBusyError, default_lock_path, gpu_lock
from llm_lab.judge import JudgeInput, OllamaJudge, Verdict, View, connect_judge, prompt_sha, reply_passed
from llm_lab.label_batch import QUESTIONS
from llm_lab.judge_report import Agreement, agreement
from llm_lab.verdict_store import read_verdicts, run_judge

_RUNS = Path(__file__).parent / "runs"
_VERDICT_FILE = _RUNS / "verdicts.jsonl"
_CHECK_FILE = _RUNS / "checks.jsonl"
OLLAMA_URL = os.environ.get("LLM_LAB_OLLAMA_URL", "http://localhost:11434")
TIMEOUT_SECONDS = 600.0  # Covers loading a 20 GB model from disk.


def judge_command(model: str, inputs: Sequence[JudgeInput], views: Sequence[View]) -> int:
    """Run the check replies, then the labelled replies. Prints counts only, so the review stays blind.

    Args:
        model: Ollama tag of the judge.
        inputs: Replies that already have a human label.
        views: Views to run on the batch; empty runs only the checks.
    Returns:
        Process exit code.
    """
    with httpx.Client(base_url=OLLAMA_URL, timeout=TIMEOUT_SECONDS) as client:
        try:
            judge = connect_judge(model, client)
            with gpu_lock(default_lock_path()):
                try:
                    _run_checks(judge)
                    for view in views:
                        _run_batch(judge, inputs, view)
                finally:
                    judge.unload()  # Before the lock is released, or the next holder finds the GPU full.
        except (GpuBusyError, LookupError, httpx.HTTPError) as error:
            sys.stderr.write(f"stopped: {error}. Finished verdicts are kept; run again to continue.\n")
            return 1
    return 0


def questions_command(model: str, replies: Sequence[SnapshotItem]) -> int:
    """Run the checks, then ask the seven questions of every reply.

    Args:
        model: Ollama tag of the judge.
        replies: The replies to judge.
    Returns:
        Process exit code; 2 when a check is answered wrongly.
    """
    questions = yaml.safe_load(QUESTIONS.read_text(encoding="utf-8"))["questions"]
    inputs = [
        JudgeInput(
            key=f"{reply.key}:{name}", rule=question["rule"], player_message=reply.player, reply=reply.reply,
            facts=reply.facts, fail_answer=question["fail_answer"],
        )
        for reply in replies
        for name, question in questions.items()
    ]
    with httpx.Client(base_url=OLLAMA_URL, timeout=TIMEOUT_SECONDS) as client:
        try:
            judge = connect_judge(model, client)
            with gpu_lock(default_lock_path()):
                try:
                    if _run_checks(judge):
                        _say("stopped: the judge answered a check wrongly, so it labels nothing.")
                        return 2
                    verdicts = run_judge(judge, inputs, "facts", _VERDICT_FILE)
                finally:
                    judge.unload()  # Before the lock is released, or the next holder finds the GPU full.
        except (GpuBusyError, LookupError, httpx.HTTPError) as error:
            sys.stderr.write(f"stopped: {error}. Finished verdicts are kept; run again to continue.\n")
            return 1
    per_reply = len(questions)
    passed = sum(reply_passed(verdicts[i : i + per_reply]) for i in range(0, len(verdicts), per_reply))
    _say(f"{len(replies)} replies, {passed} pass all {per_reply} questions")
    return 0


def report_command(inputs: Sequence[JudgeInput], labels: Sequence[GoldenLabel]) -> int:
    """Compare every judge and view with the human labels.

    Args:
        inputs: The labelled replies; verdicts on older prompt versions are ignored.
        labels: Stored human labels.
    Returns:
        Process exit code.
    """
    if not labels:
        sys.stderr.write("no human labels stored yet\n")
        return 1
    current = {(item.key, view, prompt_sha(item, view)) for item in inputs for view in get_args(View)}
    verdicts = [v for v in read_verdicts(_VERDICT_FILE) if (v.key, v.view, v.prompt_sha) in current]
    clear = sum(label.verdict in ("pass", "fail") for label in labels)
    _say(f"{len(labels)} labels, {clear} clear. Use this to choose a direction, not to certify a judge.")
    for run in sorted({(v.judge, v.digest, v.view) for v in verdicts}):
        result = agreement([v for v in verdicts if (v.judge, v.digest, v.view) == run], labels)
        _say(f"{run[0]:18} {run[2]:7} {_format(result)}")
    return 0


def _run_checks(judge: OllamaJudge) -> list[Verdict]:
    checks = load_checks()
    verdicts = run_judge(judge, [item for item, _ in checks], "facts", _CHECK_FILE)
    wrong = [v for v, (_, expected) in zip(verdicts, checks, strict=True) if v.passed is not expected]
    _say(f"{judge.model}: {len(checks) - len(wrong)}/{len(checks)} checks right")
    for verdict in wrong:
        _say(f"  wrong: {verdict.key} {verdict.problem or ''} {verdict.reason[:200]}")
    return wrong


def _run_batch(judge: OllamaJudge, inputs: Sequence[JudgeInput], view: View) -> None:
    results = run_judge(judge, inputs, view, _VERDICT_FILE)
    missing = sum(v.passed is None for v in results)
    seconds = sum(v.seconds for v in results) / max(len(results), 1)
    _say(f"  {view}: {len(results)} judged, {missing} without verdict, {seconds:.1f} s each")


def _format(result: Agreement) -> str:
    kappa = "n/a"
    if result.kappa is not None:
        kappa = f"{result.kappa:.2f} [{result.kappa_low:.2f}, {result.kappa_high:.2f}]"
    return (
        f"kappa {kappa:20} n={result.scored} too strict={result.too_strict} too lenient={result.too_lenient} "
        f"no verdict={result.no_verdict} {result.mean_seconds:.1f} s"
    )


def _say(text: str) -> None:
    sys.stdout.write(f"{text}\n")
    sys.stdout.flush()
