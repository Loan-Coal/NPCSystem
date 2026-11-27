#!/usr/bin/env python
"""
Module: check_folder_readmes
Layer: scripts (dev tooling)
Purpose: Fail when a top-level git-tracked folder lacks a README.md, or when any
         README.md exceeds the 30-line cap (DEC-353, T31.6a).
Does NOT: recurse into subfolders, check inside src/npc_engine/ packages, or
          examine hidden directories.
Dependencies: pathlib, subprocess, sys
Used by: make check-folder-readmes, tests/unit/scripts/test_check_folder_readmes.py
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
LINE_CAP = 30

# Each entry maps a folder name to the reason it is exempt.
# Hidden directories (names starting with ".") are excluded automatically and
# are not listed here — the loop below skips them before reaching this dict.
_EXCLUSIONS: dict[str, str] = {
    "packaging": "T35.2 (DEC-329) will delete this folder; T35.2 removes this exclusion.",
}


def _tracked_top_level_folders(repo_root: Path) -> list[str]:
    """Return every non-hidden top-level folder with at least one tracked file.

    Uses `git ls-files` so the result is identical across checkouts and worktrees.
    Untracked directories such as `.venv/`, `logs/` and build output are invisible.

    Args:
        repo_root: Absolute path to the repository root.

    Returns:
        Folder names, in git-sorted order, deduplicated.
    """
    result = subprocess.run(
        ["git", "ls-files"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=True,
    )
    seen: set[str] = set()
    folders: list[str] = []
    for line in result.stdout.splitlines():
        if "/" not in line:
            continue
        segment = line.split("/")[0]
        if segment.startswith("."):
            continue
        if segment not in seen:
            seen.add(segment)
            folders.append(segment)
    return folders


def audit_folders(
    repo_root: Path,
    exclusions: dict[str, str] | None = None,
    folders: list[str] | None = None,
) -> list[str]:
    """Return one human-readable failure line per failing folder.

    Args:
        repo_root: Absolute path to the repository root.
        exclusions: Mapping of folder name to exemption reason; defaults to
            `_EXCLUSIONS`.
        folders: Explicit folder list; defaults to the git-derived set.  Pass a
            list in tests to avoid shelling out to git.

    Returns:
        Failure descriptions, empty when every folder passes.
    """
    if exclusions is None:
        exclusions = _EXCLUSIONS
    if folders is None:
        folders = _tracked_top_level_folders(repo_root)
    failures: list[str] = []
    for folder in folders:
        if folder in exclusions:
            continue
        readme = repo_root / folder / "README.md"
        if not readme.exists():
            failures.append(f"  MISSING  {folder}/README.md")
            continue
        lines = readme.read_text(encoding="utf-8").splitlines()
        if len(lines) > LINE_CAP:
            failures.append(
                f"  TOO_LONG {folder}/README.md  ({len(lines)} lines, cap {LINE_CAP})"
            )
    return failures


def main(argv: Sequence[str] | None = None) -> int:
    """Report folders missing a README or whose README exceeds 30 lines.

    Args:
        argv: Unused; kept for a consistent CLI-entry-point signature.

    Returns:
        1 when any folder fails, else 0.
    """
    _ = argv
    failures = audit_folders(REPO_ROOT)
    print("check-folder-readmes:")
    if _EXCLUSIONS:
        for name, reason in _EXCLUSIONS.items():
            print(f"  EXCLUDED {name}/ — {reason}")
    for line in failures:
        print(line)
    if failures:
        print(f"  FAIL - {len(failures)} folder(s) need attention.")
        return 1
    print("  OK - every top-level folder has a README.md within 30 lines.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
