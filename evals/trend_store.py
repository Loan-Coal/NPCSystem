"""
Module: trend_store
Layer: evals (eval harness — not part of src/)
Purpose: Append-only JSONL trend storage — one row per run, keyed by gen_id.
         The metrics-contract item 4 store ("trend across runs plus a
         regression alert that exits non-zero on a drop"): today `compare`
         is strictly A-vs-B and nothing aggregates across runs, so "is the
         engine improving over six weeks" is currently unanswerable. This
         module is the append-only history regression_gate.py (EVAL-P23.2)
         and Run-EvalHarness.ps1 (EVAL-P23.3) read from.
Dependencies: pydantic, pathlib, typing; comparability (ComparabilityKey,
         is_comparable), panel_metric_records (PanelKappa, CriterionKappa,
         RepeatFlips)
Used by: tests/unit/evals/test_trend_store.py; scripts/Run-EvalHarness.ps1
         (records a row after every harness run, EVAL-P23.3)
"""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

from pydantic import BaseModel, ConfigDict

from comparability import ComparabilityKey, is_comparable
from panel_metric_records import CriterionKappa, PanelKappa, RepeatFlips

TREND_STORE_FILE: Path = Path(__file__).parent / "trend" / "trend_v1.jsonl"


class DuplicateGenIdError(ValueError):
    """Raised when a gen_id already has a recorded trend row.

    Attributes:
        gen_id: The generation id that was already present.
    """

    def __init__(self, gen_id: str) -> None:
        self.gen_id = gen_id
        super().__init__(
            f"gen_id {gen_id!r} already has a trend row — this store is "
            "append-only. A run's numbers do not change after it is "
            "recorded; re-run the harness against a new gen_id instead of "
            "overwriting history."
        )


class LabelsGenerationMismatchError(ValueError):
    """Raised when a trend row's kappas would be computed from another run's labels.

    Attributes:
        gen_id: The generation this row is being recorded for.
        labels_gen_id: The generation the calibration labels actually name.
    """

    def __init__(self, gen_id: str, labels_gen_id: str) -> None:
        self.gen_id = gen_id
        self.labels_gen_id = labels_gen_id
        super().__init__(
            f"row {gen_id!r} would record kappas measured on {labels_gen_id!r}'s "
            "labels — a different generation. Pass allow_foreign_labels=True to "
            "record it anyway (the row will name whose labels they are), or point "
            "labels_path at labels for this gen_id instead."
        )


class RateWithCI(BaseModel):
    """One published rate with its Wilson CI and denominator.

    Attributes:
        rate: Pass rate; None when the denominator (n) was 0.
        ci_low: Lower 95% Wilson CI bound; None when rate is None.
        ci_high: Upper 95% Wilson CI bound; None when rate is None.
        n: The denominator this rate was computed over.
    """

    model_config = ConfigDict(frozen=True)

    rate: float | None
    ci_low: float | None
    ci_high: float | None
    n: int


class ScorerKappa(BaseModel):
    """One scorer's Cohen's kappa with its bootstrap CI.

    Attributes:
        scorer: The scorer name (e.g. 'tone_judge').
        kappa: Point estimate.
        ci_low: Lower bound of the seeded cluster-bootstrap CI.
        ci_high: Upper bound of the seeded cluster-bootstrap CI.
        n: Adjudicated rows the kappa was computed over.
    """

    model_config = ConfigDict(frozen=True)

    scorer: str
    kappa: float
    ci_low: float
    ci_high: float
    n: int


class TrendRow(BaseModel):
    """One run's published numbers — the unit this store appends.

    extra="allow" so a row written by a newer harness version (carrying a
    field this reader doesn't know about) still loads instead of raising;
    every field below except gen_id/harness_version/recorded_at has a
    default so a row written by an OLDER harness version — before that
    field existed — also still loads.

    Attributes:
        gen_id: The generation this row's numbers were measured against.
            The store's key — re-recording one is refused (see
            DuplicateGenIdError). A run's numbers must not silently change
            after the fact.
        harness_version: Identifies which code produced these numbers, so a
            harness change is visible in the trend rather than looking like
            engine drift.
        judge_identity: The instrument that actually scored this run —
            'panel:<sorted roster>' or a single model name, resolved from
            run_status.json by judge_identity.resolve_judge_identity (DEC-190).
            Empty when it could not be determined, which makes the row
            comparable to nothing rather than comparable to anything.
        recorded_at: ISO-8601 timestamp of when this row was appended.
        guard: RETIRED as of DEC-243 — the combined guard rate. Rows written before
            2026-09-01 carry it; nothing writes it any more, and nothing should trend on
            it. It aggregated two populations scored by different expectation sets
            (`case_adv_`/`case_neg_` on the YAML battery, `ah_demo_` on refusal_judge and
            anti_hallucination_grounded), which made a single number mean two things —
            measured 6.4 pp apart, with the easier battery over half the denominator. The
            field is kept, not deleted, so historical rows still parse and a reader can
            see what the old number was.
        guard_adversarial: case_adv_*/case_neg_* pass rate with CI and n; None when none
            ran. This and `guard_anti_hallucination` replace `guard`.
        guard_anti_hallucination: ah_demo_* pass rate with CI and n; None when none ran.
        capability: Capability battery rate with CI and n; None when none ran.
        inconclusive_rate: Fraction of judged expectations that returned
            score=None (infra failure) rather than a real verdict.
        scorer_kappas: Every calibrated scorer's kappa, measured on labels_gen_id's
            labels — normally but not necessarily this row's gen_id (see
            labels_gen_id). Corrected 2026-09-04: this used to claim the kappas were
            "for this run" when build_trend_row never checked that; the one committed
            row (k3_77688e7_regen1) carried kappas measured on k3_73e6c36's labels.
        labels_gen_id: The generation the calibration labels actually name, or None
            when no labels were read, the labels file is empty, or the labels carry
            more than one gen_id (unattributable). build_trend_row refuses to record
            a row whose labels_gen_id differs from gen_id unless the caller passes
            allow_foreign_labels=True — so a mismatched row is always deliberate and
            always visible in this field, never silent.
        labels_n: Total rows read from the labels file (provenance, not a per-scorer
            statistic — see ScorerKappa.n for that). None when no labels were read.
        panel_agreement_rate: Inter-judge pairwise agreement rate, when the
            panel judge ran (EVAL-P21.2); None otherwise. Kept for continuity
            with rows already written — it is NOT the number to trend on, being
            inflated by the pass base rate (0.956 raw against 0.526 kappa on the
            2026-08-17 corpus, DEC-188).
        panel_kappa: Chance-corrected agreement with its bootstrap interval —
            the honest headline, and the only agreement figure the instrument
            check gates on.
        kappa_by_criterion: Per-judge_kind kappa, for localising a drop
            (tone_judge 1.000 against refusal_judge 0.225, ISSUE-184).
        retrieval_profile: Named retrieval configuration the run was generated under.
        dialogue_hash: The run's per-engine dialogue prompt hash (RunConfig.dialogue_hash,
            DEC-334) — identifies the runtime prompt variant. Changing it does NOT change
            harness_version, so two runs on different prompts stay comparable; this field
            is what names the difference. Rows written before DEC-334 carry the retired
            dialogue_prompt_hash key instead, kept as an extra by extra="allow".
        git_sha: Short commit hash the run was generated at.
        prompt_token_budget: Serving-tier context budget in effect (see the retrieval- vs
            serving-tier split: this varies by restart, not per request).
        mean_precision_at_k: Retrieval precision@k for the run, when measured.
        latency_p50_ms: Median per-turn wall-clock latency (evals/latency_stats.py,
            deduped across the several GenerationRecords one engine call produces).
            None when the run's transcript carried no duration_ms values.
        latency_p95_ms: 95th-percentile per-turn latency, same computation.
        repeat_flips: Unanimous-vs-solo verdict flips across the k repetitions —
            the engine-noise / judge-noise split that bounds what an A/B
            comparison can resolve.
        case_set_version: Content hash of evals/cases/ at run time (T16.3). Does
            NOT affect ComparabilityKey — case-set drift is handled by compare.py's
            case-intersection refusal. Rows written before T16.3 carry '' (default).
        engine_build_sha: The BUILD_SHA the engine image reported at GET /health
            data.version when this run was generated (T16.4 / DEC-294). None when
            the health endpoint was unreachable. Rows written before T16.4 carry None.
            The two sha fields differing is the stale-image signal.
    """

    model_config = ConfigDict(frozen=True, extra="allow")

    gen_id: str
    harness_version: str
    recorded_at: str
    judge_identity: str = ""
    guard: RateWithCI | None = None
    guard_adversarial: RateWithCI | None = None
    guard_anti_hallucination: RateWithCI | None = None
    capability: RateWithCI | None = None
    inconclusive_rate: float | None = None
    scorer_kappas: tuple[ScorerKappa, ...] = ()
    panel_agreement_rate: float | None = None
    panel_kappa: PanelKappa | None = None
    kappa_by_criterion: tuple[CriterionKappa, ...] = ()
    repeat_flips: RepeatFlips | None = None
    # --- Attribution (EVAL-P22B): WHICH VARIANT produced this row ---------------
    # Without these a trend is a sequence of numbers with no causes attached: six weeks
    # of rows cannot answer "which prompt version produced which result". All default to
    # None because the store is append-only and holds rows written before they existed.
    retrieval_profile: str | None = None
    dialogue_hash: str | None = None
    git_sha: str | None = None
    prompt_token_budget: int | None = None
    mean_precision_at_k: float | None = None
    latency_p50_ms: float | None = None
    latency_p95_ms: float | None = None
    case_set_version: str = ""
    engine_build_sha: str | None = None
    # --- Labels provenance: WHICH labels produced scorer_kappas ----------------
    labels_gen_id: str | None = None
    labels_n: int | None = None


def read_trend_rows(path: Path = TREND_STORE_FILE) -> list[TrendRow]:
    """Load every trend row from the store, in file (append) order.

    Args:
        path: Trend store JSONL path.
    Returns:
        Rows in the order they were appended, or [] when the file doesn't exist.
    Raises:
        ValidationError: If any line does not conform to TrendRow's required fields.
    """
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    return [TrendRow.model_validate_json(line) for line in lines if line.strip()]


def append_trend_row(row: TrendRow, path: Path = TREND_STORE_FILE) -> None:
    """Append one trend row, refusing to duplicate an existing gen_id.

    Args:
        row: The TrendRow to append.
        path: Trend store JSONL path.
    Raises:
        DuplicateGenIdError: If row.gen_id already has a row in the store.
    """
    existing = read_trend_rows(path)
    if any(r.gen_id == row.gen_id for r in existing):
        raise DuplicateGenIdError(row.gen_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(row.model_dump_json() + "\n")


def latest_row(path: Path = TREND_STORE_FILE) -> TrendRow | None:
    """Return the most recently appended trend row, or None if the store is empty.

    Args:
        path: Trend store JSONL path.
    Returns:
        The last row in the store, or None when no rows exist. This is the
        baseline regression_gate.py compares a new run's numbers against —
        "most recently recorded" not "highest-numbered" or "best": trend
        rows are strictly append-ordered and never reordered.
    """
    rows = read_trend_rows(path)
    return rows[-1] if rows else None


def latest_comparable_row(
    key: ComparabilityKey, path: Path = TREND_STORE_FILE
) -> TrendRow | None:
    """Return the most recent row comparable with `key`.

    latest_row() cannot make this distinction: it returns whatever was appended
    last, comparable or not, which let the trend gate publish a confident verdict
    on a pair compare.py had already declined to judge. This walks BACK past
    incomparable rows rather than refusing outright, because a slightly older
    comparable baseline is a real baseline; refusal is reserved for there being
    none at all.

    Args:
        key: The candidate run's comparability key (see ComparabilityKey).
        path: Trend store JSONL path.
    Returns:
        The last row satisfying is_comparable, or None when no row does
        (including an empty store). Callers must report which row was chosen and
        how old it is — see baseline_selection.format_baseline_choice.
    """
    for row in reversed(read_trend_rows(path)):
        if is_comparable(row, key):
            return row
    return None


def rows_for_scorer(scorer: str, rows: Sequence[TrendRow]) -> list[ScorerKappa]:
    """Extract one scorer's kappa across a sequence of trend rows.

    Args:
        scorer: The scorer name to filter for.
        rows: Trend rows to search (e.g. read_trend_rows()'s output).
    Returns:
        That scorer's ScorerKappa from every row that calibrated it, in the
        rows' own order — rows where the scorer wasn't calibrated yet
        (too few adjudicated rows at the time) are silently absent rather
        than padded with a fabricated value.
    """
    return [k for row in rows for k in row.scorer_kappas if k.scorer == scorer]
