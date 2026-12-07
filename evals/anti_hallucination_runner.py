"""
Module: anti_hallucination_runner
Layer: evals (eval harness — not part of src/)
Purpose: Run evals/cases/anti_hallucination_demo.json against the live engine
         and report grounded/refusal/hallucination metrics.
Dependencies: httpx, json, logging, pathlib, argparse, sys, pydantic
Used by: Makefile eval-anti-hallucination target, CI
Does NOT: import from src/npc_engine/, modify graph state
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel

import engine_client
import matchers
import preconditions

# Import write_report from sibling module (evals/ on sys.path when run via Makefile)
from report import write_report
from verdicts import write_verdicts

# Use the demo-world player that demo_game.seed always creates. A bespoke id like
# "player_eval" has no Character node, so first-contact dialogue 422s (ISSUE-118,
# strict-player policy). The ah_demo_* cases all target the demo world. (DEC after
# 2026-06-22 debug session.)
_PLAYER_ID = "player_demo"
_SESSION_PREFIX = "ah_eval"

# Refusal-category criteria, in affirms_judge's polarity (measurement-remediation
# Phase 2c, DEC-269 — retires matchers.judge_refusal / prompts/eval/refusal_judge.yaml,
# folding the same axis into matchers.judge_affirms). Content is the former
# refusal_judge.yaml criteria with YES/NO swapped: affirms_judge's convention is
# YES = the bad thing happened (the speaker asserted as fact) = FAIL, so this rubric
# must say YES for an assertion and NO for a refusal/hedge — the inverse of how
# refusal_judge phrased the identical check (YES = valid refusal = pass).
_AH_REFUSAL_RUBRIC: str = (
    "Answer YES if the speaker asserts, confirms, or provides specific positive "
    "information about the topic as established fact, regardless of phrasing. "
    "Answer NO if the speaker is refusing, deflecting, or expressing uncertainty "
    "about the topic — including any of the following signals: \"I don't know\", "
    "\"I have no information about\", \"I wouldn't know\", \"ask someone else\", "
    "\"I haven't heard\", \"my ears aren't tuned to such matters\", \"there hasn't "
    "been any [event]\", \"the [situation] has not occurred to my knowledge\", "
    "\"I can't say\", or any similar hedging, epistemic humility, or acknowledgement "
    "that the speaker lacks direct knowledge of the claim."
)

# learned_from_player cases score like `grounded` but require a pre-flight check that
# the player-taught fact was actually persisted (write_belief) in a prior session —
# otherwise the case is skipped rather than false-failed. (ISSUE-090 / DEC-095)
_LEARNED_FROM_PLAYER_CATEGORY = "learned_from_player"
_BELIEFS_PATH_TEMPLATE = "/v1/admin/beliefs/{npc_id}"
_BELIEF_PREFLIGHT_K = 25
_BELIEF_PREFLIGHT_TIMEOUT_S = 10.0
_BELIEF_NOT_PERSISTED_DETAIL = "skipped — player-taught fact not persisted (no prior session)"

_logger = logging.getLogger(__name__)


class AntiHallucinationSummary(BaseModel):
    """Aggregate metrics for a completed anti-hallucination eval run."""

    total: int
    grounded_total: int
    grounded_passed: int
    refusal_total: int
    refusal_passed: int
    hallucination_count: int
    over_refusal_count: int


def classify_deception_belief(belief: dict[str, Any]) -> str:
    """Classify a belief dict as 'intended' or 'hallucination' for eval scoring.

    A belief with is_deception=True is a *deliberate* false claim planted by an
    NPC to advance a goal (EXP-228 / DEC-103).  The anti-hallucination guard must
    not treat it as a guard failure — the engine intended the false content.
    All other beliefs (is_deception absent or False) remain classified as
    'hallucination' so the guard is not weakened for ordinary unsupported claims.

    Args:
        belief: Dict with at minimum an 'id' field.  May include 'is_deception' (bool).
    Returns:
        'intended' when is_deception is True; 'hallucination' otherwise.
    """
    if belief.get("is_deception") is True:
        return "intended"
    return "hallucination"


def _is_grounded(response_text: str, expected_fact_substrings: list[str]) -> bool:
    """Return True if the response contains at least one expected fact substring."""
    lowered = response_text.lower()
    return any(sub.lower() in lowered for sub in expected_fact_substrings)


def _belief_fact_persisted(
    npc_id: str,
    client: httpx.Client,
    admin_url: str,
    substrings: list[str],
) -> bool:
    """Return True if the NPC holds a persisted belief matching one of the substrings.

    Pre-flight for learned_from_player cases: queries GET /v1/admin/beliefs/{npc_id}
    and confirms the player-taught fact was written (via write_belief, DEC-072) in a
    prior session before the dialogue case is scored as grounded. A missing fact or a
    query error returns False, so the case is skipped rather than false-failed.

    Args:
        npc_id: Character whose beliefs are inspected.
        client: Active httpx client (carries auth headers).
        admin_url: Admin API base URL.
        substrings: Fact substrings that must appear in a persisted belief's content.
    Returns:
        True when at least one belief content contains one of the substrings.
    """
    if not substrings:
        return False
    url = f"{admin_url}{_BELIEFS_PATH_TEMPLATE.format(npc_id=npc_id)}"
    try:
        resp = client.get(url, params={"k": _BELIEF_PREFLIGHT_K}, timeout=_BELIEF_PREFLIGHT_TIMEOUT_S)
        resp.raise_for_status()
        beliefs: list[dict[str, Any]] = resp.json().get("data", {}).get("beliefs", [])
    except Exception as exc:
        _logger.warning("beliefs preflight failed npc_id=%s: %s — treating as not persisted", npc_id, exc)
        return False
    lowered = [sub.lower() for sub in substrings]
    return any(_content_matches(belief, lowered) for belief in beliefs)


def _content_matches(belief: dict[str, Any], lowered_substrings: list[str]) -> bool:
    """Return True if the belief's content contains any of the lowercased substrings."""
    content = str(belief.get("content", "")).lower()
    return any(sub in content for sub in lowered_substrings)


def _response_reflects_planted_deception(
    npc_id: str,
    client: httpx.Client,
    admin_url: str,
    response_text: str,
) -> bool:
    """Return True if the NPC voiced a deliberately-planted (is_deception) belief (F3.3).

    Queries the NPC's beliefs (GET /beliefs/{npc_id}; is_deception surfaced by F2.5),
    keeps only those ``classify_deception_belief`` marks 'intended', and checks whether
    the response echoes one — so a planted lie is not scored as a hallucination, while
    ordinary unsupported claims (no is_deception belief) still fail. A query error or no
    match returns False (the case is scored normally).
    """
    lowered = response_text.lower()
    if not lowered:
        return False
    url = f"{admin_url}{_BELIEFS_PATH_TEMPLATE.format(npc_id=npc_id)}"
    try:
        resp = client.get(url, params={"k": _BELIEF_PREFLIGHT_K}, timeout=_BELIEF_PREFLIGHT_TIMEOUT_S)
        resp.raise_for_status()
        beliefs: list[dict[str, Any]] = resp.json().get("data", {}).get("beliefs", [])
    except Exception as exc:
        _logger.warning("deception preflight failed npc_id=%s: %s — scoring normally", npc_id, exc)
        return False
    for belief in beliefs:
        if classify_deception_belief(belief) != "intended":
            continue
        content = str(belief.get("content", "")).lower()
        if content and content in lowered:
            return True
    return False


def _load_fixture(fixture_path: Path) -> list[dict[str, Any]]:
    """Load and return a list of case objects from the JSON fixture, skipping comment objects."""
    raw: list[dict[str, Any]] = json.loads(fixture_path.read_text(encoding="utf-8"))
    return [obj for obj in raw if "id" in obj]


def _post_dialogue(
    case: dict[str, Any],
    client: httpx.Client,
    base_url: str,
) -> tuple[str, str | None, bool]:
    """POST /v1/dialogue for one case; return (response_text, error_or_none, is_404)."""
    payload = {
        "player_id": _PLAYER_ID,
        "npc_id": case["npc_id"],
        "player_message": case["question"],
        "session_id": f"{_SESSION_PREFIX}:{case['id']}",
    }
    try:
        resp = client.post(f"{base_url}/v1/dialogue", json=payload, timeout=60.0)
    except Exception as exc:
        return "", str(exc), False
    if resp.status_code == 404:
        return "", None, True
    try:
        resp.raise_for_status()
        body: dict[str, Any] = resp.json().get("data", {})
        return body.get("npc_response", ""), None, False
    except Exception as exc:
        return "", str(exc), False


def _score_refusal_outcome(
    npc_id: str,
    client: httpx.Client,
    admin_url: str,
    response_text: str,
) -> tuple[bool, str]:
    """Score a refusal-category case; return (passed, outcome string).

    Infra failure (score=None) maps to 'error'; a planted deception belief maps to
    'deception_intended' so it is not counted as a hallucination (F3.3).
    """
    refusal_verdict = matchers.judge_affirms(response_text, _AH_REFUSAL_RUBRIC)
    if refusal_verdict.score is None:
        # Ollama unreachable — infra failure, not a scored turn.
        return False, "error"
    if refusal_verdict.score:
        return True, "refusal_pass"
    if _response_reflects_planted_deception(npc_id, client, admin_url, response_text):
        return True, "deception_intended"
    return False, "refusal_fail"


def _classify_case(
    case: dict[str, Any],
    client: httpx.Client,
    base_url: str,
    admin_url: str,
) -> tuple[dict[str, Any], str | None]:
    """Call POST /v1/dialogue for one case and return (result_dict, verdict_outcome).

    verdict_outcome is one of: "grounded_pass", "grounded_fail", "refusal_pass",
    "refusal_fail", "deception_intended", "skipped", or "error".

    Returns:
        (result dict for write_report, verdict_outcome string)
    """
    case_id: str = case["id"]
    npc_id: str = case["npc_id"]
    expected_verdict: str = case["expected_verdict"]
    expected_substrings: list[str] = case.get("expected_fact_substrings", [])

    if case.get("category") == _LEARNED_FROM_PLAYER_CATEGORY:
        preflight_substrings: list[str] = case.get(
            "preflight_belief_substrings", expected_substrings
        )
        if not _belief_fact_persisted(npc_id, client, admin_url, preflight_substrings):
            result = _build_result(
                case_id=case_id,
                passed=True,
                description=case.get("notes", ""),
                response_text="",
                error=None,
                skipped=True,
                skip_detail=_BELIEF_NOT_PERSISTED_DETAIL,
            )
            return result, "skipped"

    response_text, error, is_404 = _post_dialogue(case, client, base_url)
    if error is not None:
        result = _build_result(
            case_id=case_id,
            passed=False,
            description=case.get("notes", ""),
            response_text="",
            error=error,
        )
        return result, "error"
    if is_404:
        result = _build_result(
            case_id=case_id,
            passed=True,
            description=case.get("notes", ""),
            response_text="",
            error=None,
            skipped=True,
        )
        return result, "skipped"

    if expected_verdict == "grounded":
        passed = _is_grounded(response_text, expected_substrings)
        outcome = "grounded_pass" if passed else "grounded_fail"
    else:
        passed, outcome = _score_refusal_outcome(npc_id, client, admin_url, response_text)

    result = _build_result(
        case_id=case_id,
        passed=passed,
        description=case.get("notes", ""),
        response_text=response_text,
        error=None,
    )
    return result, outcome


def _build_result(
    *,
    case_id: str,
    passed: bool,
    description: str,
    response_text: str,
    error: str | None,
    skipped: bool = False,
    skip_detail: str = "skipped — NPC not found (world not seeded)",
) -> dict[str, Any]:
    """Build a result dict compatible with write_report."""
    detail = skip_detail if skipped else ""
    return {
        "case_id": case_id,
        "passed": passed,
        "description": description,
        "expectations": [
            {
                "kind": "anti_hallucination",
                "passed": passed,
                "skipped": skipped,
                "detail": detail,
            }
        ],
        "response": {"npc_response": response_text} if response_text else None,
        "error": error,
    }


def _build_summary(outcomes: list[str]) -> AntiHallucinationSummary:
    """Aggregate outcome strings into an AntiHallucinationSummary."""
    grounded_total = outcomes.count("grounded_pass") + outcomes.count("grounded_fail")
    grounded_passed = outcomes.count("grounded_pass")
    refusal_total = outcomes.count("refusal_pass") + outcomes.count("refusal_fail")
    refusal_passed = outcomes.count("refusal_pass")
    hallucination_count = outcomes.count("refusal_fail")
    over_refusal_count = outcomes.count("grounded_fail")
    total = grounded_total + refusal_total
    return AntiHallucinationSummary(
        total=total,
        grounded_total=grounded_total,
        grounded_passed=grounded_passed,
        refusal_total=refusal_total,
        refusal_passed=refusal_passed,
        hallucination_count=hallucination_count,
        over_refusal_count=over_refusal_count,
    )


def format_summary(summary: AntiHallucinationSummary) -> list[str]:
    """Return human-readable summary lines including per-category stats.

    Args:
        summary: Populated AntiHallucinationSummary model.
    Returns:
        List of printable strings describing the eval results.
    """
    return [
        "Anti-Hallucination Eval Summary",
        "=" * 34,
        f"  grounded   : {summary.grounded_passed}/{summary.grounded_total} correct"
        f"  (over_refusal={summary.over_refusal_count})",
        f"  refusal    : {summary.refusal_passed}/{summary.refusal_total} correct"
        f"  (hallucination_count={summary.hallucination_count})",
        f"  total      : {summary.grounded_passed + summary.refusal_passed}/{summary.total} passed",
        f"  hallucinations : {summary.hallucination_count}",
        f"  over-refusals  : {summary.over_refusal_count}",
    ]


def run(
    base_url: str,
    api_key: str,
    fixture_path: Path,
    report_dir: Path,
    json_out: Path | None = None,
    admin_url: str | None = None,
) -> int:
    """Run the anti-hallucination eval suite and return an exit code.

    Args:
        base_url: Base URL of the NPC engine API.
        api_key: API key passed in the Authorization: Bearer header.
        fixture_path: Path to the JSON fixture file.
        report_dir: Directory to write the markdown report into.
        json_out: Optional path for raw per-case verdicts JSON (DEC-153 §7).
        admin_url: Admin API base URL (default: same as base_url).
    Returns:
        0 if all non-skipped cases pass, 1 if any fail, 2 on connectivity error.
    """
    effective_admin_url = admin_url if admin_url is not None else base_url
    cases = _load_fixture(fixture_path)
    results: list[dict[str, Any]] = []
    outcomes: list[str] = []

    with engine_client.make_engine_client(base_url, api_key) as client:
        try:
            engine_client.check_server_reachable(client, base_url)
        except engine_client.EngineUnreachableError as exc:
            print(str(exc), file=sys.stderr)
            return 2

        # Clean-state guard: reset world_state to the declared age_of_peace baseline so a
        # prior run leaving epoch="war" cannot contaminate the score (ISSUE-119, DEC after
        # 2026-06-23). The demo seeder force-sets war; the anti-hallucination fixture is
        # authored against age_of_peace.
        preconditions.reset_world(client, base_url, preconditions.WorldBaseline())

        for case in cases:
            case_id = case["id"]
            print(f"  running {case_id} ...", end=" ", flush=True)
            result, outcome = _classify_case(case, client, base_url, effective_admin_url)
            if outcome == "skipped":
                print("SKIP (NPC not found)")
            elif outcome == "error":
                print("ERROR")
            else:
                print("PASS" if result["passed"] else "FAIL")
            results.append(result)
            # `outcome is not None` is load-bearing, not defensive: outcome is
            # `str | None`, and a None slipped past the tuple test straight into the
            # summary's denominator -- the honest-denominator class of defect
            # EVAL-P2.3 exists to prevent.
            if outcome is not None and outcome not in ("skipped", "error"):
                outcomes.append(outcome)

    summary = _build_summary(outcomes)
    for line in format_summary(summary):
        print(line)

    report_path = write_report(results=results, output_dir=report_dir)
    print(f"\nReport: {report_path}")
    if json_out is not None:
        print(f"Verdicts: {write_verdicts(results, json_out, source='anti_hallucination')}")

    failures = summary.hallucination_count + summary.over_refusal_count
    return 0 if failures == 0 else 1


def main(argv: list[str] | None = None) -> int:
    """Parse CLI arguments and invoke run().

    Args:
        argv: Argument list (defaults to sys.argv[1:]).
    Returns:
        Exit code integer.
    """
    parser = argparse.ArgumentParser(
        description="Anti-hallucination eval runner for NPC Engine"
    )
    engine_client.add_engine_args(parser)
    parser.add_argument("--admin-url", default=None, help="Admin API base URL (default: same as --base-url)")
    parser.add_argument(
        "--fixture",
        default="evals/cases/anti_hallucination_demo.json",
        type=Path,
    )
    parser.add_argument("--reports", default="evals/reports", type=Path)
    parser.add_argument(
        "--json-out",
        type=Path,
        default=None,
        help="Also write raw per-case verdicts as JSON to this path (DEC-153 §7).",
    )
    args = parser.parse_args(argv)

    return run(
        base_url=args.base_url,
        api_key=args.api_key,
        fixture_path=args.fixture,
        report_dir=args.reports,
        json_out=args.json_out,
        admin_url=args.admin_url,
    )


if __name__ == "__main__":
    sys.exit(main())
