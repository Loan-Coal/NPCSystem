"""
Layer: tests
Purpose: The bench summary: Wilson interval, pass rate, per-question fail rate, counts and latency.
"""

from __future__ import annotations

import re

import pytest

from llm_lab.bench.summary import BenchRow, render_summary, wilson_interval


def _row(i: int, *, passed: bool = True, failed: tuple[str, ...] = (), usable: bool = True,
         over_three: bool = False, seconds: float = 1.0) -> BenchRow:
    return BenchRow(
        scene=f"s{i}", model="qwen3.5:4b", digest="d", split="validation", prompt="long", reply="Aye.",
        usable=usable, over_three=over_three, code_problems=[], failed_questions=list(failed), passed=passed,
        seconds=seconds,
    )


def test_wilson_interval_of_eight_in_ten() -> None:
    low, high = wilson_interval(8, 10)
    assert low == pytest.approx(0.4902, abs=1e-4)
    assert high == pytest.approx(0.9433, abs=1e-4)


def test_wilson_interval_stays_inside_zero_and_one() -> None:
    low, high = wilson_interval(0, 5)
    assert low == pytest.approx(0.0, abs=1e-9)
    assert high == pytest.approx(0.4345, abs=1e-4)
    assert wilson_interval(5, 5)[1] == pytest.approx(1.0, abs=1e-9)


def test_summary_reports_rate_interval_questions_counts_and_latency() -> None:
    rows = [_row(i, seconds=s) for i, s in enumerate([1.0, 2.0, 3.0, 4.0, 10.0])]
    rows += [
        _row(5, passed=False, failed=("openness",)), _row(6, passed=False, failed=("openness", "voice")),
        _row(7, passed=False, usable=False), _row(8, passed=False, over_three=True),
        _row(9, passed=True),
    ]
    text = render_summary("qwen3.5:4b", "validation", "long", rows)
    assert "qwen3.5:4b" in text
    assert "6/10 (60.0%)" in text
    low, high = wilson_interval(6, 10)
    assert f"{low:.1%}" in text and f"{high:.1%}" in text
    assert any("openness" in line and "20.0%" in line for line in text.splitlines())
    assert any("voice" in line and "10.0%" in line for line in text.splitlines())
    assert re.search(r"unusable JSON\D*1\b", text)
    assert re.search(r"over three sentences\D*1\b", text)
    assert any("typical" in line and "1.0" in line for line in text.splitlines())
    assert any("slow" in line and "10.0" in line for line in text.splitlines())
