#!/usr/bin/env python
"""
Module: check_loc_ratchet
Layer: harness (repo-level dev tool, outside the package layer model)
Purpose: LOC report — counts non-test Python LOC across src/npc_engine/, scripts/,
         evals/ and demo_game/ and prints the change against scripts/loc_baseline.txt.
         Growth is logged, not blocked (DEC-379): the loop's integrator appends each
         task's change to planning/loc_log.csv, and --report lists the largest
         increases for a revision pass. It fails only on a missing or broken baseline.
Dependencies: stdlib only (argparse, csv, pathlib, sys).
Used by: `make check-loc-ratchet`, scripts/loop_gates.py, scripts/loop_integrate.py.
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
_BASELINE_REL = Path("scripts/loc_baseline.txt")
LOC_LOG_REL = Path("planning/loc_log.csv")
_LOG_HEADER = ("date", "task", "change", "total")
_REPORT_ROWS = 20

# Directories counted. Changing this list requires bumping the baseline.
_TRACKED_DIRS: tuple[str, ...] = (
    "src/npc_engine",
    "scripts",
    "evals",
    "demo_game",
)


# ---------------------------------------------------------------------------
# LOC counting
# ---------------------------------------------------------------------------


def _is_test_file(rel_parts: tuple[str, ...]) -> bool:
    """Return True if any path segment is a test directory or a test file."""
    for part in rel_parts:
        if part in ("tests", "test"):
            return True
    filename = rel_parts[-1] if rel_parts else ""
    return filename.startswith("test_")


def count_loc_for_dir(root: Path, tracked_dir: str) -> int:
    """Count non-test Python LOC in tracked_dir relative to root."""
    target = root / tracked_dir
    if not target.exists():
        return 0
    total = 0
    for py_file in sorted(target.rglob("*.py")):
        rel_parts = py_file.relative_to(root).parts
        if "__pycache__" in rel_parts:
            continue
        if _is_test_file(rel_parts):
            continue
        try:
            total += len(py_file.read_text(encoding="utf-8", errors="ignore").splitlines())
        except OSError:
            pass
    return total


def count_all(root: Path) -> dict[str, int]:
    """Return {dir: loc, ..., 'total': sum} for all tracked directories."""
    counts: dict[str, int] = {}
    for tracked in _TRACKED_DIRS:
        counts[tracked] = count_loc_for_dir(root, tracked)
    counts["total"] = sum(counts[d] for d in _TRACKED_DIRS)
    return counts


# ---------------------------------------------------------------------------
# Baseline I/O
# ---------------------------------------------------------------------------


def read_baseline(baseline_path: Path) -> dict[str, int]:
    """Parse the baseline file into {key: int}.

    Lines beginning with '#' are comments.  Every other non-blank line must
    have the form ``key: value``.
    """
    if not baseline_path.exists():
        return {}
    result: dict[str, int] = {}
    for raw in baseline_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            continue
        key, _, val = line.partition(":")
        key = key.strip()
        val_str = val.strip()
        if not val_str.isdigit():
            continue
        result[key] = int(val_str)
    return result


def write_baseline(baseline_path: Path, counts: dict[str, int]) -> None:
    """Overwrite the baseline file with current counts (--update mode)."""
    baseline_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# LOC baseline — written by check_loc_ratchet.py --update. Growth over it is",
        "# reported, not blocked (DEC-379); planning/loc_log.csv holds the per-task changes.",
        "#",
    ]
    for tracked in _TRACKED_DIRS:
        lines.append(f"{tracked}: {counts[tracked]}")
    lines.append(f"total: {counts['total']}")
    baseline_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# Gate logic
# ---------------------------------------------------------------------------


def _validate_baseline(baseline: dict[str, int], baseline_path: Path) -> str | None:
    """Return an error message if the baseline is invalid, else None."""
    if not baseline:
        return (
            f"Baseline file not found or empty: {baseline_path}\n"
            "  Run: python scripts/check_loc_ratchet.py --update"
        )
    if baseline.get("total") is None:
        return (
            f"Baseline file {baseline_path} has no 'total:' entry"
            " — regenerate with --update."
        )
    return None


def check_loc_ratchet(
    root: Path | None = None,
    baseline_path: Path | None = None,
) -> list[str]:
    """Check the baseline is usable; return failure messages (empty = green).

    Growth is not a failure (DEC-379); ``main`` prints it.
    """
    if root is None:
        root = _REPO_ROOT
    if baseline_path is None:
        baseline_path = root / _BASELINE_REL

    err = _validate_baseline(read_baseline(baseline_path), baseline_path)
    return [err] if err else []


# ---------------------------------------------------------------------------
# Per-task log (written by the loop's integrator)
# ---------------------------------------------------------------------------


def append_log(log_path: Path, date: str, task: str, change: int, total: int) -> None:
    """Append one landed task's LOC change, writing the header on first use."""
    is_new = not log_path.exists()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "a", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        if is_new:
            writer.writerow(_LOG_HEADER)
        writer.writerow((date, task, change, total))


def largest_increases(log_path: Path) -> list[dict[str, str]]:
    """The logged tasks that added LOC, largest first (empty when there is no log)."""
    if not log_path.exists():
        return []
    with open(log_path, encoding="utf-8", newline="") as handle:
        grew = [row for row in csv.DictReader(handle) if int(row["change"]) > 0]
    return sorted(grew, key=lambda row: int(row["change"]), reverse=True)[:_REPORT_ROWS]


def _print_report(log_path: Path) -> None:
    """Print the largest logged increases, or say there are none."""
    rows = largest_increases(log_path)
    print(f"Largest LOC increases ({log_path.name}):" if rows else "no LOC increases logged")
    for row in rows:
        print(f"  +{row['change']} {row['task']} {row['date']} (total {row['total']})")


# ---------------------------------------------------------------------------
# Entry point helpers
# ---------------------------------------------------------------------------


def _build_parser() -> argparse.ArgumentParser:
    """Build and return the CLI argument parser."""
    parser = argparse.ArgumentParser(
        description="Report non-test Python LOC against the baseline."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=_REPO_ROOT,
        help="Repo root to scan (default: repo root derived from this file's location).",
    )
    parser.add_argument(
        "--update",
        action="store_true",
        help="Overwrite scripts/loc_baseline.txt with current counts.",
    )
    parser.add_argument(
        "--report",
        action="store_true",
        help="List the largest logged increases (planning/loc_log.csv) and exit.",
    )
    return parser


def _print_counts(current: dict[str, int]) -> None:
    """Print per-directory and total LOC counts."""
    print("LOC counts (non-test Python):")
    for tracked in _TRACKED_DIRS:
        print(f"  {tracked}: {current[tracked]}")
    print(f"  total: {current['total']}")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    """CLI entry point; returns 0 on green, 1 on red."""
    args = _build_parser().parse_args(argv)
    root: Path = args.root
    baseline_path = root / _BASELINE_REL
    if args.report:
        _print_report(root / LOC_LOG_REL)
        return 0
    current = count_all(root)
    _print_counts(current)

    if args.update:
        write_baseline(baseline_path, current)
        print(f"\nBaseline updated: {baseline_path}")
        return 0

    failures = check_loc_ratchet(root=root, baseline_path=baseline_path)
    if failures:
        print("\nFAIL:")
        for msg in failures:
            print(f"  {msg}")
        return 1

    baseline_total = read_baseline(baseline_path)["total"]
    over = current["total"] - baseline_total
    if over > 0:
        print(f"\nOK — {over} LOC over the baseline ({current['total']} > {baseline_total}); logged, not blocked.")
    else:
        print(f"\nOK — {-over} LOC under the baseline.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
