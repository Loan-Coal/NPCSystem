"""
Layer: tooling (llm_lab)
Purpose: One bench row per scene, and the Markdown summary of a finished bench.
"""

from __future__ import annotations

import math
import statistics
from collections import Counter
from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict


class BenchRow(BaseModel):
    """One scene's result."""

    model_config = ConfigDict(frozen=True)

    scene: str
    model: str
    digest: str
    split: Literal["validation", "test"]
    prompt: Literal["long", "short"]
    reply: str | None
    usable: bool
    over_three: bool
    code_problems: list[str]
    failed_questions: list[str]
    passed: bool
    seconds: float


_Z = 1.96


def wilson_interval(passed: int, total: int) -> tuple[float, float]:
    """Return the 95% Wilson score interval of a pass rate."""
    if total == 0:
        return 0.0, 0.0
    rate, z2 = passed / total, _Z * _Z
    denominator = 1 + z2 / total
    centre = (rate + z2 / (2 * total)) / denominator
    half = _Z * math.sqrt(rate * (1 - rate) / total + z2 / (4 * total * total)) / denominator
    return max(0.0, centre - half), min(1.0, centre + half)


def render_summary(
    model: str, split: str, prompt: str, rows: Sequence[BenchRow], *, model_bytes: int | None = None
) -> str:
    """Return the Markdown summary of a bench."""
    total = len(rows)
    passed = sum(row.passed for row in rows)
    low, high = wilson_interval(passed, total)
    failing = Counter(question for row in rows for question in row.failed_questions)
    seconds = sorted(row.seconds for row in rows)
    lines = [
        f"# {model}: {split}, {prompt} prompt", "",
        f"- Pass rate: {passed}/{total} ({passed / max(total, 1):.1%}), 95% interval {low:.1%} to {high:.1%}",
        f"- Replies with unusable JSON: {sum(not row.usable for row in rows)}",
        f"- Replies over three sentences: {sum(row.over_three for row in rows)}",
    ]
    if seconds:
        lines += [
            f"- Latency, typical (median): {statistics.median(seconds):.1f} s",
            f"- Latency, slow (slowest scene): {seconds[-1]:.1f} s",
        ]
    if model_bytes:
        lines.append(f"- Model size on disk: {model_bytes / 1e9:.1f} GB")
    lines += ["", "## Fail rate per question", ""]
    lines += [f"- {name}: {count / total:.1%} ({count}/{total})" for name, count in sorted(failing.items())]
    return "\n".join(lines) + "\n"
