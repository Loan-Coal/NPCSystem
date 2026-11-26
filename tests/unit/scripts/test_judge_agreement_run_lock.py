"""
Module: test_judge_agreement_run_lock
Layer: test (unit)
Purpose: Pin scripts/judge_agreement_run.sh's use of the overnight loop's lock
         (planning/.loop-state/loop.lock, via loop_compat.sh's compat_lock_acquire):
         it refuses while a live pid holds the lock, reclaims a stale one, holds it for
         the whole run, and releases it on any exit. The Python batch is stubbed.
Does NOT: run the judge, Ollama or git — PYTHON points at a stub script.
Dependencies: scripts/judge_agreement_run.sh, scripts/loop_compat.sh, Git Bash.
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

# Logs whether the lock was held (and by whom) when the batch ran, then exits $STUB_RC.
_STUB = (
    '#!/usr/bin/env bash\n'
    'echo "ran $* held=$JUDGE_RUN_LOCK_HELD pid=$(cat "$JUDGE_RUN_LOCK_DIR/pid")" >> "$CALLS"\n'
    'exit "${STUB_RC:-0}"\n'
)


def _run(tmp_path: Path, prelude: str, stub_rc: int = 0) -> tuple[str, str, Path]:
    """Run the wrapper in Git Bash after *prelude*; return (stdout, calls, lockdir)."""
    stub = tmp_path / "stub_python.sh"
    stub.write_text(_STUB, encoding="utf-8", newline="\n")
    calls = tmp_path / "calls.txt"
    calls.write_text("", encoding="utf-8")
    lock = tmp_path / "state" / "loop.lock"
    env = {**os.environ, "CALLS": calls.as_posix(), "JUDGE_RUN_LOCK_DIR": lock.as_posix(),
           "PYTHON": stub.as_posix(), "STUB_RC": str(stub_rc)}
    harness = f'{prelude}\nbash scripts/judge_agreement_run.sh; echo "rc=$?"'
    result = subprocess.run(
        [str(_GIT_BASH), "-c", harness], cwd=_REPO_ROOT, env=env,
        capture_output=True, text=True, timeout=60, check=False,
    )
    return result.stdout + result.stderr, calls.read_text(encoding="utf-8"), lock


def test_refuses_while_a_live_process_holds_the_loop_lock(tmp_path: Path) -> None:
    """A lock whose pid is alive (this harness shell) blocks the run and is left intact."""
    prelude = 'mkdir -p "$JUDGE_RUN_LOCK_DIR" && echo $$ > "$JUDGE_RUN_LOCK_DIR/pid"'
    out, calls, lock = _run(tmp_path, prelude)
    assert "rc=3" in out, out
    assert "loop holds" in out
    assert calls == ""
    assert lock.is_dir()


def test_reclaims_a_stale_lock_holds_it_during_the_run_and_releases_it(tmp_path: Path) -> None:
    """A dead holder pid is reclaimed; the batch runs under the lock; exit removes it."""
    prelude = 'mkdir -p "$JUDGE_RUN_LOCK_DIR" && echo 999999 > "$JUDGE_RUN_LOCK_DIR/pid"'
    out, calls, lock = _run(tmp_path, prelude)
    assert "rc=0" in out, out
    assert "evals/judge_agreement_run.py" in calls
    assert "held=1" in calls and "pid=999999" not in calls
    assert not lock.exists()


@pytest.mark.parametrize("stub_rc", [1, 130])
def test_releases_the_lock_when_the_batch_fails_or_is_interrupted(
    tmp_path: Path, stub_rc: int
) -> None:
    """A failing or Ctrl-C'd batch (exit 130) still releases the lock, keeping its rc."""
    out, calls, lock = _run(tmp_path, ":", stub_rc=stub_rc)
    assert f"rc={stub_rc}" in out, out
    assert "held=1" in calls
    assert not lock.exists()
