"""
Module: test_verdict_store
Layer: tests
Purpose: A resumed judge run repeats only what is missing or failed.
Dependencies: llm_lab.verdict_store, llm_lab.judge
Used by: pytest
"""

from __future__ import annotations

from pathlib import Path

from llm_lab.judge import JudgeInput, Verdict, View, prompt_sha
from llm_lab.verdict_store import read_verdicts, run_judge

_ITEMS = [
    JudgeInput(key=f"case_{n}", rule="r", player_message="p", reply=f"reply {n}", facts={}, fail_answer="NO")
    for n in range(3)
]


class _FakeJudge:
    """Answers pass, except for keys listed as broken."""

    model = "m"
    digest = "d"

    def __init__(self, broken: set[str]) -> None:
        self.broken = broken
        self.asked: list[str] = []

    def ask(self, item: JudgeInput, view: View) -> Verdict:
        self.asked.append(item.key)
        bad = item.key in self.broken
        return Verdict(
            key=item.key, judge=self.model, digest=self.digest, view=view, prompt_sha=prompt_sha(item, view),
            passed=None if bad else True, reason="", problem="http_error" if bad else None, seconds=1.0,
        )


def test_only_the_failed_item_is_asked_again(tmp_path: Path) -> None:
    path = tmp_path / "verdicts.jsonl"
    run_judge(_FakeJudge({"case_1"}), _ITEMS, "reply", path)
    second = _FakeJudge(set())
    run_judge(second, _ITEMS, "reply", path)
    assert second.asked == ["case_1"]
    assert [v.passed for v in read_verdicts(path)] == [True, True, True]


def test_a_changed_prompt_is_judged_again(tmp_path: Path) -> None:
    path = tmp_path / "verdicts.jsonl"
    run_judge(_FakeJudge(set()), _ITEMS[:1], "reply", path)
    judge = _FakeJudge(set())
    run_judge(judge, [_ITEMS[0].model_copy(update={"rule": "new rule"})], "reply", path)
    assert judge.asked == ["case_0"]


def test_a_torn_last_line_does_not_lose_the_rest(tmp_path: Path) -> None:
    path = tmp_path / "verdicts.jsonl"
    run_judge(_FakeJudge(set()), _ITEMS[:1], "reply", path)
    with path.open("a", encoding="utf-8") as handle:
        handle.write('{"key": "case_')
    run_judge(_FakeJudge(set()), _ITEMS[:2], "reply", path)
    assert [v.key for v in read_verdicts(path)] == ["case_0", "case_1"]
