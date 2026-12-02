"""
Module: test_loop_pool
Layer: test (unit)
Purpose: Pin the parallel loop's dispatch order (DEC-372) by running scripts/loop_pool.sh's
    run_pool in --dry-run over a fixture roadmap: deps respected, independent tasks side by
    side, an exclusive task alone, a blocked task's dependents never started.
Does NOT: launch claude, create worktrees, land anything, or touch the real roadmap.
Dependencies: scripts/expand_loop.sh (sourced, its `main` guarded), Git Bash.
Used by: pytest (make test / make check)
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
_GIT_BASH = Path("C:/Program Files/Git/bin/bash.exe")

pytestmark = pytest.mark.skipif(
    not _GIT_BASH.exists(), reason="Git Bash required to source the loop script"
)

ROADMAP = (
    "<!-- LOOP:QUEUE start -->\n"
    "### Phase A\n"
    "- [ ] **A.1** first\n"
    "Files: `src/one.py`.\n"
    "Deps: none\n"
    "- [ ] **A.2** independent of A.1\n"
    "Files: `src/two.py`.\n"
    "Deps: none\n"
    "- [ ] **A.3** needs A.1\n"
    "Files: `src/three.py`.\n"
    "Deps: A.1\n"
    "### Phase B\n"
    "- [ ] **B.1** edits a ledger, so it runs alone\n"
    "Files: `planning/DECISIONS.md`.\n"
    "Deps: none\n"
    "<!-- LOOP:QUEUE end -->\n"
)

# run_one_task runs inside each background worker; the stub blocks the task named in
# $BLOCK_TASK and "completes" every other one. Session guards are stubbed: nothing real runs.
_HARNESS = r"""
source scripts/expand_loop.sh
DRY_RUN=1; WORKERS=2; POOL_POLL_SECS=0
SESSION_LOG="$LOOP_LOG_DIR/session.log"
flag_for_human() { echo "FLAG: $1"; }
log() { echo "LOG: $*"; }
owner_run_gate() { return 0; }
run_one_task() { [ "$2" = "$BLOCK_TASK" ] && return 5; return 0; }
recover_pool_branches() { :; }
run_pool
echo "rc=$?"
"""


def _run(tmp_path: Path, block: str = "") -> list[str]:
    roadmap = tmp_path / "ROADMAP.md"
    roadmap.write_text(ROADMAP, encoding="utf-8", newline="\n")
    (tmp_path / "logs").mkdir()
    (tmp_path / "state").mkdir()
    env = {
        **os.environ,
        "ROADMAP_FILE": roadmap.as_posix(),
        "LOOP_LOG_DIR": (tmp_path / "logs").as_posix(),
        "LOOP_STATE_DIR": (tmp_path / "state").as_posix(),
        "PY_RUN": Path(sys.executable).as_posix(),
        "BLOCK_TASK": block,
    }
    done = subprocess.run(
        [str(_GIT_BASH), "-c", _HARNESS], cwd=_REPO_ROOT, env=env,
        capture_output=True, text=True, timeout=120, check=False,
    )
    assert "rc=0" in done.stdout, f"pool did not finish: {done.stdout!r} {done.stderr!r}"
    return done.stdout.splitlines()


def _events(lines: list[str]) -> list[tuple[str, str]]:
    """('start'|'done', task) in log order."""
    events: list[tuple[str, str]] = []
    for line in lines:
        if "LOG: dispatched " in line:
            events.append(("start", line.split("dispatched ")[1].split()[0]))
        elif "would land now" in line:
            events.append(("done", line.split("dry run: ")[1].split()[0]))
    return events


def test_independent_tasks_start_together_and_deps_wait(tmp_path: Path) -> None:
    events = _events(_run(tmp_path))
    assert events[:2] == [("start", "A.1"), ("start", "A.2")]
    assert events.index(("done", "A.1")) < events.index(("start", "A.3"))
    assert {task for kind, task in events if kind == "done"} == {"A.1", "A.2", "A.3", "B.1"}


def test_an_exclusive_task_runs_with_nothing_beside_it(tmp_path: Path) -> None:
    events = _events(_run(tmp_path))
    start, done = events.index(("start", "B.1")), events.index(("done", "B.1"))
    running = {t for kind, t in events[:start] if kind == "start"} - {t for kind, t in events[:start] if kind == "done"}
    assert running == set()
    assert all(kind == "done" or task == "B.1" for kind, task in events[start:done + 1])


def test_a_blocked_task_holds_back_only_its_dependents(tmp_path: Path) -> None:
    lines = _run(tmp_path, block="A.1")
    events = _events(lines)
    started = {task for kind, task in events if kind == "start"}
    assert "A.3" not in started
    assert {"A.2", "B.1"} <= {task for kind, task in events if kind == "done"}
    assert any("FLAG: task A.1 blocked" in line for line in lines)
