"""
Module: test_judge_commands
Layer: tests
Purpose: A judge run frees the GPU however it ends, and refuses to start while the GPU is in use.
Dependencies: pytest, httpx, llm_lab.judge_commands
Used by: pytest
"""

from __future__ import annotations

import runpy
from pathlib import Path

import httpx
import pytest
import yaml

from llm_lab import __main__ as lab_main
from llm_lab import judge_commands, label_batch
from llm_lab.checks import load_checks
from llm_lab.gpu_lock import GpuBusyError
from llm_lab.golden_snapshot import SnapshotItem
from llm_lab.judge import JudgeInput, Verdict, View, prompt_sha, reply_passed


class _FakeJudge:
    model = "fake:1b"
    digest = "abc"

    def __init__(self, lock: Path, ask_error: BaseException | None = None, unload_error: Exception | None = None) -> None:
        self.unloaded_under_lock: list[bool] = []
        self.asked = 0
        self._lock, self._ask_error, self._unload_error = lock, ask_error, unload_error

    def ask(self, item: JudgeInput, view: View) -> Verdict:
        self.asked += 1
        if self._ask_error:
            raise self._ask_error
        return Verdict(
            key=item.key, judge=self.model, digest=self.digest, view=view, prompt_sha=prompt_sha(item, view),
            passed=None, reason="", problem="unreadable", seconds=1.0,
        )

    def unload(self) -> None:
        self.unloaded_under_lock.append(self._lock.exists())
        if self._unload_error:
            raise self._unload_error


@pytest.fixture
def lock(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "gpu.lock"
    monkeypatch.setenv("GPU_LOCK_DIR", str(path))
    monkeypatch.setattr(judge_commands, "_CHECK_FILE", tmp_path / "checks.jsonl")
    monkeypatch.setattr(judge_commands, "_VERDICT_FILE", tmp_path / "verdicts.jsonl")
    return path


def _use(monkeypatch: pytest.MonkeyPatch, judge: _FakeJudge) -> None:
    monkeypatch.setattr(judge_commands, "connect_judge", lambda model, client: judge)


def test_interrupted_run_unloads_the_model_before_releasing_the_lock(
    lock: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    judge = _FakeJudge(lock, ask_error=KeyboardInterrupt())
    _use(monkeypatch, judge)
    with pytest.raises(KeyboardInterrupt):
        judge_commands.judge_command("fake:1b", [], [])
    assert judge.unloaded_under_lock == [True]
    assert not lock.exists()


def test_failed_unload_is_reported(
    lock: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _use(monkeypatch, _FakeJudge(lock, unload_error=httpx.ConnectError("gone")))
    assert judge_commands.judge_command("fake:1b", [], []) == 1
    assert "gone" in capsys.readouterr().err
    assert not lock.exists()


def test_missing_verdicts_count_as_wrong_checks(
    lock: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _use(monkeypatch, _FakeJudge(lock))
    assert judge_commands.judge_command("fake:1b", [], []) == 0
    assert f"0/{len(load_checks())} checks right" in capsys.readouterr().out


def test_busy_gpu_stops_the_run_before_any_question(
    lock: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def busy(path: Path) -> None:
        raise GpuBusyError("GPU is in use by AssetLab")

    judge = _FakeJudge(lock)
    _use(monkeypatch, judge)
    monkeypatch.setattr(judge_commands, "gpu_lock", busy)
    assert judge_commands.judge_command("fake:1b", [], []) == 1
    assert judge.asked == 0
    assert judge.unloaded_under_lock == []
    assert "AssetLab" in capsys.readouterr().err


def test_the_ollama_address_can_be_overridden(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_LAB_OLLAMA_URL", "http://elsewhere:1")
    address = runpy.run_path(str(judge_commands.__file__))["OLLAMA_URL"]
    assert address == "http://elsewhere:1"


# --- `judge MODEL --questions`: prove the judge sound, then ask the seven questions of every reply ---

_DRAFT = yaml.safe_load(label_batch.QUESTIONS.read_text(encoding="utf-8"))
_QUESTION_NAMES = list(_DRAFT["questions"])
_EXPECTED = {
    (q["rule"], c["player"], c["reply"]): c["passes"] for q in _DRAFT["questions"].values() for c in q["checks"]
}


class _QuestionJudge:
    """Answers the checks right (or inverted, or wrong on one), and fails one chosen question on real replies."""

    model = "fake:1b"
    digest = "abc"

    def __init__(self, *, inverted: bool = False, wrong_check: str | None = None, failing_rule: str | None = None) -> None:
        self.items: list[JudgeInput] = []
        self.unloaded = 0
        self._inverted, self._wrong_check, self._failing_rule = inverted, wrong_check, failing_rule

    def ask(self, item: JudgeInput, view: View) -> Verdict:
        self.items.append(item)
        expected = _EXPECTED.get((item.rule, item.player_message, item.reply))
        if expected is None:
            passed = item.rule != self._failing_rule
        else:
            passed = expected != (self._inverted or item.key == self._wrong_check)
        return Verdict(
            key=item.key, judge=self.model, digest=self.digest, view=view, prompt_sha=prompt_sha(item, view),
            passed=passed, reason="r", problem=None, seconds=0.1,
        )

    def unload(self) -> None:
        self.unloaded += 1


def _snapshot(number: int) -> SnapshotItem:
    return SnapshotItem(
        batch=3, number=number, key=f"scene{number}@m", scene=f"scene{number}", model="m", npc_name="Berta",
        player=f"Player line {number}", reply=f"Reply number {number}", facts={"Who": ["Berta, a shepherd."]},
        context={}, request_sha="r", scene_sha="s",
    )


def _rows(path: Path) -> list[Verdict]:
    return [Verdict.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def test_an_inverted_judge_stops_at_the_checks(
    lock: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    judge = _QuestionJudge(inverted=True)
    _use(monkeypatch, judge)
    assert judge_commands.questions_command("fake:1b", [_snapshot(1), _snapshot(2)]) == 2
    out = capsys.readouterr()
    assert "check_facts_1" in out.out + out.err
    assert not (tmp_path / "verdicts.jsonl").exists()
    assert len(judge.items) == len(load_checks())
    assert judge.unloaded == 1


def test_one_wrong_check_stops_the_run_and_is_named(
    lock: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _use(monkeypatch, _QuestionJudge(wrong_check="check_voice_3"))
    assert judge_commands.questions_command("fake:1b", [_snapshot(1)]) == 2
    out = capsys.readouterr()
    assert "check_voice_3" in out.out + out.err
    assert not (tmp_path / "verdicts.jsonl").exists()


def test_a_correct_judge_stores_seven_rows_per_reply(
    lock: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replies = [_snapshot(1), _snapshot(2)]
    judge = _QuestionJudge()
    _use(monkeypatch, judge)
    assert judge_commands.questions_command("fake:1b", replies) == 0
    rows = _rows(tmp_path / "verdicts.jsonl")
    assert len(rows) == 14
    assert len({row.key for row in rows}) == 14
    for reply in replies:
        own = [row for row in rows if reply.key in row.key]
        assert sorted(name for name in _QUESTION_NAMES if any(name in row.key for row in own)) == sorted(_QUESTION_NAMES)
        assert len(own) == 7
    assert all(row.view == "facts" for row in rows)


def test_each_question_is_asked_with_its_own_rule_and_the_replys_words(
    lock: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    judge = _QuestionJudge()
    _use(monkeypatch, judge)
    judge_commands.questions_command("fake:1b", [_snapshot(1)])
    asked = [item for item in judge.items if not item.key.startswith("check_")]
    assert [item.rule for item in asked] == [q["rule"] for q in _DRAFT["questions"].values()]
    assert [item.fail_answer for item in asked] == [q["fail_answer"] for q in _DRAFT["questions"].values()]
    assert {(item.player_message, item.reply, tuple(item.facts)) for item in asked} == {
        ("Player line 1", "Reply number 1", ("Who",))
    }


def test_a_failing_question_is_stored_as_a_fail_and_fails_the_reply(
    lock: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, _QuestionJudge(failing_rule=_DRAFT["questions"]["certainty"]["rule"]))
    assert judge_commands.questions_command("fake:1b", [_snapshot(1)]) == 0
    rows = _rows(tmp_path / "verdicts.jsonl")
    assert [row.passed for row in rows].count(False) == 1
    assert "certainty" in next(row.key for row in rows if row.passed is False)
    assert reply_passed(rows) is False


def test_a_rerun_does_not_ask_again(lock: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _use(monkeypatch, _QuestionJudge())
    judge_commands.questions_command("fake:1b", [_snapshot(1)])
    again = _QuestionJudge()
    _use(monkeypatch, again)
    judge_commands.questions_command("fake:1b", [_snapshot(1)])
    assert [item for item in again.items if not item.key.startswith("check_")] == []
    assert len(_rows(tmp_path / "verdicts.jsonl")) == 7


def test_the_judge_command_accepts_questions(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(lab_main, "questions_command", lambda model, replies: calls.append(model) or 0)
    assert lab_main.main(["judge", "some:model", "--questions"]) == 0
    assert calls == ["some:model"]
