"""
Module: test_loop_retry
Layer: test (unit)
Purpose: Pin what a red landing gate costs (DEC-379): failed tests are rerun alone first, and a
    retry starts from the previous commit with the failure text, not from an empty tree.
Does NOT: launch claude, run make, or touch the real roadmap.
Dependencies: scripts/expand_loop.sh (sourced, its `main` guarded), Git Bash.
Used by: pytest (make test / make test-loop)
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
_GIT_BASH = Path("C:/Program Files/Git/bin/bash.exe")

pytestmark = pytest.mark.skipif(not _GIT_BASH.exists(), reason="Git Bash required to source the loop script")

_PRELUDE = r"""
source scripts/expand_loop.sh
flag_for_human() { echo "FLAG: $1"; }
log() { echo "LOG: $*"; }
"""


def _bash(script: str, tmp_path: Path, **extra: str) -> str:
    for sub in ("logs", "state"):
        (tmp_path / sub).mkdir(exist_ok=True)
    env = {
        **os.environ,
        "LOOP_LOG_DIR": (tmp_path / "logs").as_posix(),
        "LOOP_STATE_DIR": (tmp_path / "state").as_posix(),
        "PY_RUN": Path(sys.executable).as_posix(),
        "LOGF": (tmp_path / "t1.log").as_posix(),
        **extra,
    }
    done = subprocess.run([str(_GIT_BASH), "-c", script], cwd=_REPO_ROOT, env=env, capture_output=True,
                          text=True, encoding="utf-8", timeout=120, check=False)
    return done.stdout + done.stderr


# int_run <secs> <log> <cmd...>: make is green for check-fast, red for test; pytest answers RERUN_RC.
_GATE = _PRELUDE + r"""
DRY_RUN=0
int_run() {
  local logf="$2"; shift 2; echo "INT: $*"
  case "$*" in
    *check-fast*) return 0 ;;
    make*test) printf '%s' "$TEST_LOG" > "$logf"; return 1 ;;
    *pytest*) return "$RERUN_RC" ;;
  esac
}
gate_t1 P.1 "$LOGF"; echo "gate=$?"
"""
_FAILED = "FAILED tests/a.py::test_x - AssertionError: boom\nFAILED tests/b.py::test_y[1] - Timeout\n2 failed\n"


@pytest.mark.parametrize(("rerun_rc", "gate"), [("0", "gate=0"), ("1", "gate=1")])
def test_failed_tests_are_rerun_alone_once(tmp_path: Path, rerun_rc: str, gate: str) -> None:
    out = _bash(_GATE, tmp_path, TEST_LOG=_FAILED, RERUN_RC=rerun_rc)
    reruns = [line for line in out.splitlines() if line.startswith("INT:") and "pytest" in line]
    assert len(reruns) == 1 and reruns[0].endswith("tests/a.py::test_x tests/b.py::test_y[1]"), out
    assert gate in out


@pytest.mark.parametrize("log", ["killed, no summary\n",
                                 "FAILED tests/a.py::t - x\n3 failed, 9 passed in 2s\n",
                                 "INTERNALERROR> boom\nFAILED tests/a.py::t - x\n1 failed in 2s\n",
                                 "ERROR tests/a.py - ImportError\nFAILED tests/b.py::t - x\n"])
def test_a_red_run_without_a_clean_failure_list_is_not_excused(tmp_path: Path, log: str) -> None:
    out = _bash(_GATE, tmp_path, TEST_LOG=log, RERUN_RC="0")
    assert "pytest" not in out and "gate=1" in out, out


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


def _repo_with_attempt(tmp_path: Path, tip_text: str) -> tuple[Path, str]:
    """A repo whose tip holds `tip_text` in a.py, and a failed attempt that edited the old a.py."""
    repo = tmp_path / "w1"
    _git(tmp_path, "init", "-q", "-b", "night", str(repo))
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "t")
    (repo / "a.py").write_text("x = 1\n", encoding="utf-8", newline="\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    _git(repo, "checkout", "-q", "-b", "attempt")
    (repo / "a.py").write_text("x = 2\n", encoding="utf-8", newline="\n")
    (repo / "new.py").write_text("y = 1\n", encoding="utf-8", newline="\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "attempt")
    sha = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "-q", "night")
    (repo / "a.py").write_text(tip_text, encoding="utf-8", newline="\n")
    (repo / "other.py").write_text("z = 1\n", encoding="utf-8", newline="\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "someone else landed")
    return repo, sha


_SEED = _PRELUDE + r"""
cd "$TMP_REPO" || exit 9
requeue_or_block P.1 "tier-1 gate red: lint" "$SHA" "E   boom at line 3"
seed_retry "$TMP_REPO" P.1
echo "head=$(git log -1 --format=%s) staged=$(git diff --cached --name-only | wc -l) a=$(cat a.py) new=$(ls new.py 2>/dev/null)"
printf 'NOTE: %s\n' "$RETRY_NOTE"
"""


def test_a_retry_starts_from_the_previous_attempt_with_the_failure_text(tmp_path: Path) -> None:
    repo, sha = _repo_with_attempt(tmp_path, "x = 1\n")
    out = _bash(_SEED, tmp_path, TMP_REPO=repo.as_posix(), SHA=sha)
    assert "head=someone else landed staged=0 a=x = 2 new=new.py" in out, out
    assert "E   boom at line 3" in out and "already applied" in out, out


def test_a_retry_that_no_longer_applies_gets_a_clean_tree_and_the_old_commit_to_read(tmp_path: Path) -> None:
    repo, sha = _repo_with_attempt(tmp_path, "x = 99\n")
    out = _bash(_SEED, tmp_path, TMP_REPO=repo.as_posix(), SHA=sha)
    assert "staged=0 a=x = 99 new=" in out and f"git show {sha}" in out, out
    assert _git(repo, "status", "--porcelain") == ""


def test_a_first_attempt_has_no_retry_note(tmp_path: Path) -> None:
    repo, _sha = _repo_with_attempt(tmp_path, "x = 1\n")
    out = _bash(_PRELUDE + 'RETRY_NOTE=stale\nseed_retry "$TMP_REPO" P.2\necho "note=[$RETRY_NOTE]"', tmp_path,
                TMP_REPO=repo.as_posix())
    assert "note=[]" in out, out
