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

from llm_lab import judge_commands
from llm_lab.checks import load_checks
from llm_lab.gpu_lock import GpuBusyError
from llm_lab.judge import JudgeInput, Verdict, View, prompt_sha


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
