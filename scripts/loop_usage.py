"""
Module: loop_usage
Layer: harness
Purpose: One usage row per loop session — model calls, starting and peak context, tokens — read
    from the transcript Claude Code writes, so the next context regression is visible (DEC-379).
Dependencies: pydantic (v2), stdlib.
Used by: scripts/expand_loop.sh (`record_usage`), tests/unit/scripts/test_loop_lean_session.py.

A session continued after a usage limit keeps its id, so its later rows are cumulative.
"""

from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict

_PROJECTS = Path.home() / ".claude" / "projects"
_HEADER = ("time", "task", "session", "calls", "start_context", "peak_context", "fresh", "cached", "output")


class SessionUsage(BaseModel):
    """Totals over one session's model calls, in tokens."""

    model_config = ConfigDict(frozen=True)

    calls: int
    start_context: int
    peak_context: int
    fresh_tokens: int
    cached_tokens: int
    output_tokens: int


def _usage_by_call(path: Path) -> dict[str, dict[str, int]]:
    """Each call's last usage record by message id; a call is written once per content block."""
    calls: dict[str, dict[str, int]] = {}
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue  # a killed session leaves a torn last line
            message = row.get("message") if row.get("type") == "assistant" else None
            if message and message.get("usage"):
                calls[message["id"]] = message["usage"]
    return calls


def summarise(path: Path) -> SessionUsage:
    """Total one transcript's usage, counting each model call once."""
    calls = list(_usage_by_call(path).values())
    fresh = [u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) for u in calls]
    cached = [u.get("cache_read_input_tokens", 0) for u in calls]
    contexts = [a + b for a, b in zip(fresh, cached, strict=True)]
    return SessionUsage(
        calls=len(calls),
        start_context=contexts[0] if contexts else 0,
        peak_context=max(contexts, default=0),
        fresh_tokens=sum(fresh),
        cached_tokens=sum(cached),
        output_tokens=sum(u.get("output_tokens", 0) for u in calls),
    )


def _append(csv_path: Path, task: str, session: str, usage: SessionUsage) -> None:
    """Append one row, writing the header on first use."""
    is_new = not csv_path.exists()
    with open(csv_path, "a", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        if is_new:
            writer.writerow(_HEADER)
        writer.writerow((datetime.now().isoformat(timespec="seconds"), task, session, *usage.model_dump().values()))


def main(argv: list[str] | None = None) -> int:
    """Summarise one session into the CSV and print it; a missing transcript is not an error."""
    parser = argparse.ArgumentParser(description="Log one loop session's token usage.")
    parser.add_argument("--session", required=True)
    parser.add_argument("--task", required=True)
    parser.add_argument("--csv", type=Path, required=True)
    parser.add_argument("--projects", type=Path, default=_PROJECTS)
    args = parser.parse_args(argv)
    found = sorted(args.projects.glob(f"*/{args.session}.jsonl"))
    if not found:
        print(f"no transcript for session {args.session}")
        return 0
    usage = summarise(found[0])
    _append(args.csv, args.task, args.session, usage)
    print(
        f"calls={usage.calls} start={usage.start_context} peak={usage.peak_context} "
        f"fresh={usage.fresh_tokens} cached={usage.cached_tokens} output={usage.output_tokens}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
