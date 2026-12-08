"""
Module: verdict_store
Layer: tooling (llm_lab)
Purpose: Run a judge over many replies and keep every verdict, so a stopped run can continue.
Dependencies: pathlib, pydantic, llm_lab.judge
Used by: llm_lab.__main__
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

from pydantic import ValidationError

from llm_lab.judge import JudgeInput, Verdict, View, prompt_sha


class Judge(Protocol):
    """Anything that can judge one reply."""

    model: str
    digest: str

    def ask(self, item: JudgeInput, view: View) -> Verdict:
        """Judge one reply."""
        ...


def read_verdicts(path: Path) -> list[Verdict]:
    """Read stored verdicts; the last one wins for the same judge, reply and prompt.

    Args:
        path: JSONL file; it may not exist yet.
    Returns:
        Verdicts in first-seen order. A line torn by a crash is skipped.
    """
    if not path.exists():
        return []
    latest: dict[tuple[str, ...], Verdict] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            verdict = Verdict.model_validate_json(line)
        except ValidationError:
            continue
        latest[(verdict.key, verdict.judge, verdict.digest, verdict.view, verdict.prompt_sha)] = verdict
    return list(latest.values())


def run_judge(judge: Judge, items: Sequence[JudgeInput], view: View, path: Path) -> list[Verdict]:
    """Judge every item without a stored verdict, saving after each one.

    Args:
        judge: The judge to ask.
        items: The replies to judge.
        view: How much context the judge sees.
        path: JSONL file to continue.
    Returns:
        This judge's current verdicts for the items, in item order.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and not path.read_bytes().endswith(b"\n"):
        with path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write("\n")
    done = {
        (v.key, v.prompt_sha): v
        for v in read_verdicts(path)
        if (v.judge, v.digest, v.view) == (judge.model, judge.digest, view) and v.problem is None
    }
    results = []
    for item in items:
        verdict = done.get((item.key, prompt_sha(item, view)))
        if verdict is None:
            verdict = judge.ask(item, view)
            with path.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(verdict.model_dump_json() + "\n")
        results.append(verdict)
    return results
