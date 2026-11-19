"""
Module: test_loop_services_teardown
Layer: test (unit)
Purpose: Pin the loop's docker teardown on exit:
    1. compat_services_down stops the loop's neo4j and the npcsystem-eval stack,
       never with -v (data volumes survive).
    2. on_loop_exit tears services down when --with-services brought them up,
       and skips teardown under --keep-services or without --with-services.
    3. --keep-services is an accepted flag.
Does NOT: run real docker — docker and docker-compose are stubbed on PATH.
Dependencies: scripts/expand_loop.sh, scripts/loop_compat.sh (sourced), Git Bash.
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
    not _GIT_BASH.exists(), reason="Git Bash required to source the loop scripts"
)

_STUB = '#!/usr/bin/env bash\necho "$(basename "$0") $*" >> "$CALLS_FILE"\n'


def _stub_bin(tmp_path: Path) -> tuple[Path, Path]:
    """Create stub docker/docker-compose binaries that log their argv; return (bin, calls)."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in ("docker", "docker-compose"):
        stub = bin_dir / name
        stub.write_text(_STUB, encoding="utf-8", newline="\n")
        stub.chmod(0o755)
    calls = tmp_path / "calls.txt"
    calls.write_text("", encoding="utf-8")
    return bin_dir, calls


def _run(harness: str, tmp_path: Path) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    """Run *harness* in Git Bash with stubbed docker on PATH; return (result, logged calls)."""
    bin_dir, calls = _stub_bin(tmp_path)
    bin_posix = subprocess.run(
        [str(_GIT_BASH), "-c", f'cygpath -u "{bin_dir}"'],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    env = {**os.environ, "CALLS_FILE": calls.as_posix(), "STUB_BIN": bin_posix}
    result = subprocess.run(
        [str(_GIT_BASH), "-c", 'export PATH="$STUB_BIN:$PATH"\n' + harness],
        cwd=_REPO_ROOT, env=env, capture_output=True, text=True, timeout=60, check=False,
    )
    return result, [ln for ln in calls.read_text(encoding="utf-8").splitlines() if ln]


def test_compat_services_down_stops_both_stacks_without_volumes(tmp_path: Path) -> None:
    """Teardown downs the loop compose project and the eval stack, keeping volumes."""
    result, calls = _run("source scripts/loop_compat.sh\ncompat_services_down\necho rc=$?", tmp_path)
    assert "rc=0" in result.stdout, result.stderr
    downs = [c for c in calls if " down" in c]
    assert any(c.startswith("docker-compose ") for c in downs), calls
    assert any("-p npcsystem-eval" in c for c in downs), calls
    assert not any(" -v" in c for c in downs), calls


def test_compat_services_down_never_fails_when_docker_errors(tmp_path: Path) -> None:
    """A failing docker binary must not make teardown return non-zero."""
    harness = (
        "source scripts/loop_compat.sh\n"
        "docker() { return 1; }\ndocker-compose() { return 1; }\n"
        "compat_services_down\necho rc=$?"
    )
    result, _ = _run(harness, tmp_path)
    assert "rc=0" in result.stdout, result.stderr


@pytest.mark.parametrize(
    ("with_services", "keep_services", "expect_down"),
    [("1", "0", True), ("1", "1", False), ("0", "0", False)],
)
def test_on_loop_exit_teardown_policy(
    tmp_path: Path, with_services: str, keep_services: str, expect_down: bool
) -> None:
    """on_loop_exit downs services only when the loop owns them, and always frees the lock."""
    lock = tmp_path / "loop.lock"
    lock.mkdir()
    harness = (
        "source scripts/expand_loop.sh\n"
        f"WITH_SERVICES={with_services}; KEEP_SERVICES={keep_services}\n"
        f'LOCK_DIR="{lock.as_posix()}"\n'
        "log() { :; }\n"
        "on_loop_exit\necho rc=$?"
    )
    result, calls = _run(harness, tmp_path)
    assert "rc=0" in result.stdout, result.stderr
    assert any(" down" in c for c in calls) is expect_down, calls
    assert not lock.exists()


def test_keep_services_flag_is_accepted(tmp_path: Path) -> None:
    """--keep-services parses and sets KEEP_SERVICES=1."""
    result, _ = _run(
        'set -- --keep-services\nsource scripts/expand_loop.sh "$@"\necho keep=$KEEP_SERVICES',
        tmp_path,
    )
    assert "keep=1" in result.stdout, result.stdout + result.stderr
