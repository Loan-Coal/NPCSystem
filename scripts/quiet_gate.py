"""
Module: quiet_gate
Layer: harness
Purpose: Run a make gate with its output in a log file, and print only ``GREEN`` or the failed
    targets with their last lines. A loop worker's `make check-fast` put 10-21k characters into
    its context, twice per session (DEC-379).
Dependencies: stdlib only; make on PATH.
Used by: .claude/commands/expand-linear-next.md, tests/unit/scripts/test_loop_lean_session.py.

Exit code: make's own. The full log stays at planning/.loop-logs/gate-<target>.log (gitignored).
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
_LOG_DIR = _REPO_ROOT / "planning" / ".loop-logs"
_DEFAULT_TARGET = "check-fast"
_TAIL_LINES = 25
# Make names each failed target: "make: *** [Makefile:12: lint] Error 1".
_FAILED_RE = re.compile(r"\*\*\* \[Makefile:\d+: (?P<target>[\w-]+)\]")


def failure_excerpts(log: str, tail: int = _TAIL_LINES) -> dict[str, list[str]]:
    """The last lines each failed target printed before make reported it.

    Args:
        log: Output of a ``make -k --output-sync=target`` run.
        tail: Most lines to keep per target.
    Returns:
        Target name to its lines, in log order; empty when nothing failed.
    """
    excerpts: dict[str, list[str]] = {}
    since_last: list[str] = []
    for line in log.splitlines():
        match = _FAILED_RE.search(line)
        if match is None:
            since_last = [*since_last[-(tail - 1) :], line] if tail > 1 else [line]
            continue
        excerpts = {**excerpts, match.group("target"): since_last}
        since_last = []
    return excerpts


def main(argv: list[str] | None = None) -> int:
    """Run the gate quietly and print its verdict; returns make's exit code."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Run a make gate; print GREEN or only what failed.")
    parser.add_argument("target", nargs="?", default=_DEFAULT_TARGET)
    target = parser.parse_args(argv).target
    _LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = _LOG_DIR / f"gate-{target}.log"
    with open(log_path, "wb") as handle:
        code = subprocess.run(
            ["make", "-k", "--no-print-directory", target], cwd=_REPO_ROOT, stdout=handle, stderr=subprocess.STDOUT
        ).returncode
    if code == 0:
        print(f"GREEN {target}")
        return 0
    log = log_path.read_text(encoding="utf-8", errors="replace")
    excerpts = failure_excerpts(log) or {target: log.splitlines()[-_TAIL_LINES:]}
    print(f"RED {target}: {', '.join(excerpts)} (full log: {log_path.relative_to(_REPO_ROOT).as_posix()})")
    for name, lines in excerpts.items():
        print(f"\n--- {name}")
        print("\n".join(lines))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
