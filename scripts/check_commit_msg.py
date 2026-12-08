"""
Layer: harness
Purpose: Refuse a commit message that credits or names the AI assistant (owner rule, 2026-12-08).
    The commit-msg hook runs it on every commit, and the loop's integrator on every landing.
Does NOT: read the author or the diff, or check commits that already exist.

Exit codes: 0 fine; 1 refused; 2 the message file cannot be read.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

SCISSORS = "------------------------ >8 ------------------------"
CO_AUTHOR_RE = re.compile(r"^co-authored-by:.*(claude|anthropic)", re.IGNORECASE)
NAME_RE = re.compile(r"claude", re.IGNORECASE)
RULE_FILE = "CLAUDE.md"


def refused_lines(message: str) -> list[str]:
    """Return the lines of ``message`` that break the rule.

    Git's own template comments, and the diff a verbose commit adds, are not part of the message.
    """
    lines = [line for line in message.split(SCISSORS)[0].splitlines() if not line.startswith("#")]
    return [line for line in lines if CO_AUTHOR_RE.match(line) or NAME_RE.search(line.replace(RULE_FILE, ""))]


def main(argv: list[str] | None = None) -> int:
    """Check the message file named in ``argv``; print every refused line to stderr."""
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: python scripts/check_commit_msg.py FILE", file=sys.stderr)
        return 2
    try:
        message = Path(args[0]).read_text(encoding="utf-8", errors="replace")
    except OSError as error:
        print(f"check_commit_msg: cannot read the message: {error}", file=sys.stderr)
        return 2
    refused = refused_lines(message)
    if not refused:
        return 0
    print(
        f"Commit refused: the message must not credit or name the AI assistant ({RULE_FILE} is allowed).\n"
        "Remove or reword:",
        file=sys.stderr,
    )
    for line in refused:
        print(f"  {line}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
