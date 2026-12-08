"""
Layer: test (unit)
Purpose: Pin scripts/gpu_run.sh: a command runs only while it holds the shared GPU lock, and the lock
    is released and Ollama unloaded however the command ends (DEC-376).
Does NOT: call Ollama (curl is a stub) or touch the machine's real GPU lock.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
_GIT_BASH = Path("C:/Program Files/Git/bin/bash.exe")
_STUB_CURL = """#!/usr/bin/env bash
echo "$*" >> "$CURL_LOG"
case "$*" in */api/ps*) echo '{"models":[{"name":"stub:7b"}]}' ;; esac
"""

pytestmark = pytest.mark.skipif(not _GIT_BASH.exists(), reason="Git Bash required to run gpu_run.sh")


def _gpu_run(tmp_path: Path, args: str) -> subprocess.CompletedProcess[str]:
    """Run gpu_run.sh with `args` (bash syntax), a stub curl and a lock under tmp_path."""
    stubs = tmp_path / "bin"
    stubs.mkdir()
    (stubs / "curl").write_text(_STUB_CURL, encoding="utf-8", newline="\n")
    env = {
        **os.environ,
        "GPU_LOCK_DIR": (tmp_path / "gpu.lock").as_posix(),
        "CURL_LOG": (tmp_path / "curl.log").as_posix(),
        "STUBS": stubs.as_posix(),
    }
    # Git Bash puts its own folders first on PATH, so the stub goes in front from the inside.
    script = f'chmod +x "$STUBS/curl"; PATH="$(cygpath -u "$STUBS"):$PATH" bash scripts/gpu_run.sh {args}'
    return subprocess.run([str(_GIT_BASH), "-c", script], cwd=_REPO_ROOT, env=env, capture_output=True,
                          text=True, encoding="utf-8", timeout=60, check=False)


def _unloaded(tmp_path: Path) -> bool:
    log = tmp_path / "curl.log"
    calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return any('"model":"stub:7b","keep_alive":0' in call for call in calls)


def test_the_command_holds_the_lock_and_success_releases_it(tmp_path: Path) -> None:
    done = _gpu_run(tmp_path, """--owner me -- bash -c 'cat "$GPU_LOCK_DIR/owner"'""")
    assert (done.returncode, done.stdout.strip()) == (0, "me"), done.stderr
    assert not (tmp_path / "gpu.lock").exists()
    assert _unloaded(tmp_path)


def test_a_failing_command_keeps_its_exit_code_and_releases_the_lock(tmp_path: Path) -> None:
    done = _gpu_run(tmp_path, "-- bash -c 'exit 7'")
    assert done.returncode == 7, done.stderr
    assert not (tmp_path / "gpu.lock").exists()
    assert _unloaded(tmp_path)


def test_an_interrupted_run_releases_the_lock(tmp_path: Path) -> None:
    done = _gpu_run(tmp_path, "-- bash -c 'kill -INT $PPID'")
    assert done.returncode == 130, done.stderr
    assert not (tmp_path / "gpu.lock").exists()
    assert _unloaded(tmp_path)


def test_a_held_lock_exits_75_names_the_holder_and_unloads_nothing(tmp_path: Path) -> None:
    lock = tmp_path / "gpu.lock"
    lock.mkdir()
    (lock / "pid").write_text(f"{os.getpid()}\n", encoding="utf-8")  # alive: this pytest process
    (lock / "owner").write_text("assetlab\n", encoding="utf-8")
    done = _gpu_run(tmp_path, "--wait 0 -- echo RAN")
    assert done.returncode == 75, done.stderr
    assert "assetlab" in done.stderr and "RAN" not in done.stdout
    assert lock.exists() and not _unloaded(tmp_path)


@pytest.mark.parametrize("args", ["", "--owner me --", "--wait soon -- true", "--owner", "echo hi"])
def test_bad_usage_exits_2_without_taking_the_lock(tmp_path: Path, args: str) -> None:
    done = _gpu_run(tmp_path, args)
    assert done.returncode == 2, done.stderr
    assert "usage:" in done.stderr
    assert not (tmp_path / "curl.log").exists()
