"""
Module: test_expand_loop_night_guard
Layer: test (unit)
Purpose: Pin the between-nights guards added by T21.3:
    1. Preflight helper (check_unverified_ticks) blocks when a task line carries an
       UNVERIFIED tick marker; passes when the marker appears only in prose.
    2. (The gate-baseline drift guard went with the serial gate, DEC-372.)
    3. write_night_tag writes a loop-night-<date> git tag at run end.
Does NOT: launch claude, touch the live roadmap, or run the full loop.
Dependencies: scripts/expand_loop.sh (sourced, main guarded by BASH_SOURCE), Git Bash.
Used by: pytest (make test / make check)
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
_GIT_BASH = Path("C:/Program Files/Git/bin/bash.exe")

pytestmark = pytest.mark.skipif(
    not _GIT_BASH.exists(), reason="Git Bash required to source the loop script"
)

# Markers used by _roadmap_cursor_core.py:47
_UNVERIFIED_MARKER = "AUTO ⚠️ UNVERIFIED"

_ROADMAP_TICK_LINE = (
    "- [x] **T1.1** some task ✅ " + _UNVERIFIED_MARKER + " (T1.1, regression, 2026-10-21)\n"
)
_ROADMAP_PROSE_LINE = (
    "The " + _UNVERIFIED_MARKER + " marker means a task needs human review.\n"
)


def _run_bash(
    harness: str,
    *,
    extra_env: dict[str, str] | None = None,
    timeout: int = 30,
) -> subprocess.CompletedProcess[str]:
    """Run a bash harness string in Git Bash from _REPO_ROOT and return the result."""
    env = {**os.environ, **(extra_env or {})}
    return subprocess.run(
        [str(_GIT_BASH), "-c", harness],
        cwd=_REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


# ---------------------------------------------------------------------------
# 1. UNVERIFIED tick refusal
# ---------------------------------------------------------------------------

_HARNESS_UNVERIFIED = """\
source scripts/expand_loop.sh
ROADMAP_FILE="$FIXTURE_FILE"
check_unverified_ticks
echo "rc=$?"
"""


def _run_unverified_check(fixture_path: Path) -> int:
    """Return the exit code of check_unverified_ticks on *fixture_path*."""
    result = _run_bash(
        _HARNESS_UNVERIFIED,
        extra_env={"FIXTURE_FILE": fixture_path.as_posix()},
    )
    for line in result.stdout.splitlines():
        if line.startswith("rc="):
            return int(line[3:])
    pytest.fail(
        f"harness did not print rc=: stdout={result.stdout!r} stderr={result.stderr!r}"
    )


def test_unverified_tick_on_task_line_blocks(tmp_path: Path) -> None:
    """check_unverified_ticks returns 0 (found) when a task line has the UNVERIFIED marker."""
    fixture = tmp_path / "roadmap.md"
    fixture.write_text(_ROADMAP_TICK_LINE, encoding="utf-8")

    rc = _run_unverified_check(fixture)

    assert rc == 0, (
        f"expected 0 (UNVERIFIED tick found on task line), got {rc}"
    )


def test_unverified_in_prose_does_not_block(tmp_path: Path) -> None:
    """check_unverified_ticks returns non-0 (not found) when marker appears only in prose."""
    fixture = tmp_path / "roadmap.md"
    fixture.write_text(_ROADMAP_PROSE_LINE, encoding="utf-8")

    rc = _run_unverified_check(fixture)

    assert rc != 0, (
        f"expected non-0 (UNVERIFIED not on a task line), got {rc}"
    )


# ---------------------------------------------------------------------------
# 3. Night tag
# ---------------------------------------------------------------------------

_HARNESS_NIGHT_TAG = """\
source scripts/expand_loop.sh
log() { :; }
cd "$TMP_REPO" || exit 9
write_night_tag
echo "rc=$?"
"""


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    ).stdout.strip()


def _night_tags(repo: Path) -> str:
    return _git(repo, "for-each-ref", "--format=%(refname) %(objectname)", "refs/tags/loop-night-*")


def test_night_tag_written(tmp_path: Path) -> None:
    """write_night_tag tags HEAD of the repo it runs in, and the real repo's tags stay put (ISSUE-414)."""
    repo = tmp_path / "repo"
    _git(tmp_path, "init", "-q", str(repo))
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@example.com",
         "commit", "-q", "--allow-empty", "-m", "base")
    real_before = _night_tags(_REPO_ROOT)

    result = _run_bash(_HARNESS_NIGHT_TAG, extra_env={"TMP_REPO": repo.as_posix()})

    assert "rc=0" in result.stdout.splitlines(), f"{result.stdout!r} {result.stderr!r}"
    assert _night_tags(repo).endswith(_git(repo, "rev-parse", "HEAD")), "no loop-night-<date> tag on HEAD"
    assert _night_tags(_REPO_ROOT) == real_before
