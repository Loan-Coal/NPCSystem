"""
Layer: test (unit)
Purpose: Pin two loop stops. A red slow gate (T2) is remembered across launches until a green
    one or --ack-red (ISSUE-407). An expired claude login halts the night by name, at preflight
    and in the middle of a run (ISSUE-396).
Does NOT: launch claude, docker or make, or touch the real loop state.
"""

from __future__ import annotations

import os
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
_GIT_BASH = Path("C:/Program Files/Git/bin/bash.exe")
_AUTH_HALT = "HALT: claude auth expired - run claude /login"
_LOGGED_OUT = "Not logged in · Please run /login\n"

pytestmark = pytest.mark.skipif(
    not _GIT_BASH.exists(), reason="Git Bash required to source the loop script"
)

# The real preflight, up to its first stop. Only the worktree check and the model call are stubbed.
# No test may reach the steps after the login probe, so the working-tree check stops the rest.
# The branch name is stubbed too: the loop's own gate runs these tests in a detached pool worktree,
# where the real preflight stops at "detached HEAD" before the working-tree check.
_PREFLIGHT = r"""
source scripts/expand_loop.sh
COMPAT_POLL_SECS=1
preflight_worktree() { :; }
compat_gpu_lock_release() { :; }
git() {
  if [ "$1" = status ]; then echo " M stub"
  elif [ "$1" = rev-parse ] && [ "$2" = --abbrev-ref ]; then echo test-branch
  else command git "$@"; fi
}
claude() { echo "claude called" >> "$LOOP_STATE_DIR/claude-calls"; printf '%s' "$CLAUDE_SAYS"; }
COMMIT_DIRTY=0; ALLOW_MAIN=1
"""

_REAP = r"""
source scripts/expand_loop.sh
flag_for_human() { echo "FLAG: $1"; }
log() { echo "LOG: $*"; }
push_verified() { :; }
T2_SHA="$(git rev-parse HEAD)"; LAST_GREEN_T2="$T2_SHA"
T2_LOG="$LOOP_LOG_DIR/t2.log"; printf '%s\n' "$T2_TEXT" > "$T2_LOG"
( exit "$T2_RC" ) & T2_PID=$!
while kill -0 "$T2_PID" 2>/dev/null; do sleep 0.1; done
reap_t2
echo "frozen=$FROZEN"
"""

# run_pool with nothing to do: every external step is stubbed.
_RUN_POOL = r"""
source scripts/expand_loop.sh
POOL_POLL_SECS=0; HALT_NIGHT=1
pool_provision() { :; }
recover_pool_branches() { :; }
"""

_TASK = r"""
source scripts/expand_loop.sh
CALLS=0
run_claude_session() { CALLS=$((CALLS + 1)); printf '%s' "$CLAUDE_SAYS" > "$1"; }
post_session_checks() { return 0; }
flag_for_human() { echo "FLAG: $1"; }
log() { echo "LOG: $*"; }
run_one_task PHASE TASK
echo "rc=$? calls=$CALLS"
"""


def _bash(script: str, tmp_path: Path, **extra: str) -> str:
    """Run a harness in Git Bash with its logs and state under tmp_path; return its output."""
    for sub in ("logs", "state"):
        (tmp_path / sub).mkdir(exist_ok=True)
    env = {
        **os.environ,
        "LOOP_LOG_DIR": (tmp_path / "logs").as_posix(),
        "LOOP_STATE_DIR": (tmp_path / "state").as_posix(),
        "PY_RUN": "true",
        "CLAUDE_SAYS": "ok\n",
        **extra,
    }
    done = subprocess.run([str(_GIT_BASH), "-c", script], cwd=_REPO_ROOT, env=env, capture_output=True,
                          text=True, encoding="utf-8", timeout=60, check=False)
    return done.stdout + done.stderr


def _red_file(tmp_path: Path) -> Path:
    (tmp_path / "state").mkdir(exist_ok=True)
    red = tmp_path / "state" / "t2-red"
    red.write_text("sha=abc1234\nlog=/logs/t2-abc1234.log\ntime=2026-12-08 03:00:00\n", encoding="utf-8")
    return red


@pytest.mark.parametrize("text", ["make: *** [Makefile:12: lint] Error 1", "no integration test ran"])
def test_a_red_or_unrun_slow_gate_leaves_a_record(tmp_path: Path, text: str) -> None:
    out = _bash(_REAP, tmp_path, T2_RC="2", T2_TEXT=text)
    assert "frozen=1" in out, out
    lines = (tmp_path / "state" / "t2-red").read_text(encoding="utf-8").splitlines()
    record = dict(line.split("=", 1) for line in lines)
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=_REPO_ROOT, text=True).strip()
    written = datetime.strptime(record.pop("time"), "%Y-%m-%d %H:%M:%S")
    assert record == {"sha": head, "log": (tmp_path / "logs" / "t2.log").as_posix()}
    assert abs(datetime.now() - written) < timedelta(minutes=5)


def test_a_green_slow_gate_deletes_the_record(tmp_path: Path) -> None:
    red = _red_file(tmp_path)
    out = _bash(_REAP, tmp_path, T2_RC="0", T2_TEXT="ok")
    assert "frozen=0" in out, out
    assert not red.exists()


def test_preflight_refuses_after_a_red_slow_gate(tmp_path: Path) -> None:
    red = _red_file(tmp_path)
    out = _bash(_PREFLIGHT + "preflight", tmp_path)
    assert "FATAL: the last slow gate (T2)" in out, out
    assert "abc1234" in out and "/logs/t2-abc1234.log" in out and "--ack-red" in out
    assert red.exists()


def test_ack_red_passes_but_a_later_preflight_failure_keeps_the_record(tmp_path: Path) -> None:
    red = _red_file(tmp_path)
    out = _bash(f"set -- --ack-red\n{_PREFLIGHT}\npreflight", tmp_path)
    assert "acknowledged" in out and "abc1234" in out, out
    assert "FATAL: working tree not clean" in out, "preflight must get past the red check"
    assert red.exists(), "a launch that never started must not forget the red"


@pytest.mark.parametrize(("dry_run", "kept"), [("0", False), ("1", True)])
def test_an_acknowledged_red_is_cleared_once_a_real_run_starts(tmp_path: Path, dry_run: str, kept: bool) -> None:
    red = _red_file(tmp_path)
    out = _bash(f"set -- --ack-red\n{_RUN_POOL}\nDRY_RUN={dry_run}\nrun_pool; echo rc=$?", tmp_path)
    assert "rc=0" in out, out
    assert red.exists() is kept


def test_preflight_halts_when_claude_is_logged_out(tmp_path: Path) -> None:
    out = _bash(_PREFLIGHT + "preflight", tmp_path, CLAUDE_SAYS=_LOGGED_OUT)
    assert _AUTH_HALT in out, out
    assert "working tree not clean" not in out


@pytest.mark.parametrize(("dry_run", "calls"), [("0", True), ("1", False)])
def test_the_login_probe_passes_and_a_dry_run_makes_no_model_call(
    tmp_path: Path, dry_run: str, calls: bool
) -> None:
    out = _bash(f"{_PREFLIGHT}\nDRY_RUN={dry_run}\npreflight", tmp_path)
    assert "FATAL: working tree not clean" in out, out
    assert (tmp_path / "state" / "claude-calls").exists() is calls


def test_a_login_that_expires_mid_run_halts_the_night_without_a_resume(tmp_path: Path) -> None:
    out = _bash(_TASK, tmp_path, CLAUDE_SAYS=_LOGGED_OUT)
    assert "rc=2 calls=1" in out, out
    assert _AUTH_HALT in out
    assert "no status token" not in out


def test_a_report_that_mentions_the_login_error_is_not_an_expired_login(tmp_path: Path) -> None:
    out = _bash(_TASK, tmp_path, CLAUDE_SAYS="The log said: Not logged in\nAUTO_STATUS: TASK_COMPLETE\n")
    assert "rc=0 calls=1" in out, out
    assert _AUTH_HALT not in out
