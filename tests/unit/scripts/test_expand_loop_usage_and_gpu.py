"""
Module: test_expand_loop_usage_and_gpu
Layer: test (unit)
Purpose: Pin (1) that expand_loop.sh recognises the CLI's real limit message and sleeps until the
    reset time it names, and (2) the cross-repo GPU lock in loop_compat.sh that the loop shares
    with ../AssetLab and ../NpcDemoUnity (a mkdir lock holding a Windows pid).
Does NOT: launch claude, Ollama or docker; run the loop's preflight.
Dependencies: scripts/expand_loop.sh and scripts/loop_compat.sh (sourced), Git Bash.
Used by: pytest (make test / make check)

Why this exists: on 2026-09-18 task T10.1's log held "You've hit your session limit · resets
5:50pm (Europe/Budapest)". The old pattern wanted "usage limit" or "resets at", so the loop
resumed, blocked the task and later halted the night instead of sleeping. And a second overnight
loop (NpcDemoUnity, AssetLab GPU generation) now shares the 12 GB GPU: Ollama's model and a
Hunyuan job must never be loaded at once, so both sides take one lock.
"""

from __future__ import annotations

import os
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
_GIT_BASH = Path("C:/Program Files/Git/bin/bash.exe")
_REAL_LINE = "You've hit your session limit · resets 5:50pm (Europe/Budapest)\n"

pytestmark = pytest.mark.skipif(
    not _GIT_BASH.exists(), reason="Git Bash required to source the loop scripts"
)


def _bash(tmp_path: Path, body: str, **extra: str) -> str:
    """Source the loop script (no main) in Git Bash, run *body*, return stdout+stderr."""
    env = {
        **os.environ,
        "LOOP_LOG_DIR": (tmp_path / "logs").as_posix(),
        "LOOP_STATE_DIR": (tmp_path / "state").as_posix(),
        "GPU_LOCK_DIR": (tmp_path / "gpu.lock").as_posix(),
        "PY_RUN": "true",
        **extra,
    }
    (tmp_path / "logs").mkdir(exist_ok=True)
    (tmp_path / "state").mkdir(exist_ok=True)
    done = subprocess.run(
        [str(_GIT_BASH), "-c", f"source scripts/expand_loop.sh\nlog() {{ :; }}\n{body}"],
        cwd=_REPO_ROOT, env=env, capture_output=True, text=True, encoding="utf-8",
        timeout=60, check=False,
    )
    return done.stdout + done.stderr


def test_the_real_session_limit_line_is_a_usage_limit(tmp_path: Path) -> None:
    """The CLI's current wording is detected; an ordinary log is not."""
    (tmp_path / "limit.log").write_text(_REAL_LINE, encoding="utf-8")
    (tmp_path / "plain.log").write_text("working on T1.2\nAUTO_STATUS missing\n", encoding="utf-8")
    out = _bash(tmp_path, f'looks_like_usage_limit "{(tmp_path / "limit.log").as_posix()}" && echo LIMIT\n'
                          f'looks_like_usage_limit "{(tmp_path / "plain.log").as_posix()}" || echo PLAIN')
    assert "LIMIT" in out and "PLAIN" in out, out


def test_sleep_lasts_until_the_named_reset_plus_a_margin(tmp_path: Path) -> None:
    """'resets <time>' two hours ahead gives about 2 h + 5 min, not the fixed 5 h fallback."""
    reset = (datetime.now() + timedelta(hours=2)).strftime("%I:%M%p").lstrip("0").lower()
    (tmp_path / "limit.log").write_text(f"You've hit your session limit · resets {reset} (Europe/Budapest)\n",
                                        encoding="utf-8")
    out = _bash(tmp_path, f'usage_reset_sleep_secs "{(tmp_path / "limit.log").as_posix()}"',
                USAGE_RESET_SLEEP_SECS="18000")
    secs = int(out.strip().splitlines()[-1])
    assert 2 * 3600 + 300 - 120 <= secs <= 2 * 3600 + 300 + 60, out


def test_an_unreadable_reset_falls_back_to_the_fixed_sleep(tmp_path: Path) -> None:
    """No parsable time in the log keeps the old fixed sleep."""
    (tmp_path / "limit.log").write_text("usage limit reached\n", encoding="utf-8")
    out = _bash(tmp_path, f'usage_reset_sleep_secs "{(tmp_path / "limit.log").as_posix()}"',
                USAGE_RESET_SLEEP_SECS="18000")
    assert out.strip().splitlines()[-1] == "18000", out


def test_gpu_lock_is_exclusive_while_its_holder_lives(tmp_path: Path) -> None:
    """A second process cannot take the lock while the holder's Windows pid is alive."""
    out = _bash(tmp_path, 'compat_gpu_lock_try npcsystem && echo FIRST\n'
                          'bash -c "source scripts/loop_compat.sh; compat_gpu_lock_try other" || echo REFUSED\n'
                          'cat "$GPU_LOCK_DIR/owner"')
    assert "FIRST" in out and "REFUSED" in out and "npcsystem" in out, out


def test_gpu_lock_left_by_a_dead_process_is_reclaimed(tmp_path: Path) -> None:
    """A lock whose pid is not a running process is stale and gets taken over."""
    lock = tmp_path / "gpu.lock"
    lock.mkdir()
    (lock / "pid").write_text("999999\n", encoding="utf-8")
    out = _bash(tmp_path, 'compat_gpu_lock_try npcsystem && echo TAKEN; cat "$GPU_LOCK_DIR/owner"')
    assert "TAKEN" in out and "npcsystem" in out, out


def test_gpu_lock_release_leaves_someone_elses_lock_alone(tmp_path: Path) -> None:
    """Release removes only a lock this process holds."""
    lock = tmp_path / "gpu.lock"
    lock.mkdir()
    (lock / "pid").write_text(f"{os.getpid()}\n", encoding="utf-8")  # alive: this pytest process
    out = _bash(tmp_path, 'compat_gpu_lock_release; [ -d "$GPU_LOCK_DIR" ] && echo KEPT')
    assert "KEPT" in out, out
