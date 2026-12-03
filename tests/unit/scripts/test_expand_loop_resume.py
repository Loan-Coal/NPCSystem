"""
Module: test_expand_loop_resume
Layer: test (unit)
Purpose: Pin expand_loop.sh's resume-once on a missing status token, and its owner-run
    stop before a session is spawned (DEC-361).
Does NOT: launch claude, touch the roadmap, or run the loop's preflight.
Dependencies: scripts/expand_loop.sh (sourced, its `main` guarded), Git Bash.
Used by: pytest (make test / make check)

Why this exists: three nights ended on "no status token" (T31.4c backgrounded the judge and
ended its turn; T28.2 lost its API connection; T17.1's login expired). Each session had
work in flight that one more turn could have finished or cleaned up. The driver now fixes
the session id up front with ``--session-id`` and, on a missing token, resumes that session
once with ``--resume``. ISSUE-397: never run this with uncommitted loop-script edits.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
_GIT_BASH = Path("C:/Program Files/Git/bin/bash.exe")
_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")

pytestmark = pytest.mark.skipif(
    not _GIT_BASH.exists(), reason="Git Bash required to source the loop script"
)

# Replays call<N>.log as the Nth session's log (an empty log when none is provided) and
# records each session's prompt and extra CLI args, one line per call.
_TASK_HARNESS = r"""
source scripts/expand_loop.sh
CALLS=0
run_claude_session() {
  CALLS=$((CALLS + 1))
  printf '%s|%s\n' "$4" "${5:-}" >> "$SEQ_DIR/calls.txt"
  if [ -f "$SEQ_DIR/call$CALLS.log" ]; then cp "$SEQ_DIR/call$CALLS.log" "$1"; else : > "$1"; fi
  return 0
}
restart_after_usage_reset() { echo "RESTART"; return 1; }
# The real post-session guards run git reset --hard + clean in the cwd (the dev checkout):
# with an uncommitted loop-script edit they wiped the working tree (DEC-373). Not under test here.
post_session_checks() { return 0; }
flag_for_human() { echo "FLAG: $1"; }
log() { :; }
run_one_task PHASE TASK
echo "rc=$? calls=$CALLS"
"""

# Stubs the cursor's --owner-run-check answer with $CURSOR_RC and runs the driver's gate.
_GATE_HARNESS = r"""
source scripts/expand_loop.sh
cursor() {
  [ "$1" = "--owner-run-check" ] || return 99
  [ "$CURSOR_RC" = 3 ] && printf 'owner run needed: make judge-agreement-run\ntask: %s\n' "$2"
  return "$CURSOR_RC"
}
flag_for_human() { echo "FLAG: $1"; }
log() { echo "LOG: $*"; }
owner_run_gate T31.4c
echo "rc=$?"
"""


def _bash(script: str, env_extra: dict[str, str], tmp_path: Path) -> str:
    """Run ``script`` under Git Bash from the repo root and return its stdout."""
    (tmp_path / "logs").mkdir(exist_ok=True)
    (tmp_path / "state").mkdir(exist_ok=True)
    env = {
        **os.environ,
        "LOOP_LOG_DIR": (tmp_path / "logs").as_posix(),
        "LOOP_STATE_DIR": (tmp_path / "state").as_posix(),
        "PY_RUN": "true",
        "TRANSIENT_RETRY_SLEEP_SECS": "0",
        **env_extra,
    }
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


def _run_task(tmp_path: Path, session_logs: list[str]) -> tuple[str, list[tuple[str, str]]]:
    """Replay session_logs; return the harness output and each call's (prompt, args)."""
    for index, content in enumerate(session_logs, start=1):
        (tmp_path / f"call{index}.log").write_text(content, encoding="utf-8")
    out = _bash(_TASK_HARNESS, {"SEQ_DIR": tmp_path.as_posix()}, tmp_path)
    rows = (tmp_path / "calls.txt").read_text(encoding="utf-8").splitlines()
    return out, [tuple(row.split("|", 1)) for row in rows]  # type: ignore[misc]


def test_a_missing_token_resumes_the_same_session_once_and_its_token_counts(
    tmp_path: Path,
) -> None:
    out, calls = _run_task(tmp_path, ["edited files, then waited\n", "AUTO_STATUS: TASK_COMPLETE\n"])

    assert "rc=0 calls=2" in out
    assert "FLAG" not in out
    first_prompt, first_args = calls[0]
    resume_prompt, resume_args = calls[1]
    assert first_prompt.startswith("/expand-linear-next ")
    flag, session_id = first_args.split()
    assert flag == "--session-id" and _UUID_RE.match(session_id)
    assert resume_prompt == "/expand-linear-resume"
    assert resume_args.split() == ["--resume", session_id]


def test_a_second_missing_token_blocks_the_task(tmp_path: Path) -> None:
    out, calls = _run_task(tmp_path, ["no token\n", "still no token\n"])

    assert "rc=5 calls=2" in out
    assert "FLAG: no status token from task TASK" in out
    assert calls[1][0] == "/expand-linear-resume"


def test_a_usage_limit_log_is_not_resumed(tmp_path: Path) -> None:
    out, _ = _run_task(tmp_path, ["Claude usage limit reached. Your limit resets at 5am\n"])

    # The worker only reports it (rc 7); the pool drains, then restarts (DEC-372).
    assert "rc=7 calls=1" in out
    assert "RESTART" not in out


def test_each_task_gets_a_fresh_session_id(tmp_path: Path) -> None:
    """Two sessions sharing an id would resume the wrong conversation."""
    _, first = _run_task(tmp_path, ["AUTO_STATUS: TASK_COMPLETE\n"])
    (tmp_path / "calls.txt").unlink()
    _, second = _run_task(tmp_path, ["AUTO_STATUS: TASK_COMPLETE\n"])

    assert first[0][1] != second[0][1]


def test_owner_run_gate_stops_and_flags_when_evidence_is_missing(tmp_path: Path) -> None:
    out = _bash(_GATE_HARNESS, {"CURSOR_RC": "3"}, tmp_path)

    assert "rc=3" in out
    assert "LOG: owner run needed: make judge-agreement-run" in out
    assert "FLAG: owner run needed before T31.4c" in out


def test_owner_run_gate_dispatches_when_evidence_is_present(tmp_path: Path) -> None:
    out = _bash(_GATE_HARNESS, {"CURSOR_RC": "0"}, tmp_path)

    assert "rc=0" in out
    assert "FLAG" not in out


def test_owner_run_gate_halts_when_the_check_itself_fails(tmp_path: Path) -> None:
    """A broken check must not dispatch a session that might launch the judge."""
    out = _bash(_GATE_HARNESS, {"CURSOR_RC": "1"}, tmp_path)

    assert "rc=2" in out
    assert "FLAG: owner-run check failed for T31.4c" in out
