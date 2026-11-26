"""
Module: test_judge_agreement_resume
Layer: test (unit)
Purpose: Pin check_judge_agreement's per-record checkpoint: a resumed run continues at
         the first unscored record, retries infra failures, survives a torn last line,
         honours --offset, and aborts on a run of consecutive infra failures (T31.4).
Dependencies: pytest, yaml, check_judge_agreement, matchers (JudgeResult)
Used by: pytest (make check)
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from check_judge_agreement import JudgeInfraAbortError, load_checkpoint, run_agreement
from matchers import JudgeResult

_RECORDS = [
    {"record_id": f"r{i}", "npc_output": f"out_{i}", "criteria": "c", "label": i % 2 == 0}
    for i in range(6)
]


class _CountingJudge:
    """Perfect stub judge that records which outputs it was asked to score."""

    def __init__(self, fail: set[str] | None = None) -> None:
        self.seen: list[str] = []
        self._fail = fail or set()

    def __call__(self, criteria: str, npc_output: str) -> JudgeResult:
        self.seen.append(npc_output)
        if npc_output in self._fail:
            return JudgeResult(score=None, error="infra_failure")
        return JudgeResult(score=int(npc_output.split("_")[1]) % 2 == 0)


def _gt_dir(tmp_path: Path) -> Path:
    gt = tmp_path / "gt"
    gt.mkdir()
    (gt / "tone_judge.yaml").write_text(yaml.dump({"records": _RECORDS}), encoding="utf-8")
    return gt


def _write_checkpoint(path: Path, verdicts: dict[str, bool | None], tail: str = "") -> None:
    lines = [json.dumps({"record_id": k, "score": v}) for k, v in verdicts.items()]
    path.write_text("\n".join(lines) + "\n" + tail, encoding="utf-8")


def test_resume_continues_at_the_first_unscored_record(tmp_path: Path) -> None:
    """Records already in the checkpoint are not re-judged; totals cover all records."""
    ckpt = tmp_path / "ckpt.jsonl"
    _write_checkpoint(ckpt, {"r0": True, "r1": False})
    judge = _CountingJudge()

    report = run_agreement(
        "tone_judge", _gt_dir(tmp_path), judge_fn=judge, model="mixtral:8x7b", checkpoint=ckpt
    )

    assert judge.seen == ["out_2", "out_3", "out_4", "out_5"]
    assert report.n_scored == 6
    assert report.agreement == pytest.approx(1.0)
    assert set(load_checkpoint(ckpt)) == {f"r{i}" for i in range(6)}


def test_resume_retries_infra_failures_and_ignores_a_torn_line(tmp_path: Path) -> None:
    """A null verdict is retried; a half-written last line (Ctrl-C) is dropped, not fatal."""
    ckpt = tmp_path / "ckpt.jsonl"
    _write_checkpoint(ckpt, {"r0": True, "r1": None}, tail='{"record_id": "r2", "sc')
    judge = _CountingJudge()

    run_agreement(
        "tone_judge", _gt_dir(tmp_path), judge_fn=judge, model="mixtral:8x7b", checkpoint=ckpt
    )

    assert judge.seen == ["out_1", "out_2", "out_3", "out_4", "out_5"]
    assert load_checkpoint(ckpt)["r1"] is False


def test_offset_skips_leading_records(tmp_path: Path) -> None:
    """--offset N starts at record N; --limit counts from there."""
    judge = _CountingJudge()
    report = run_agreement(
        "tone_judge", _gt_dir(tmp_path), judge_fn=judge, model="mixtral:8x7b", offset=4
    )
    assert judge.seen == ["out_4", "out_5"]
    assert report.n_total == 2


def test_consecutive_infra_failures_abort_and_keep_the_checkpoint(tmp_path: Path) -> None:
    """Ollama dying mid-run aborts instead of marking every later record a failure."""
    ckpt = tmp_path / "ckpt.jsonl"
    judge = _CountingJudge(fail={"out_1", "out_2"})

    with pytest.raises(JudgeInfraAbortError, match="2 consecutive"):
        run_agreement(
            "tone_judge", _gt_dir(tmp_path), judge_fn=judge, model="mixtral:8x7b",
            checkpoint=ckpt, max_consecutive_infra=2,
        )

    assert judge.seen == ["out_0", "out_1", "out_2"]
    assert load_checkpoint(ckpt) == {"r0": True, "r1": None, "r2": None}


def test_progress_callback_reports_done_and_total(tmp_path: Path) -> None:
    """on_record is called once per newly judged record with (done, total)."""
    ckpt = tmp_path / "ckpt.jsonl"
    _write_checkpoint(ckpt, {"r0": True})
    calls: list[tuple[int, int]] = []
    run_agreement(
        "tone_judge", _gt_dir(tmp_path), judge_fn=_CountingJudge(), model="mixtral:8x7b",
        checkpoint=ckpt, on_record=lambda done, total: calls.append((done, total)),
    )
    assert calls == [(2, 6), (3, 6), (4, 6), (5, 6), (6, 6)]
