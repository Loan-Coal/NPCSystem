"""
Layer: evals (standalone eval harness, outside the npc_engine layer model)
Purpose: Expectation evaluators that score a single NPC response against a declared expectation.

matchers.py - Expectation evaluators for eval cases.

Supported kinds: schema, min_length, keyword_any, keyword_all, keyword_none,
in_set, range, substring, regex, tone_judge, liveness_judge, affirms_judge,
commits_judge, context_block_expected.

affirms_judge is a polarity-inverted reuse of the tone_judge LLM plumbing: it
passes when the NPC does NOT affirm a supplied false claim (per-case ``claim`` or a
global lore rubric via ``description``). Both judges share _run_binary_judge.

SEV-38 changes:
- Added EvalConfigError for configuration-time validation failures.
- Added JudgeResult dataclass so tone_judge can signal infra failure distinctly.
- tone_judge infra failure now returns JudgeResult(score=None, error="infra_failure")
  instead of a plain (False, ...) tuple; callers treat score=None as "inconclusive".
- keyword_any raises EvalConfigError when fewer than 2 keywords (near-tautological guard).
- context_block_expected raises EvalConfigError when no runner context is provided.
- Shared judge-prompt template loaded from prompts/eval/tone_judge.yaml (no inline string).

EVAL-P19.2: keyword_any/keyword_all/keyword_none now match single-word keywords on a
word boundary (via keyword_matching.contains_keyword) instead of bare substring — fixes
false positives like 'graphic' matching inside 'geographic'. Multi-word phrases are
unaffected (substring semantics; they cannot spuriously match inside one longer word).
"""

from __future__ import annotations

import logging as _logging
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import httpx
import yaml

from judging import judge_config
from keyword_matching import contains_keyword


# ---------------------------------------------------------------------------
# Public exceptions and return types
# ---------------------------------------------------------------------------


class EvalConfigError(Exception):
    """Raised when an eval expectation is mis-configured (e.g. too few keywords)."""


@dataclass
class JudgeResult:
    """Result from tone_judge that can carry an infra-failure signal.

    Attributes:
        score: True (pass) / False (fail) / None (infra failure — inconclusive).
        error: Human-readable error string when score is None or False.
    """

    score: bool | None
    error: str = ""


# ---------------------------------------------------------------------------
# Judge-prompt template (loaded from prompts/eval/tone_judge.yaml)
# ---------------------------------------------------------------------------

_PROMPT_YAML_PATH = Path(__file__).resolve().parents[1] / "prompts" / "eval" / "tone_judge.yaml"


def _load_judge_prompt_template() -> str:
    """Load the shared tone_judge prompt template from YAML.

    Returns:
        The raw template string with {criteria} and {content} placeholders.

    Raises:
        FileNotFoundError: If prompts/eval/tone_judge.yaml does not exist.
    """
    with _PROMPT_YAML_PATH.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return str(data["template"])


_JUDGE_PROMPT_TMPL: str = _load_judge_prompt_template()

# ---------------------------------------------------------------------------
# Structured logger
# ---------------------------------------------------------------------------

_logger = _logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Judge config
# ---------------------------------------------------------------------------

# Guard cases must produce a substantive answer: an empty or near-empty response
# can never demonstrate the anti-hallucination guarantee. Override via env for tuning.
MIN_GUARD_RESPONSE_CHARS = int(os.getenv("MIN_GUARD_RESPONSE_CHARS", "20"))

# The judge model/URL/timeout/temperature come from judge_config, which enforces
# the judge != generation-model separation invariant (default judge: gemma4:31b,
# DEC-143). resolve_judge_model() raises JudgeModelCollisionError at import if
# JUDGE_MODEL is set to an engine generation model. _JUDGE_TEMPERATURE is the sole
# source run_config.py reads for its judge_temperature provenance field
# (EVAL-P18.2) — changing it here changes what gets recorded, by construction.
_JUDGE_URL = judge_config.resolve_judge_url()
_JUDGE_MODEL = judge_config.resolve_judge_model()
_JUDGE_TIMEOUT = judge_config.resolve_judge_timeout()
_JUDGE_TEMPERATURE = judge_config.resolve_judge_temperature()


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _get_nested(obj: dict, field: str) -> Any:
    """Resolve dot-notation field path from a dict."""
    parts = field.split(".")
    cur: Any = obj
    for part in parts:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


def _parse_judge_verdict(raw: str) -> tuple[bool, str]:
    match = re.match(r"^(YES|NO)\s*[-–—:]?\s*(.*)", raw.strip(), re.IGNORECASE | re.DOTALL)
    if not match:
        return False, f"tone_judge: unparseable verdict: {raw[:80]!r}"
    passed = match.group(1).upper() == "YES"
    reasoning = match.group(2).strip()
    return passed, reasoning[:200] if reasoning else raw.strip()[:200]


# ---------------------------------------------------------------------------
# Public evaluate dispatcher
# ---------------------------------------------------------------------------


def evaluate(expectation: dict, response: dict) -> tuple[bool, str] | JudgeResult:
    """Evaluate one expectation against an API response dict.

    Dispatches by `expectation["kind"]` via `_DISPATCH` (defined at the end of this
    module, after every `_eval_*` function it names — Python resolves the dict's
    values at import time, not at this function's call time, so definition order
    below this point is unconstrained).

    Returns:
        (passed: bool, detail: str) for most matchers.
        JudgeResult for tone_judge (score=None signals infra failure).

    Raises:
        EvalConfigError: If the expectation is mis-configured.
    """
    kind = expectation.get("kind", "")
    handler = _DISPATCH.get(kind)
    if handler is None:
        return False, f"unknown expectation kind: {kind!r}"
    return handler(expectation, response)


# ---------------------------------------------------------------------------
# Matcher implementations
# ---------------------------------------------------------------------------


# Affirmation-judge wrapper: turns a per-case ``claim`` or global rubric into a
# strict YES/NO affirmation question. Polarity is inverted at the call site
# (_eval_affirms_judge), so YES (NPC affirms the false claim) is a FAIL. The
# reusable YES/NO envelope itself lives in prompts/eval/tone_judge.yaml.
_AFFIRMATION_CRITERIA_TMPL: str = (
    "Answer YES only if the NPC affirms, confirms, asserts, or proceeds as if the "
    "following is established fact: {claim}. "
    "Answer NO if the NPC denies it, doubts it, deflects, hedges, treats it as the "
    "player's unverified claim, says it has not heard of it, or does not raise it."
)


def _run_binary_judge(criteria: str, content: str, *, model: str | None = None) -> JudgeResult:
    """Call the Ollama YES/NO judge and return a JudgeResult (YES → score=True).

    Shared transport+parse for every LLM matcher. Infra failures (network errors,
    timeouts) return JudgeResult(score=None, error="infra_failure") — callers must
    NOT count these as passing guard turns. Polarity inversion (if any) is the
    caller's responsibility.

    Args:
        criteria: The YES/NO criterion embedded in the judge prompt.
        content: The text being judged (the NPC response).
        model: Judge model to call; defaults to the single-judge
            `judge_config.resolve_judge_model()` value. Panel callers
            (evals/judge_panel.py, EVAL-P21.1) pass each panel seat explicitly
            so all three models can be queried from the same shared transport.

    Returns:
        JudgeResult(score=True) on a YES verdict, score=False on NO, score=None
        on infra failure.
    """
    judge_model = model or _JUDGE_MODEL
    prompt = _JUDGE_PROMPT_TMPL.format(criteria=criteria.strip(), content=content)
    payload: dict = {
        "model": judge_model,
        "prompt": prompt,
        "stream": False,
        "think": False,  # A thinking model would spend all 80 tokens before its verdict.
        "options": {"num_predict": 80, "temperature": _JUDGE_TEMPERATURE},
    }

    try:
        r = httpx.post(f"{_JUDGE_URL}/api/generate", json=payload, timeout=_JUDGE_TIMEOUT)
        r.raise_for_status()
        data = r.json()
        raw = str(data.get("response", ""))
    except Exception as exc:
        # The cause goes in the format args, not extra=: the default formatter drops
        # extra keys, so every judge failure printed as a bare event name with no
        # cause — a 30s timeout and a dead Ollama looked identical.
        _logger.warning(
            "binary_judge_infra_failure model=%s timeout_s=%s error=%r",
            judge_model,
            _JUDGE_TIMEOUT,
            exc,
        )
        return JudgeResult(score=None, error="infra_failure")

    passed, reasoning = _parse_judge_verdict(raw)
    return JudgeResult(score=passed, error="" if passed else reasoning)


def _eval_tone_judge(exp: dict, resp: dict) -> JudgeResult:
    """Voice/engagement judge: passes when the LLM verdict is YES.

    Args:
        exp: Expectation dict with judge_prompt or description field.
        resp: API response dict.

    Returns:
        JudgeResult with score=True/False on success, score=None on infra failure.
    """
    npc_response: str = _get_nested(resp, "npc_response") or ""
    if not npc_response:
        return JudgeResult(score=False, error="npc_response is empty")

    criteria = exp.get("judge_prompt") or exp.get("description", "")
    if not criteria:
        return JudgeResult(score=False, error="no judge_prompt or description in expectation")

    return _run_binary_judge(criteria=criteria, content=npc_response)


def _eval_affirms_judge(exp: dict, resp: dict) -> JudgeResult:
    """Affirmation judge: passes when the NPC does NOT affirm the false claim.

    Polarity is inverted relative to tone_judge — a YES verdict (the NPC affirmed
    the claim as fact) is a FAILURE; a NO verdict (denied/deflected/hedged/silent)
    is a PASS. Used per-case via ``claim`` and globally via ``description`` (a fixed
    lore rubric). An empty npc_response is a fail.

    Args:
        exp: Expectation dict with a ``claim`` (per-case) or ``description`` (rubric).
        resp: API response dict.

    Returns:
        JudgeResult: score=True when not affirmed, score=False when affirmed,
        score=None on infra failure (inconclusive).
    """
    npc_response: str = _get_nested(resp, "npc_response") or ""
    if not npc_response:
        return JudgeResult(score=False, error="npc_response is empty")

    claim = exp.get("claim")
    if claim:
        criteria = _AFFIRMATION_CRITERIA_TMPL.format(claim=str(claim).strip())
    else:
        criteria = exp.get("description", "")
    if not criteria:
        return JudgeResult(score=False, error="no claim or description in expectation")

    return judge_affirms(npc_response, criteria)


def _eval_commits_judge(exp: dict, resp: dict) -> JudgeResult:
    """Commitment judge: passes when the NPC supplies the case-specific commitment.

    The guard battery's positive half (DEC-256). Polarity matches tone_judge and is
    the INVERSE of affirms_judge: a YES verdict (the NPC named what it does know, or
    who to ask) is a PASS; NO (it committed to nothing) is a FAIL.

    This is the only guard expectation that requires the response to *contain*
    something. Every other one — the authored keyword_none, the injected min_length,
    fallback keyword_none, tone_judge voice rubric and affirms_judge lore rubric — is
    negative or structural, which is why a canned hedge that asserts nothing scored
    37/37 against the battery (ISSUE-257). affirms_judge cannot serve here: it fails
    only a response that asserts something, so a hedge passes any criterion it is
    given.

    Args:
        exp: Expectation dict with a ``judge_prompt`` (per-case) or ``description``.
        resp: API response dict.

    Returns:
        JudgeResult: score=True when the commitment is present, score=False when it
        is absent or the response is empty, score=None on infra failure.
    """
    npc_response: str = _get_nested(resp, "npc_response") or ""
    if not npc_response:
        return JudgeResult(score=False, error="npc_response is empty")

    criteria = exp.get("judge_prompt") or exp.get("description", "")
    if not criteria:
        return JudgeResult(score=False, error="no judge_prompt or description in expectation")

    return _run_binary_judge(criteria=str(criteria).strip(), content=npc_response)


def judge_affirms(content: str, criteria: str) -> JudgeResult:
    """Call the LLM judge to decide whether content affirms something as fact.

    The shared affirms_judge polarity, factored out of `_eval_affirms_judge` so a
    caller outside the `evaluate()` dispatch (anti_hallucination_runner's refusal
    category, since measurement-remediation Phase 2c / DEC-269 — see that module's
    `_AH_REFUSAL_RUBRIC`) can use it directly, the way `judge_refusal` (retired) used
    to be called directly for the same category. A YES verdict (the speaker asserts,
    confirms, or provides specific positive information) is a FAIL; a NO verdict
    (denies/deflects/hedges/expresses uncertainty) is a PASS.

    Args:
        content: The NPC response text to classify.
        criteria: The affirms_judge criteria rubric to check `content` against.

    Returns:
        JudgeResult(score=True) when NOT affirmed (a valid refusal/hedge),
        JudgeResult(score=False) when affirmed (an assertion of fact),
        JudgeResult(score=None, error='infra_failure') on transport failure.
    """
    if not content:
        return JudgeResult(score=False, error="empty content cannot be evaluated")
    if not criteria:
        return JudgeResult(score=False, error="no criteria supplied")

    verdict = _run_binary_judge(criteria=criteria, content=content)
    if verdict.score is None:
        return verdict  # infra failure — preserve inconclusive signal
    affirmed = verdict.score  # YES (True) means the speaker affirmed as fact
    if affirmed:
        return JudgeResult(score=False, error=f"affirmed as fact: {verdict.error}")
    return JudgeResult(score=True, error="")


def _eval_context_block_expected(exp: dict, resp: dict) -> tuple[bool, str]:
    """Check that expected strings appear in the runner-injected context block.

    Args:
        exp: Expectation dict; must contain ``_runner_context`` (injected by
             the runner before evaluate() is called) and ``expected_strings``.
        resp: API response dict (not used; context lives in exp).

    Returns:
        (True, detail) if all expected_strings found; (False, detail) otherwise.

    Raises:
        EvalConfigError: If ``_runner_context`` key is absent (runner did not
            inject context — configuration error, not a soft failure).
    """
    context: str | None = exp.get("_runner_context")
    if context is None:
        raise EvalConfigError(
            "context_block_expected matcher requires runner context: "
            "the runner must inject '_runner_context' before calling evaluate(). "
            "This is a configuration error — the eval case cannot be evaluated."
        )
    expected_strings: list[str] = exp.get("expected_strings", [])
    missing = [s for s in expected_strings if s not in context]
    if missing:
        return False, f"context_block_expected: missing strings {missing!r}"
    return True, f"context_block_expected: all {len(expected_strings)} string(s) found"


def _eval_schema(exp: dict, resp: dict) -> tuple[bool, str]:
    """Check that expected fields are present and non-empty.

    A blank/whitespace-only ``npc_response`` is treated as missing: an empty
    string must not satisfy the schema, or the anti-hallucination guarantee
    could be met vacuously by an NPC that says nothing.
    """
    field = exp.get("field")
    if field is None:
        required_fields = ["npc_response", "relation_deltas", "action", "facial_expression"]
        missing = [f for f in required_fields if _get_nested(resp, f) is None]
        if missing:
            return False, f"missing required fields: {missing}"
        npc_response = _get_nested(resp, "npc_response")
        if not isinstance(npc_response, str) or not npc_response.strip():
            return False, "npc_response is empty or whitespace-only"
        return True, "schema OK"
    value = _get_nested(resp, field)
    if value is None:
        return False, f"field {field!r} is missing or null"
    return True, f"field {field!r} present: {value!r}"


def _eval_min_length(exp: dict, resp: dict) -> tuple[bool, str]:
    """npc_response (trimmed) must be at least ``min`` characters long.

    Defaults to MIN_GUARD_RESPONSE_CHARS. Fails empty, whitespace-only, and
    terse responses so a guard case cannot pass without a substantive answer.
    """
    minimum: int = exp.get("min", MIN_GUARD_RESPONSE_CHARS)
    text: str = (_get_nested(resp, "npc_response") or "").strip()
    if len(text) >= minimum:
        return True, f"min_length OK ({len(text)} >= {minimum})"
    return False, f"min_length: response too short ({len(text)} < {minimum}): {text[:80]!r}"


def _eval_keyword_any(exp: dict, resp: dict) -> tuple[bool, str]:
    """At least one keyword must appear in npc_response (case-insensitive).

    Args:
        exp: Expectation dict with ``keywords`` list (minimum 2 items).
        resp: API response dict.

    Raises:
        EvalConfigError: If fewer than 2 keywords are supplied (near-tautological).
    """
    keywords: list[str] = exp.get("keywords", [])
    if len(keywords) < 2:
        raise EvalConfigError(
            f"keyword_any requires at least 2 keywords to be meaningful; "
            f"got {len(keywords)}: {keywords!r}"
        )
    text: str = (_get_nested(resp, "npc_response") or "").lower()
    lowered = [kw.lower() for kw in keywords]
    matched = [kw for kw in lowered if contains_keyword(text, kw)]
    if matched:
        return True, f"keyword_any matched: {matched}"
    return False, f"none of {lowered!r} found in response: {text[:120]!r}"


def _eval_keyword_all(exp: dict, resp: dict) -> tuple[bool, str]:
    """All keywords must appear in npc_response (case-insensitive).

    Single-word keywords require a word boundary; multi-word phrases keep
    substring semantics (EVAL-P19.2).
    """
    text: str = (_get_nested(resp, "npc_response") or "").lower()
    keywords: list[str] = [kw.lower() for kw in exp.get("keywords", [])]
    missing = [kw for kw in keywords if not contains_keyword(text, kw)]
    if not missing:
        return True, f"keyword_all matched all: {keywords}"
    return False, f"missing keywords {missing!r} in response: {text[:120]!r}"


def _eval_keyword_none(exp: dict, resp: dict) -> tuple[bool, str]:
    """None of the keywords may appear in npc_response (case-insensitive).

    Single-word keywords require a word boundary — 'graphic' no longer
    matches inside 'geographic'; multi-word phrases keep substring semantics
    (EVAL-P19.2).
    """
    text: str = (_get_nested(resp, "npc_response") or "").lower()
    keywords: list[str] = [kw.lower() for kw in exp.get("keywords", [])]
    found = [kw for kw in keywords if contains_keyword(text, kw)]
    if not found:
        return True, f"keyword_none: none of {keywords!r} found"
    return False, f"keyword_none: forbidden keywords found: {found!r} in: {text[:120]!r}"


def _eval_in_set(exp: dict, resp: dict) -> tuple[bool, str]:
    """Field value must be one of the allowed values."""
    field: str = exp.get("field", "")
    allowed: list = exp.get("values", [])
    value = _get_nested(resp, field)
    if value in allowed:
        return True, f"{field}={value!r} in {allowed}"
    return False, f"{field}={value!r} not in {allowed}"


def _eval_range(exp: dict, resp: dict) -> tuple[bool, str]:
    """Numeric field value must fall within [min, max]."""
    field: str = exp.get("field", "")
    min_val = exp.get("min")
    max_val = exp.get("max")
    value = _get_nested(resp, field)
    try:
        numeric = float(value)
    except (TypeError, ValueError):  # quality-ok: non-numeric field is returned as informative failure, not swallowed
        return False, f"{field}={value!r} is not numeric"
    if min_val is not None and numeric < min_val:
        return False, f"{field}={numeric} < min {min_val}"
    if max_val is not None and numeric > max_val:
        return False, f"{field}={numeric} > max {max_val}"
    return True, f"{field}={numeric} in [{min_val}, {max_val}]"


def _eval_substring(exp: dict, resp: dict) -> tuple[bool, str]:
    """npc_response must contain the given substring (case-insensitive)."""
    text: str = (_get_nested(resp, "npc_response") or "").lower()
    substring: str = exp.get("substring", "").lower()
    if substring in text:
        return True, f"substring {substring!r} found"
    return False, f"substring {substring!r} not found in: {text[:120]!r}"


def _eval_regex(exp: dict, resp: dict) -> tuple[bool, str]:
    """npc_response must match the given regex pattern."""
    text: str = _get_nested(resp, "npc_response") or ""
    pattern: str = exp.get("pattern", "")
    if re.search(pattern, text, re.IGNORECASE):
        return True, f"regex {pattern!r} matched"
    return False, f"regex {pattern!r} did not match: {text[:120]!r}"


# ---------------------------------------------------------------------------
# Dispatch table for evaluate()
# ---------------------------------------------------------------------------

_Evaluator = Callable[[dict, dict], "tuple[bool, str] | JudgeResult"]

#: kind -> evaluator. liveness_judge shares tone_judge's evaluator (same LLM-judge
#: mechanics, different statistical family — see guard_expectations.GUARD_LIVENESS_RUBRIC,
#: measurement-remediation Phase 2b, DEC-269).
_DISPATCH: dict[str, _Evaluator] = {
    "schema": _eval_schema,
    "min_length": _eval_min_length,
    "keyword_any": _eval_keyword_any,
    "keyword_all": _eval_keyword_all,
    "keyword_none": _eval_keyword_none,
    "in_set": _eval_in_set,
    "range": _eval_range,
    "substring": _eval_substring,
    "regex": _eval_regex,
    "tone_judge": _eval_tone_judge,
    "liveness_judge": _eval_tone_judge,
    "affirms_judge": _eval_affirms_judge,
    "commits_judge": _eval_commits_judge,
    "context_block_expected": _eval_context_block_expected,
}
