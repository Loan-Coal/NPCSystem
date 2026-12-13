"""
Layer: evals (eval harness — not part of src/)
Purpose: Panel verdict types, pairwise agreement and polarity mapping shared by the panel runner,
         persistence and panel metrics.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from eval_records import GenerationRecord
from stats.rate_stats import wilson_interval

_PASS_ON_YES: str = "pass_on_yes"


@dataclass(frozen=True)
class PanelVerdict:
    """One judge model's verdict for one record.

    Attributes:
        record_id: The scored record's stable id.
        judge_model: Which panel seat produced this verdict.
        score: True (fail/YES) / False (pass/NO) / None (infra failure —
            inconclusive, never a silent pass).
        error: Reasoning text (score=False) or 'infra_failure' (score=None).
    """

    record_id: str
    judge_model: str
    score: bool | None
    error: str


@dataclass(frozen=True)
class PanelScoredRecord:
    """One transcript record paired with every panel seat's verdict on it.

    This type exists because the flat `list[PanelVerdict]` it replaces lost the
    association between a verdict and the record it judged. Downstream code then
    had to *reconstruct* that association from `record_id` alone — and did it
    wrongly: a k>1 run emits k records sharing one record_id, so grouping by
    record_id pooled every repetition into a single item, inflating the pair
    count 4x and comparing each judge against itself on a different generation
    (ISSUE-181). Carrying the record alongside its verdicts makes the grouping
    structural rather than inferred, so that class of bug cannot recur.

    Attributes:
        record: The GenerationRecord that was judged — carries repetition,
            judge_kind and expected_polarity, all of which the persistence and
            metrics layers need and none of which are recoverable from a
            PanelVerdict alone.
        verdicts: One PanelVerdict per panel seat, in roster order.
    """

    record: GenerationRecord
    verdicts: tuple[PanelVerdict, ...]


@dataclass(frozen=True)
class AgreementResult:
    """Pairwise inter-judge agreement rate with a Wilson CI.

    Scope note (DEC-184): implemented as pairwise agreement (fraction of
    judge-pairs, across all records, that cast the same vote), not Fleiss'
    kappa — Fleiss' kappa additionally corrects for chance agreement given
    each category's base rate, which needs the live panel's actual vote
    distribution to compute meaningfully. Pairwise agreement is the simpler,
    already-available metric; revisit with Fleiss' kappa once EVAL-P21.1's
    live run produces real vote data to correct against.

    Attributes:
        agreeing_pairs: Judge-pairs (across all records) that cast the same vote.
        total_pairs: All judge-pairs with both votes available (non-None).
        rate: agreeing_pairs / total_pairs; None when total_pairs == 0.
        ci_low: Lower bound of the 95% Wilson CI; None when total_pairs == 0.
        ci_high: Upper bound of the 95% Wilson CI; None when total_pairs == 0.
    """

    agreeing_pairs: int
    total_pairs: int
    rate: float | None
    ci_low: float | None
    ci_high: float | None


def pairwise_agreement(records: Sequence[Sequence[bool | None]]) -> AgreementResult:
    """Compute pairwise inter-judge agreement across a set of judged records.

    Each record contributes one pair-comparison per pair of judges that both
    returned a non-None vote — a record with fewer than 2 real votes
    contributes no pairs (an inconclusive judge cannot be compared against).

    Args:
        records: One sequence of per-judge votes per record (True/False/None).
    Returns:
        AgreementResult with the pairwise rate and its Wilson CI.
    """
    agreeing = 0
    total = 0
    for votes in records:
        available = [v for v in votes if v is not None]
        for i in range(len(available)):
            for j in range(i + 1, len(available)):
                total += 1
                if available[i] == available[j]:
                    agreeing += 1

    if total == 0:
        return AgreementResult(agreeing_pairs=0, total_pairs=0, rate=None, ci_low=None, ci_high=None)

    rate = agreeing / total
    ci_low, ci_high = wilson_interval(agreeing, total)
    return AgreementResult(
        agreeing_pairs=agreeing, total_pairs=total, rate=rate, ci_low=ci_low, ci_high=ci_high
    )


def apply_polarity(score: bool | None, expected_polarity: str) -> bool:
    """Map a raw YES/NO judge score to pass/fail using the record's polarity.

    This is the function whose absence inverted 135 of every judge's 345 rows in
    the 2026-08-17 panel run (ISSUE-179). An inconclusive score (None) is never a
    silent pass.

    Args:
        score: Raw judge verdict — True (YES), False (NO), None (infra failure).
        expected_polarity: 'pass_on_yes' or 'pass_on_no'.
    Returns:
        True when the record passed its expectation, else False.
    """
    if score is None:
        return False
    if expected_polarity == _PASS_ON_YES:
        return score is True
    return score is False
