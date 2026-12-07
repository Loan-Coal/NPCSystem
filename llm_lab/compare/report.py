"""
Module: report
Layer: tooling (llm_lab)
Purpose: Summarise saved replies per model on one Markdown page.
Does NOT: score reply quality; no judge agrees with the human labels well enough yet.
"""

from __future__ import annotations

import re
import statistics
import sys
from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from llm_lab.compare.run import Load
from llm_lab.replay import Reply
from llm_lab.replay_command import repeated_phrases

# The modules in evals/ import each other by bare name, so that folder must be importable.
sys.path.append(str(Path(__file__).resolve().parents[2] / "evals"))

from stats.rate_stats import wilson_interval  # noqa: E402

_SHIP_LIMIT_GB = 4.0
_MOST_SENTENCES = 3  # DEC-400: a good reply is one to three sentences.
_SLOW_SHARE = 0.95


class Incomplete(BaseModel):
    """A model that left scenes unanswered; a rate over the rest would flatter it."""

    model_config = ConfigDict(frozen=True)

    answered: int
    wanted: int


class ModelSummary(BaseModel):
    """What one model did over all its runs."""

    model_config = ConfigDict(frozen=True)

    runs: int
    scenes: int
    asked: int
    usable: int
    cut_off: int
    invalid: int
    always_usable: int
    worst_run: float
    best_run: float
    too_long: int
    median_seconds: float
    slow_seconds: float
    memory_gb: float
    thought: int
    most_repeated: str


def summarise(replies: Sequence[Reply], loads: Sequence[Load], npcs: Mapping[str, str]) -> ModelSummary | Incomplete:
    """Summarise one model.

    Args:
        replies: One reply per scene and run.
        loads: The model's memory measurements.
        npcs: The NPC of each scene.
    Returns:
        The summary, or only the counts if a timeout or server error left a scene unanswered.
    """
    answered = [reply for reply in replies if reply.problem != "http_error"]
    if len(answered) < len(replies):
        return Incomplete(answered=len(answered), wanted=len(replies))
    by_run: dict[int, list[bool]] = defaultdict(list)
    by_scene: dict[str, list[bool]] = defaultdict(list)
    for reply in answered:
        by_run[reply.repetition].append(reply.problem is None)
        by_scene[reply.scene].append(reply.problem is None)
    rates = [sum(run) / len(run) for run in by_run.values()]
    seconds = sorted(reply.seconds - reply.load_seconds for reply in answered)
    return ModelSummary(
        runs=len(by_run), scenes=len(by_scene), asked=len(answered),
        usable=sum(reply.problem is None for reply in answered),
        cut_off=sum(reply.problem == "cut_off" for reply in answered),
        invalid=sum(reply.problem == "invalid" for reply in answered),
        always_usable=sum(all(results) for results in by_scene.values()),
        worst_run=min(rates), best_run=max(rates),
        too_long=sum(_sentences(reply.text) > _MOST_SENTENCES for reply in answered if reply.text),
        median_seconds=round(statistics.median(seconds), 2),
        slow_seconds=round(seconds[min(int(len(seconds) * _SLOW_SHARE), len(seconds) - 1)], 2),
        memory_gb=round(max(load.total_bytes for load in loads) / 1e9, 2),
        thought=sum(reply.thought for reply in answered), most_repeated=_most_repeated(answered, npcs),
    )


def render_report(
    rows: Mapping[str, ModelSummary | Incomplete], *, source: str, differences: Sequence[str] | None
) -> str:
    """Write the page.

    Args:
        rows: Result per model.
        source: Where the scenes came from.
        differences: What differs between replay and the captured engine; None when there is no capture.
    Returns:
        Markdown.
    """
    lines = [
        "# Model comparison", "", f"Scenes: {source}.", "", _engine_check(differences), "",
        "**Reply quality is not scored**: no judge is certified yet. This page only covers what code can check.", "",
        "| Model | Runs x scenes | Usable | Worst-best run | Usable in every run (95% interval) | Cut off | Invalid "
        "| Over 3 sentences | Typical / slow reply | Memory | Fits 4 GB |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    complete = {model: row for model, row in rows.items() if isinstance(row, ModelSummary)}
    lines += [
        _row(model, row) if isinstance(row, ModelSummary)
        else f"| {model} | incomplete: {row.answered} of {row.wanted} answered |" + " |" * 9
        for model, row in rows.items()
    ]
    lines += [
        "", "- Usable: valid JSON with a reply the engine would accept.",
        "- Slow reply: 95% of replies are at least this fast. Loading the model is left out.",
        "- Memory: measured after the replies, while still loaded, GPU and CPU together; the highest of all runs.",
        "- If the intervals of two models overlap, this page does not show which is better.",
    ]
    lines += [f"- Most repeated wording, {model}: {row.most_repeated}." for model, row in complete.items()]
    thinking = {model: row.thought for model, row in complete.items() if row.thought}
    if thinking:
        lines.append(f"- **Thinking was not switched off** in these numbers of replies: {thinking}. Do not compare them.")
    if len(complete) < len(rows):
        lines.append("- Incomplete: timeouts or server errors. Run the same command again to ask only those scenes.")
    return "\n".join(lines) + "\n"


def _engine_check(differences: Sequence[str] | None) -> str:
    if differences is None:
        return "Replay was not checked against the live engine: there is no capture yet."
    if differences:
        return f"**STALE**: replay no longer sends what the captured engine sent. Different: {', '.join(differences)}."
    return "Replay matches the engine: it sends exactly the captured requests."


def _row(model: str, row: ModelSummary) -> str:
    low, high = wilson_interval(row.always_usable, row.scenes)
    return (
        f"| {model} | {row.runs} x {row.scenes} | {row.usable}/{row.asked} | {row.worst_run:.0%}-{row.best_run:.0%} "
        f"| {row.always_usable}/{row.scenes} ({low:.0%}-{high:.0%}) | {row.cut_off} | {row.invalid} | {row.too_long} "
        f"| {row.median_seconds:.1f} / {row.slow_seconds:.1f} s | {row.memory_gb:.1f} GB "
        f"| {'yes' if row.memory_gb <= _SHIP_LIMIT_GB else 'no'} |"
    )


def _most_repeated(replies: Sequence[Reply], npcs: Mapping[str, str]) -> str:
    """Name the phrase one NPC used in the most replies of a single run."""
    texts: dict[tuple[str, int], list[str]] = defaultdict(list)
    for reply in replies:
        if reply.text:
            texts[npcs[reply.scene], reply.repetition].append(reply.text)
    found = [
        (count, len(said), npc, phrase)
        for (npc, _), said in texts.items()
        for phrase, count in repeated_phrases(said, least=2)[:1]
    ]
    if not found:
        return "none"
    count, total, npc, phrase = max(found)
    return f'"{phrase}" in {count} of {total} replies by {npc}'


def _sentences(text: str) -> int:
    return len([part for part in re.split(r"(?<=[.!?…])\s+", text.strip()) if part])
