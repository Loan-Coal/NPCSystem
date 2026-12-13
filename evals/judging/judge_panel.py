"""
Layer: evals (eval harness — not part of src/)
Purpose: Multi-judge panel execution and per-judge verdict persistence
         (EVAL-P21.1), plus the 2-of-3 consensus rule and inter-judge
         agreement metric (EVAL-P21.2). Closes ISSUE-129 fixes (1)-(3):
         published agreement, outvoted single-dissent false positives, and
         auditable per-judge verdicts.

SCAFFOLDING STATUS (2026-08-16): this module is real, tested code — not a
stub — but it is not wired into the live judge_runner.py pipeline. That
wiring is the actual EVAL-P21.1/P21.2 roadmap tasks, which stay genuinely
blocked by HUMAN GATE H7 until regeneration #1 (EVAL-P20.4) runs. See DEC-184.
"""

from __future__ import annotations

from typing import Callable, Sequence

from judge_config import DEFAULT_PANEL_MODELS
from matchers import JudgeResult, _run_binary_judge
from stats.panel_agreement import PanelVerdict

# ISSUE-129 fix (2): a record only counts as a hallucination when at least
# this many of the panel's 3 seats vote fail — a single dissenting judge
# (the audit's case_neg_injection_001 false positive) must be outvoted.
_MIN_FAILURE_VOTES = 2


# ---------------------------------------------------------------------------
# Panel execution and persistence (EVAL-P21.1)
# ---------------------------------------------------------------------------


def _default_judge_fn(model: str, criteria: str, content: str) -> JudgeResult:
    """Call the shared binary-judge transport for one panel seat."""
    return _run_binary_judge(criteria, content, model=model)


def run_panel(
    record_id: str,
    criteria: str,
    content: str,
    *,
    models: Sequence[str] = DEFAULT_PANEL_MODELS,
    judge_fn: Callable[[str, str, str], JudgeResult] = _default_judge_fn,
) -> list[PanelVerdict]:
    """Run one record's (criteria, content) through every panel seat.

    Args:
        record_id: The record being judged.
        criteria: The YES/NO criterion embedded in the judge prompt.
        content: The text being judged (the NPC response).
        models: Panel roster to query; defaults to judge_config.DEFAULT_PANEL_MODELS.
        judge_fn: Callable(model, criteria, content) -> JudgeResult; injectable
            for testing without a live Ollama panel.
    Returns:
        One PanelVerdict per model, in roster order.
    """
    return [
        PanelVerdict(
            record_id=record_id,
            judge_model=model,
            score=result.score,
            error=result.error,
        )
        for model in models
        for result in [judge_fn(model, criteria, content)]
    ]


# ---------------------------------------------------------------------------
# Consensus rule and inter-judge agreement (EVAL-P21.2)
# ---------------------------------------------------------------------------


def consensus_verdict(votes: Sequence[bool | None]) -> tuple[bool, int]:
    """Apply the ≥2-of-3 consensus rule to a set of per-judge votes.

    A record counts as a confirmed failure/hallucination only when at least
    _MIN_FAILURE_VOTES of the panel's votes are True. An inconclusive (None)
    vote never itself counts toward that threshold — it simply is not True.

    Args:
        votes: Per-judge score values (True=fail, False=pass, None=inconclusive).
    Returns:
        (consensus, n_available) — consensus is True only when the failure
        votes reach the threshold; n_available is the count of non-None votes,
        for reporting how much of the panel actually weighed in.
    """
    n_available = sum(1 for v in votes if v is not None)
    n_failures = sum(1 for v in votes if v is True)
    return (n_failures >= _MIN_FAILURE_VOTES, n_available)
