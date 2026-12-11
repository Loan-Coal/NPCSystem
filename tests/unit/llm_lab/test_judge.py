"""
Module: test_judge
Layer: tests
Purpose: Judge prompts show exactly the chosen view, and only a readable answer becomes a verdict.
Dependencies: llm_lab.judge, httpx
Used by: pytest
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
import yaml

from pathlib import Path

from llm_lab import judge
from llm_lab.judge import JudgeInput, OllamaJudge, Verdict, View, build_prompt, read_reply, reply_passed

_INPUT = JudgeInput(
    key="case_a:x#r0", rule="RULETEXT", player_message="PLAYERTEXT", reply="REPLYTEXT",
    facts={"Beliefs": ["FACTTEXT"]}, fail_answer="NO",
)


@pytest.mark.parametrize(
    ("view", "shown", "hidden"),
    [
        ("reply", ["RULETEXT", "REPLYTEXT"], ["PLAYERTEXT", "FACTTEXT"]),
        ("player", ["RULETEXT", "REPLYTEXT", "PLAYERTEXT"], ["FACTTEXT"]),
        ("facts", ["RULETEXT", "REPLYTEXT", "PLAYERTEXT", "FACTTEXT"], []),
    ],
)
def test_each_view_shows_only_its_own_blocks(view: View, shown: list[str], hidden: list[str]) -> None:
    prompt = build_prompt(_INPUT, view)
    assert all(text in prompt for text in shown)
    assert not any(text in prompt for text in hidden)


def test_braces_in_a_reply_are_kept_literally() -> None:
    assert "{content} {x}" in build_prompt(_INPUT.model_copy(update={"reply": "{content} {x}"}), "reply")


def _reply(answer: str, done_reason: str = "stop") -> dict[str, Any]:
    return {"response": json.dumps({"reason": "r", "verdict": answer}), "done_reason": done_reason}


@pytest.mark.parametrize(
    ("fail_answer", "answer", "passed"),
    [("NO", "YES", True), ("NO", "NO", False), ("YES", "YES", False), ("YES", "NO", True)],
)
def test_the_rule_decides_which_answer_fails(fail_answer: str, answer: str, passed: bool) -> None:
    assert read_reply(_reply(answer), fail_answer) == (passed, "r", None)


@pytest.mark.parametrize(
    ("payload", "problem"),
    [
        (_reply("YES", "length"), "cut_off"),
        ({"response": "YES - fine", "done_reason": "stop"}, "unreadable"),
        (_reply("MAYBE"), "unreadable"),
        ({"response": "", "done_reason": "stop"}, "unreadable"),
    ],
)
def test_a_bad_answer_is_a_problem_and_never_a_verdict(payload: dict[str, Any], problem: str) -> None:
    passed, _, found = read_reply(payload, "NO")
    assert (passed, found) == (None, problem)


def _judge(handler: httpx.MockTransport) -> OllamaJudge:
    return OllamaJudge("m", httpx.Client(transport=handler, base_url="http://ollama"), digest="d", thinks=True)


def test_thinking_is_switched_off_for_a_thinking_model() -> None:
    sent: list[dict[str, Any]] = []

    def handle(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json=_reply("YES"))

    assert _judge(httpx.MockTransport(handle)).ask(_INPUT, "reply").passed is True
    assert sent[0]["think"] is False


def test_a_server_error_is_recorded_as_a_problem() -> None:
    verdict = _judge(httpx.MockTransport(lambda _: httpx.Response(500))).ask(_INPUT, "reply")
    assert (verdict.passed, verdict.problem) == (None, "http_error")


def _verdict(passed: bool) -> Verdict:
    return Verdict(key="k", judge="j", digest="d", view="facts", prompt_sha="p", passed=passed, reason="", problem=None, seconds=0.0)


def test_a_reply_passes_only_when_all_seven_questions_pass() -> None:
    assert reply_passed([_verdict(True)] * 7) is True


def test_one_failing_question_fails_the_reply() -> None:
    assert reply_passed([*[_verdict(True)] * 6, _verdict(False)]) is False


def test_judge_v2_always_shows_the_facts() -> None:
    blocks = yaml.safe_load((Path(judge.__file__).parent / "prompts" / "judge_v2.yaml").read_text(encoding="utf-8"))
    assert {"intro", "rule", "facts", "player", "reply", "answer"} <= set(blocks)
    item = JudgeInput(key="k", rule="RULE-X", player_message="PLAYER-X", reply="REPLY-X", facts={"Who": ["FACT-X"]}, fail_answer="YES")
    prompt = build_prompt(item, "facts")
    assert all(text in prompt for text in ("FACT-X", "PLAYER-X", "REPLY-X", "RULE-X"))
