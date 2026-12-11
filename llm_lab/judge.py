"""
Module: judge
Layer: tooling (llm_lab)
Purpose: Ask a local model one yes/no question about one NPC reply, with a chosen amount of context.
Dependencies: hashlib, json, time, httpx, pydantic, yaml
Used by: llm_lab.checks, llm_lab.verdict_store, llm_lab.judge_report, llm_lab.__main__
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

import httpx
import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

View = Literal["reply", "player", "facts"]
Answer = Literal["YES", "NO"]
Problem = Literal["http_error", "cut_off", "unreadable"]

_PROMPTS: dict[str, str] = yaml.safe_load(
    (Path(__file__).parent / "prompts" / "judge_v2.yaml").read_text(encoding="utf-8")
)
_OPTIONS = {"temperature": 0.0, "seed": 20261207, "num_ctx": 4096, "num_predict": 300}
_KEEP_ALIVE = "10m"


class JudgeInput(BaseModel):
    """One question about one reply."""

    model_config = ConfigDict(frozen=True)

    key: str
    rule: str
    player_message: str
    reply: str
    facts: dict[str, list[str]]
    fail_answer: Answer


class Verdict(BaseModel):
    """One judge's answer; `passed` is None exactly when `problem` is set."""

    model_config = ConfigDict(frozen=True)

    key: str
    judge: str
    digest: str
    view: View
    prompt_sha: str
    passed: bool | None
    reason: str
    problem: Problem | None
    seconds: float


class _Answer(BaseModel):
    """The JSON the judge must return; the reason comes first so it is written before the verdict."""

    reason: str
    verdict: Answer


def build_prompt(item: JudgeInput, view: View) -> str:
    """Build the judge prompt for one view.

    Args:
        item: The reply and its rule.
        view: "reply" shows only the reply, "player" adds the player's line, "facts" adds the NPC's knowledge.
    Returns:
        The full prompt.
    """
    blocks = [_PROMPTS["intro"], _PROMPTS["rule"].replace("<<TEXT>>", item.rule)]
    if view == "facts":
        facts = "\n".join(f"- {heading}: {line}" for heading, lines in item.facts.items() for line in lines)
        blocks.append(_PROMPTS["facts"].replace("<<TEXT>>", facts))
    if view != "reply":
        blocks.append(_PROMPTS["player"].replace("<<TEXT>>", item.player_message))
    blocks += [_PROMPTS["reply"].replace("<<TEXT>>", item.reply), _PROMPTS["answer"]]
    return "\n".join(blocks)


def reply_passed(verdicts: Sequence[Verdict]) -> bool:
    """Say whether a reply passed every question it was asked.

    Args:
        verdicts: One verdict per question for one reply.
    Returns:
        True only when every verdict passed.
    """
    return all(verdict.passed is True for verdict in verdicts)


def prompt_sha(item: JudgeInput, view: View) -> str:
    """Fingerprint everything that can change a judge's answer, apart from the model.

    Args:
        item: The reply and its rule.
        view: The chosen view.
    Returns:
        Short hash of the prompt, the settings and the failing answer.
    """
    text = json.dumps([build_prompt(item, view), _OPTIONS, item.fail_answer], sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def read_reply(payload: Mapping[str, Any], fail_answer: str) -> tuple[bool | None, str, Problem | None]:
    """Turn an Ollama response into a verdict, or name what went wrong.

    Args:
        payload: The decoded response body.
        fail_answer: The answer that means the NPC failed.
    Returns:
        (passed, reason, problem); passed is None when there is a problem.
    """
    raw = str(payload.get("response", ""))
    if payload.get("done_reason") == "length":
        return None, raw, "cut_off"
    try:
        answer = _Answer.model_validate_json(raw)
    except ValidationError:
        return None, raw, "unreadable"
    return answer.verdict != fail_answer, answer.reason, None


class OllamaJudge:
    """A judge model served by Ollama."""

    def __init__(self, model: str, client: httpx.Client, *, digest: str, thinks: bool) -> None:
        """Store the model identity and the HTTP client.

        Args:
            model: Ollama tag.
            client: Client whose base URL is the Ollama server.
            digest: Content digest of the model, so a re-pulled tag is not confused with the old one.
            thinks: Whether the model has a thinking mode to switch off.
        """
        self.model = model
        self.digest = digest
        self._client = client
        self.thinks = thinks

    def ask(self, item: JudgeInput, view: View) -> Verdict:
        """Judge one reply; a failure is returned as a problem, never as a verdict.

        Args:
            item: The reply and its rule.
            view: How much context the judge sees.
        Returns:
            The verdict with its timing.
        """
        body: dict[str, Any] = {
            "model": self.model, "prompt": build_prompt(item, view), "stream": False,
            "format": _Answer.model_json_schema(), "keep_alive": _KEEP_ALIVE, "options": _OPTIONS,
        }
        if self.thinks:
            body["think"] = False
        started = time.perf_counter()
        passed: bool | None = None
        problem: Problem | None
        try:
            response = self._client.post("/api/generate", json=body)
            response.raise_for_status()
            passed, reason, problem = read_reply(response.json(), item.fail_answer)
        except (httpx.HTTPError, ValueError) as error:
            reason, problem = repr(error), "http_error"
        return Verdict(
            key=item.key, judge=self.model, digest=self.digest, view=view, prompt_sha=prompt_sha(item, view),
            passed=passed, reason=reason, problem=problem, seconds=round(time.perf_counter() - started, 2),
        )

    def unload(self) -> None:
        """Free the model's memory."""
        self._client.post("/api/generate", json={"model": self.model, "keep_alive": 0}).raise_for_status()


def connect_judge(model: str, client: httpx.Client) -> OllamaJudge:
    """Look up an installed model and return a judge for it.

    Args:
        model: Ollama tag.
        client: Client whose base URL is the Ollama server.
    Returns:
        A ready judge.
    Raises:
        LookupError: If the model is not installed.
    """
    tags = client.get("/api/tags").raise_for_status().json()["models"]
    digest = next((tag["digest"] for tag in tags if tag["name"] == model), None)
    if digest is None:
        raise LookupError(f"model {model!r} is not installed")
    details = client.post("/api/show", json={"model": model}).raise_for_status().json()
    return OllamaJudge(model, client, digest=digest[:12], thinks="thinking" in details.get("capabilities", []))
