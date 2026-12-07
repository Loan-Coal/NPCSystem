"""
Module: judge_agreement_run
Layer: evals (eval harness — not part of src/)
Purpose: The owner-run T31.4 judge-agreement batch behind `make judge-agreement-run`:
         preflight (lock held, non-Opus model pulled in a reachable Ollama, ETA), then
         tone, commits, affirms in that order, each resumable from a git-ignored
         per-record checkpoint, each writing and committing its own evidence file only
         when complete. A judge whose evidence is already committed is skipped. DEC-336.
Dependencies: datetime, hashlib, logging, os, pathlib, subprocess, sys, typing, httpx;
              check_judge_agreement, judge_config, matchers
Used by: scripts/judge_agreement_run.sh (holds the loop lock), make judge-agreement-run
"""

from __future__ import annotations

import hashlib
import logging
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import httpx

from judging import judge_config
from check_judge_agreement import (
    AgreementReport,
    JudgeInfraAbortError,
    OpusModelError,
    eval_path_judge,
    format_stat,
    load_checkpoint,
    load_ground_truth,
    refuse_opus_model,
    run_agreement,
)
from matchers import _PROMPT_YAML_PATH, JudgeResult

JUDGE_ORDER: tuple[str, ...] = ("tone_judge", "commits_judge", "affirms_judge")
JUDGE_PROMPT_PATH: Path = _PROMPT_YAML_PATH
LOCK_HELD_ENV = "JUDGE_RUN_LOCK_HELD"
COMMAND = "make judge-agreement-run"
MINUTES_PER_RECORD = 1.5
PROGRESS_EVERY = 5
MAX_CONSECUTIVE_INFRA = 3
EXIT_PREFLIGHT = 2
EXIT_INTERRUPTED = 130
_EVIDENCE_REL = "planning/evidence/T31.4_agreement_{judge}.txt"
_CHECKPOINT_REL = "planning/.loop-state/judge_agreement/{judge}.jsonl"  # git-ignored
_GROUND_TRUTH_REL = "evals/ground_truth"

JudgeFactory = Callable[[str], Callable[[str, str], JudgeResult]]
PrintFn = Callable[[str], None]


class PreflightError(RuntimeError):
    """Raised when the batch must not start (no lock, Ollama down, model missing)."""


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, check=False
    )


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ollama_digest(base_url: str, model: str, http_get: Callable[..., Any] = httpx.get) -> str:
    """Return Ollama's digest for `model` from GET /api/tags.

    Raises:
        PreflightError: If Ollama is unreachable or the model is not pulled.
    """
    try:
        resp = http_get(f"{base_url}/api/tags", timeout=10.0)
        resp.raise_for_status()
        models = resp.json().get("models", [])
    except Exception as exc:  # quality-ok: boundary — any transport failure is a refusal
        raise PreflightError(f"Ollama not reachable at {base_url}: {exc!r}") from exc
    for entry in models:
        if entry.get("name") in (model, f"{model}:latest"):
            return str(entry.get("digest", ""))
    raise PreflightError(f"judge model {model!r} is not pulled (run: ollama pull {model})")


def render_evidence(report: AgreementReport, provenance: list[str]) -> str:
    """Render one judge's evidence file: stats, then the `key: value` provenance lines."""
    return "\n".join([
        f"# T31.4 judge agreement: {report.judge} (written by {COMMAND}, DEC-336)",
        "status: complete",
        f"agreement: {format_stat(report.agreement)}",
        f"kappa: {format_stat(report.kappa)}",
        f"n_total: {report.n_total}",
        f"n_scored: {report.n_scored}",
        f"infra_failures: {report.n_infra_failure}",
        *provenance,
        f"finished_at: {datetime.now(timezone.utc).isoformat(timespec='seconds')}",
        "",
    ])


def evidence_committed(repo: Path, judge: str) -> bool:
    """True when the judge's evidence file is tracked and unmodified (complete by contract)."""
    rel = _EVIDENCE_REL.format(judge=judge)
    tracked = _git(repo, "ls-files", "--error-unmatch", "--", rel).returncode == 0
    return tracked and _git(repo, "status", "--porcelain", "--", rel).stdout.strip() == ""


def commit_evidence(repo: Path, judge: str) -> None:
    """Stage and commit exactly the judge's evidence file — never `git add -A`."""
    rel = _EVIDENCE_REL.format(judge=judge)
    _git(repo, "add", "--", rel).check_returncode()
    msg = f"chore(evidence): T31.4 agreement for {judge}"
    _git(repo, "commit", "-m", msg, "--", rel).check_returncode()


def _remaining(repo: Path, judge: str) -> int:
    done = load_checkpoint(repo / _CHECKPOINT_REL.format(judge=judge))
    records = load_ground_truth(judge, repo / _GROUND_TRUTH_REL)
    return sum(done.get(str(r["record_id"])) is None for r in records)


def _preflight(repo: Path, model: str, http_get: Callable[..., Any], out: PrintFn) -> str:
    """Check lock, model and Ollama; print the plan and ETA; return the Ollama digest."""
    if not os.environ.get(LOCK_HELD_ENV):
        raise PreflightError(f"not started under the loop lock; run `{COMMAND}`")
    try:
        refuse_opus_model(model)
    except OpusModelError as exc:
        raise PreflightError(str(exc)) from exc
    digest = ollama_digest(judge_config.resolve_judge_url(), model, http_get)
    pending = {j: _remaining(repo, j) for j in JUDGE_ORDER if not evidence_committed(repo, j)}
    total = sum(pending.values())
    out(f"judge {model} ({digest}); pending: {pending or 'none'}")
    out(f"ETA: {total} records x {MINUTES_PER_RECORD} min = {total * MINUTES_PER_RECORD:.0f} min")
    return digest


def _write_atomically(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def _judge_records(repo: Path, judge: str, model: str, judge_fn_for: JudgeFactory,
                   out: PrintFn) -> AgreementReport:
    """Judge every record lacking a checkpointed verdict; retry null verdicts once."""
    ckpt = repo / _CHECKPOINT_REL.format(judge=judge)
    ckpt.parent.mkdir(parents=True, exist_ok=True)

    def progress(done: int, total: int) -> None:
        if done % PROGRESS_EVERY == 0 or done == total:
            out(f"[{judge}] {done}/{total} judged, ~{(total - done) * MINUTES_PER_RECORD:.0f} min left")

    def once() -> AgreementReport:
        return run_agreement(
            judge, repo / _GROUND_TRUTH_REL, model=model, judge_fn=judge_fn_for(judge),
            checkpoint=ckpt, on_record=progress, max_consecutive_infra=MAX_CONSECUTIVE_INFRA,
        )

    report = once()
    return once() if report.n_infra_failure else report


def _provenance(repo: Path, judge: str, model: str, digest: str) -> list[str]:
    prompt_rel = JUDGE_PROMPT_PATH.relative_to(JUDGE_PROMPT_PATH.parents[2]).as_posix()
    return [
        f"git_head: {_git(repo, 'rev-parse', 'HEAD').stdout.strip()}",
        f"judge_model: {model}",
        f"ollama_digest: {digest}",
        f"ground_truth: {_GROUND_TRUTH_REL}/{judge}.yaml",
        f"ground_truth_sha256: {_sha256(repo / _GROUND_TRUTH_REL / f'{judge}.yaml')}",
        f"judge_prompt: {prompt_rel}",
        f"judge_prompt_sha256: {_sha256(JUDGE_PROMPT_PATH)}",
    ]


def _run_judge(repo: Path, judge: str, model: str, digest: str, *,
               judge_fn_for: JudgeFactory, out: PrintFn) -> None:
    """Judge (resuming from the checkpoint), then write and commit complete evidence.

    The evidence file is written atomically and only after every record was judged, so
    an existing file is complete by contract: a crash before its commit just commits it.
    """
    evidence = repo / _EVIDENCE_REL.format(judge=judge)
    if not evidence.exists():
        report = _judge_records(repo, judge, model, judge_fn_for, out)
        text = render_evidence(report, _provenance(repo, judge, model, digest))
        _write_atomically(evidence, text)
        out(f"[{judge}] complete: " + "; ".join(text.splitlines()[2:7]))
    commit_evidence(repo, judge)


def run_all(repo: Path, *, judge_fn_for: JudgeFactory = eval_path_judge,
            http_get: Callable[..., Any] = httpx.get, model: str | None = None,
            print_fn: PrintFn = print) -> int:
    """Run every pending judge in JUDGE_ORDER; return the process exit code.

    Returns:
        0 when all evidence is committed, 1 on a judge infra abort, 2 on a preflight
        refusal, 130 on Ctrl-C. Every non-zero exit keeps the checkpoint for a resume.
    """
    resolved = model if model is not None else judge_config.resolve_judge_model()
    try:
        digest = _preflight(repo, resolved, http_get, print_fn)
        for judge in JUDGE_ORDER:
            if evidence_committed(repo, judge):
                print_fn(f"[{judge}] evidence already committed; skipping")
                continue
            _run_judge(repo, judge, resolved, digest, judge_fn_for=judge_fn_for, out=print_fn)
    except PreflightError as exc:
        print_fn(f"REFUSED: {exc}")
        return EXIT_PREFLIGHT
    except JudgeInfraAbortError as exc:
        print_fn(f"STOPPED: {exc}; checkpoint kept, re-run `{COMMAND}` to resume")
        return 1
    except KeyboardInterrupt:
        print_fn(f"INTERRUPTED: checkpoint kept, re-run `{COMMAND}` to resume")
        return EXIT_INTERRUPTED
    print_fn("all judge-agreement evidence committed")
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    sys.exit(run_all(Path(__file__).resolve().parents[1]))
