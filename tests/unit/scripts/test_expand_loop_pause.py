"""
Module: test_expand_loop_pause
Layer: test (unit)
Purpose: Pin the operator pause/resume protocol of the overnight loop:
    1. --pause / --resume / --pause-status write, remove and report the flag files and
       exit before preflight, resolving the state dir from the script, not the cwd.
    2. wait_while_paused returns at once with no request, idles while one exists
       (writing the `paused` ack) and returns once it is removed (clearing the ack).
    3. on_loop_exit clears the `paused` ack but keeps the operator's `pause` request.
Does NOT: launch claude, touch docker, or run the full loop.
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
    not _GIT_BASH.exists(), reason="Git Bash required to run the loop script"
)


def _run_bash(
    harness: str, state_dir: Path, *, cwd: Path = _REPO_ROOT, timeout: int = 60
) -> subprocess.CompletedProcess[str]:
    """Run a bash harness in Git Bash with LOOP_STATE_DIR pointed at *state_dir*."""
    env = {**os.environ, "LOOP_STATE_DIR": state_dir.as_posix()}
    return subprocess.run(
        [str(_GIT_BASH), "-c", harness],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def _ctl(flag: str, state_dir: Path, *, cwd: Path = _REPO_ROOT) -> subprocess.CompletedProcess[str]:
    """Invoke the loop script with one control *flag* by absolute path."""
    script = (_REPO_ROOT / "scripts" / "expand_loop.sh").as_posix()
    return _run_bash(f'bash "{script}" {flag}', state_dir, cwd=cwd)


# ---------------------------------------------------------------------------
# 1. control flags
# ---------------------------------------------------------------------------


def test_pause_resume_round_trip(tmp_path: Path) -> None:
    """--pause creates the request, --pause-status reports it, --resume clears it."""
    paused = _ctl("--pause", tmp_path)
    assert paused.returncode == 0, paused.stderr
    assert (tmp_path / "pause").exists()

    status = _ctl("--pause-status", tmp_path)
    assert status.returncode == 0
    assert "pause requested" in status.stdout

    resumed = _ctl("--resume", tmp_path)
    assert resumed.returncode == 0
    assert not (tmp_path / "pause").exists()
    assert "running" in _ctl("--pause-status", tmp_path).stdout


def test_status_reports_idle_when_ack_present(tmp_path: Path) -> None:
    """With both the request and the loop's ack, status says it is safe to disconnect."""
    (tmp_path / "pause").touch()
    (tmp_path / "paused").touch()
    assert "paused (idle" in _ctl("--pause-status", tmp_path).stdout


def test_resume_without_request_is_not_an_error(tmp_path: Path) -> None:
    """--resume on an unpaused loop exits 0 and leaves no flag behind."""
    result = _ctl("--resume", tmp_path)
    assert result.returncode == 0
    assert not (tmp_path / "pause").exists()


def test_control_flag_works_from_outside_the_repo(tmp_path: Path) -> None:
    """The state dir resolves from the script's location, so any cwd reaches it."""
    result = _ctl("--pause", tmp_path, cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "pause").exists()


# ---------------------------------------------------------------------------
# 2. wait_while_paused
# ---------------------------------------------------------------------------


def test_wait_returns_immediately_without_request(tmp_path: Path) -> None:
    """No pause file: the function returns 0 at once and writes no ack."""
    result = _run_bash(
        'source scripts/expand_loop.sh\nwait_while_paused\necho "rc=$?"', tmp_path, timeout=20
    )
    assert "rc=0" in result.stdout, result.stderr
    assert not (tmp_path / "paused").exists()


_HARNESS_WAIT = """\
source scripts/expand_loop.sh
PAUSE_POLL_SECS=1
touch "$LOOP_STATE_DIR/pause"
( sleep 3; [ -f "$LOOP_STATE_DIR/paused" ] && echo ack-seen; rm -f "$LOOP_STATE_DIR/pause" ) &
wait_while_paused
echo "rc=$?"
wait
"""


def test_wait_idles_until_request_removed(tmp_path: Path) -> None:
    """The ack exists while idle; removing the request resumes and clears the ack."""
    result = _run_bash(_HARNESS_WAIT, tmp_path)
    assert "ack-seen" in result.stdout, result.stdout + result.stderr
    assert "rc=0" in result.stdout
    assert "RESUMED" in result.stdout
    assert not (tmp_path / "paused").exists()


# ---------------------------------------------------------------------------
# 3. exit trap
# ---------------------------------------------------------------------------


def test_exit_clears_ack_but_keeps_request(tmp_path: Path) -> None:
    """on_loop_exit drops the stale ack; the operator's request survives a restart."""
    harness = (
        "source scripts/expand_loop.sh\n"
        "compat_services_down() { :; }\ncompat_lock_release() { :; }\n"
        'touch "$LOOP_STATE_DIR/pause" "$LOOP_STATE_DIR/paused"\n'
        "on_loop_exit\n"
    )
    result = _run_bash(harness, tmp_path, timeout=20)
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "pause").exists()
    assert not (tmp_path / "paused").exists()
