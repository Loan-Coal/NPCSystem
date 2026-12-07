"""
Module: test_expand_loop_execution_error
Layer: test (unit)
Purpose: Pin how expand_loop.sh survives a short outage: a bare "Execution error" is re-run and an
    unreachable API is continued, after each wait in TRANSIENT_RETRY_SLEEP_SECS; then the task is
    blocked (ISSUE-370, ISSUE-388). Also pin that a crashed worktree guard is not read as a leak.
Does NOT: launch claude, touch the roadmap, or run the loop's preflight.
Dependencies: scripts/expand_loop.sh (sourced, its `main` guarded), Git Bash.
Used by: pytest (make test / make check)

Why this exists: on 2026-09-21 T14.1's session printed only "Execution error" and exited
after 14 s. That matched neither a status token nor the usage-limit pattern, so the loop
halted the night on what was a transient CLI failure. The harness sources the script,
stubs the claude session to replay canned logs, and calls run_one_task directly.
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

# Sources the script (no `main`), replays call<N>.log as the Nth claude session's log,
# then runs one task and reports its return code, how many sessions ran, and any flag.
_HARNESS = r"""
source scripts/expand_loop.sh
CALLS=0
run_claude_session() {
  CALLS=$((CALLS + 1))
  echo "ARGS$CALLS: ${5:-}"
  cp "$SEQ_DIR/call$CALLS.log" "$1"
  return 0
}
# The real post-session guards run git reset --hard + clean in the cwd (the dev checkout):
# with an uncommitted loop-script edit they wiped the working tree (DEC-373). Not under test here.
post_session_checks() { return 0; }
flag_for_human() { echo "FLAG: $1"; }
log() { :; }
run_one_task PHASE TASK
echo "rc=$? calls=$CALLS"
"""


# Runs the real post_session_checks with the guard replaced by $GUARD. check_frozen_paths is
# stubbed because it can reset the cwd.
_GUARD_HARNESS = r"""
source scripts/expand_loop.sh
check_frozen_paths() { return 0; }
flag_for_human() { echo "FLAG: $1"; }
log() { :; }
fake_guard() { eval "$GUARD"; }
PY_RUN=fake_guard
echo '{}' > "$LOOP_STATE_DIR/before.json"
post_session_checks PHASE TASK 0 HEAD "$LOOP_STATE_DIR/before.json"
echo "rc=$?"
"""


def _run_task(
    tmp_path: Path,
    session_logs: list[str],
    waits: str = "0",
    script: str = _HARNESS,
    guard: str = "",
) -> str:
    """Replay session_logs as consecutive claude sessions and return the harness output."""
    for index, content in enumerate(session_logs, start=1):
        (tmp_path / f"call{index}.log").write_text(content, encoding="utf-8")
    env = {
        **os.environ,
        "SEQ_DIR": tmp_path.as_posix(),
        "LOOP_LOG_DIR": (tmp_path / "logs").as_posix(),
        "LOOP_STATE_DIR": (tmp_path / "state").as_posix(),
        "PY_RUN": "true",
        "TRANSIENT_RETRY_SLEEP_SECS": waits,
        "GUARD": guard,
    }
    (tmp_path / "logs").mkdir()
    (tmp_path / "state").mkdir()
    done = subprocess.run(
        [str(_GIT_BASH), "-c", script],
        cwd=_REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert "rc=" in done.stdout, f"harness did not finish: {done.stdout!r} {done.stderr!r}"
    return done.stdout


def test_bare_execution_error_is_retried_once_and_the_retry_can_succeed(tmp_path: Path) -> None:
    """A first session that printed only "Execution error" is re-run, and its token counts."""
    out = _run_task(tmp_path, ["Execution error\n", "AUTO_STATUS: TASK_COMPLETE\n"])

    assert "rc=0 calls=2" in out
    assert "FLAG" not in out


def test_two_bare_execution_errors_block_the_task(tmp_path: Path) -> None:
    """One wait in the list means one retry: a second bare "Execution error" flags a human and blocks the
    task (rc 5, DEC-372): its dependents wait, independent tasks carry on."""
    out = _run_task(tmp_path, ["Execution error\n", "Execution error\n"])

    assert "rc=5 calls=2" in out
    assert "FLAG: no status token from task TASK" in out


def test_a_log_with_other_content_is_resumed_not_retried(tmp_path: Path) -> None:
    """Only a bare "Execution error" is re-run fresh; anything else takes the one resume
    (DEC-361), and a resume with no token halts. call2.log is absent, so cp fails and the
    resume's log is empty."""
    out = _run_task(tmp_path, ["Execution error\nTraceback: something real broke\n"])

    assert "rc=5 calls=2" in out
    assert "FLAG: no status token from task TASK" in out


def test_a_session_with_a_token_is_never_retried(tmp_path: Path) -> None:
    """A normal status token takes the existing path with exactly one session."""
    out = _run_task(tmp_path, ["work\nAUTO_STATUS: TASK_COMPLETE\n"])

    assert "rc=0 calls=1" in out


_NO_API = "API Error: Unable to connect to API (ConnectionRefused)\n"


def test_an_execution_error_is_retried_once_per_wait_in_the_list(tmp_path: Path) -> None:
    """ISSUE-388: one 60 s retry did not outlast the outage of 2026-10-22."""
    out = _run_task(tmp_path, ["Execution error\n"] * 3 + ["AUTO_STATUS: TASK_COMPLETE\n"], waits="0 0 0")

    assert "rc=0 calls=4" in out
    assert "FLAG" not in out


def test_an_unreachable_api_continues_the_same_session(tmp_path: Path) -> None:
    """The CLI prints only its last message, so the session may hold real work: continue it."""
    out = _run_task(tmp_path, [_NO_API, _NO_API, "AUTO_STATUS: TASK_COMPLETE\n"], waits="0 0 0")

    assert "rc=0 calls=3" in out
    assert "FLAG" not in out
    args = [line.split()[1:] for line in out.splitlines() if line.startswith("ARGS")]
    session_id = args[0][1]
    assert args == [["--session-id", session_id], ["--resume", session_id], ["--resume", session_id]]


def test_an_api_that_stays_unreachable_blocks_the_task(tmp_path: Path) -> None:
    """After the last wait the task is blocked, with no extra immediate resume."""
    out = _run_task(tmp_path, [_NO_API] * 4, waits="0 0")

    assert "rc=5 calls=3" in out
    assert "FLAG: no status token from task TASK" in out


def test_a_worker_that_mentions_the_api_error_in_its_report_is_not_transient(tmp_path: Path) -> None:
    """Only a log that is the error and nothing else counts."""
    out = _run_task(tmp_path, [f"I saw this:\n{_NO_API}", "AUTO_STATUS: TASK_COMPLETE\n"], waits="")

    assert "rc=0 calls=2" in out


@pytest.mark.parametrize(
    ("guard", "expected_rc", "flag"),
    [
        ("return 0", 0, None),
        ("echo 'C:/other: HEAD moved a -> b'; return 1", 2, "FLAG: task TASK changed another worktree"),
        ("echo Traceback >&2; return 1", 0, "FLAG: worktree guard failed after task TASK"),
        ("return 130", 0, "FLAG: worktree guard failed after task TASK"),
    ],
)
def test_only_a_named_worktree_is_a_leak(
    tmp_path: Path, guard: str, expected_rc: int, flag: str | None
) -> None:
    """ISSUE-388: Python exits 1 on a crash too, so the exit code alone cannot mean "leak"."""
    out = _run_task(tmp_path, [], script=_GUARD_HARNESS, guard=guard)

    assert f"rc={expected_rc}" in out
    assert (flag in out) if flag else ("FLAG" not in out)
