"""
Layer: tooling (llm_lab)
Purpose: Cohen's kappa and its cluster-bootstrap interval, owned by the lab.
Does NOT: import evals/; the maths is copied from evals/calibration.py.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Sequence
from typing import NamedTuple

BOOTSTRAP_RESAMPLES: int = 2000
BOOTSTRAP_SEED: int = 42
_CI_LO_PERCENTILE = 0.025
_CI_HI_PERCENTILE = 0.975


class Row(NamedTuple):
    """One judge verdict beside its human verdict; record_id is "case:repeat"."""

    record_id: str
    scorer_verdict: bool | None
    human_verdict: bool | None
    needs_review: bool = False


class KappaCI(NamedTuple):
    """Bootstrap 95% interval for kappa."""

    lo: float
    hi: float
    n_clusters: int
    n_rows: int


def _adjudicated(rows: Sequence[Row]) -> list[Row]:
    return [r for r in rows if r.human_verdict is not None and not r.needs_review]


def _kappa_from_matrix(tp: int, fp: int, fn: int, tn: int) -> float:
    n = tp + fp + fn + tn
    po = (tp + tn) / n
    pe = ((tp + fp) / n) * ((tp + fn) / n) + ((fn + tn) / n) * ((fp + tn) / n)
    if abs(1.0 - pe) < 1e-12:
        raise ValueError(f"kappa undefined: Pe={pe:.6f} (tp={tp}, fp={fp}, fn={fn}, tn={tn})")
    return (po - pe) / (1.0 - pe)


def cohens_kappa(rows: Sequence[Row]) -> float:
    """Cohen's kappa of scorer_verdict against human_verdict.

    Raises:
        ValueError: Fewer than 2 adjudicated rows, or kappa is a 0/0 form.
    """
    adj = _adjudicated(rows)
    if len(adj) < 2:
        raise ValueError(f"cohens_kappa requires >=2 adjudicated rows; got {len(adj)}")
    tp = sum(1 for r in adj if r.scorer_verdict is True and r.human_verdict is True)
    fp = sum(1 for r in adj if r.scorer_verdict is True and r.human_verdict is False)
    fn = sum(1 for r in adj if r.scorer_verdict is False and r.human_verdict is True)
    tn = sum(1 for r in adj if r.scorer_verdict is False and r.human_verdict is False)
    return _kappa_from_matrix(tp, fp, fn, tn)


def _clusters(rows: Sequence[Row]) -> list[list[Row]]:
    groups: dict[str, list[Row]] = {}
    for row in rows:
        groups.setdefault(row.record_id.split(":")[0], []).append(row)
    return list(groups.values())


def _bootstrap(
    clusters: list[list[Row]], kappa_fn: Callable[[list[Row]], float], resamples: int, rng: random.Random
) -> list[float]:
    n = len(clusters)
    kappas: list[float] = []
    for _ in range(resamples):
        sample = [row for cluster in (clusters[rng.randrange(n)] for _ in range(n)) for row in cluster]
        try:
            kappas.append(kappa_fn(sample))
        except ValueError:
            pass
    return kappas


def kappa_interval(rows: Sequence[Row], resamples: int, seed: int) -> KappaCI:
    """Seeded case-cluster bootstrap 95% interval on kappa.

    Raises:
        ValueError: Fewer than 2 adjudicated rows, or every resample degenerate.
    """
    adj = _adjudicated(rows)
    if len(adj) < 2:
        raise ValueError(f"kappa_interval requires >=2 adjudicated rows; got {len(adj)}")
    clusters = _clusters(adj)
    kappas = _bootstrap(clusters, cohens_kappa, resamples, random.Random(seed))
    if not kappas:
        raise ValueError(f"kappa_interval: all {resamples} bootstrap samples were degenerate")
    kappas.sort()
    total = len(kappas)
    lo_idx = math.floor(total * _CI_LO_PERCENTILE)
    hi_idx = max(min(math.ceil(total * _CI_HI_PERCENTILE) - 1, total - 1), lo_idx)
    return KappaCI(kappas[lo_idx], kappas[hi_idx], len(clusters), sum(len(c) for c in clusters))
