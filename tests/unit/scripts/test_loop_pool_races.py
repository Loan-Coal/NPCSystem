"""
Module: test_loop_pool_races
Layer: test (unit)
Purpose: Pin that one worker's failure never strands its siblings' finished work in the
    parallel loop (DEC-372, DEC-373): a halt keeps landing what is gated, a broken loop tree
    parks the queue and says so, a finished commit lands whatever the session's exit looked
    like, recovery never half-lands a multi-commit branch, git's background gc stays off while
    worktrees race on shared refs, and concurrent flags reach the morning report whole.
Does NOT: launch claude, run make, or touch the real roadmap or repository.
Dependencies: scripts/expand_loop.sh (sourced, its `main` guarded), Git Bash, git.
Used by: pytest (make test / make check)
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
_GIT_BASH = Path("C:/Program Files/Git/bin/bash.exe")
_TRAILER = "Loop-Task: P.1\nLoop-Status: TASK_COMPLETE"

pytestmark = pytest.mark.skipif(
    not _GIT_BASH.exists(), reason="Git Bash required to source the loop script"
)

_PRELUDE = r"""
source scripts/expand_loop.sh
flag_for_human() { echo "FLAG: $1 | $2"; }
log() { echo "LOG: $*"; }
"""

# The pool loop with every external step stubbed: what is left is the control flow under test.
_POOL_STUBS = r"""
DRY_RUN=1; POOL_POLL_SECS=0
recover_pool_branches() { :; }
reap_workers() { :; }
reap_t2() { :; }
dispatch_ready() { :; }
start_t2() { echo "T2 started"; LANDINGS_SINCE_T2=0; }
"""


def _bash(script: str, tmp_path: Path, **extra: str) -> str:
    for sub in ("logs", "state"):
        (tmp_path / sub).mkdir(exist_ok=True)
    env = {
        **os.environ,
        "LOOP_LOG_DIR": (tmp_path / "logs").as_posix(),
        "LOOP_STATE_DIR": (tmp_path / "state").as_posix(),
        "PY_RUN": Path(sys.executable).as_posix(),
        **extra,
    }
    done = subprocess.run([str(_GIT_BASH), "-c", script], cwd=_REPO_ROOT, env=env,
                          capture_output=True, text=True, timeout=120, check=False)
    return done.stdout + done.stderr


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


def _repo_with_task_branch(tmp_path: Path, commits: int) -> tuple[Path, str, str]:
    """A repo on `night` plus loop/P.1 holding `commits` commits, the last one trailered.

    Returns (repo, base sha, tip sha). The repo is left with loop/P.1 checked out, as a
    worker's worktree is when its session ends.
    """
    repo = tmp_path / "repo"
    (repo / "planning").mkdir(parents=True)
    (repo / "planning" / "ROADMAP.md").write_text(
        "<!-- LOOP:QUEUE start -->\n### Phase P\n- [ ] **P.1** work\nFiles: `a.py`.\nDeps: none\n"
        "<!-- LOOP:QUEUE end -->\n", encoding="utf-8", newline="\n")
    (repo / "a.py").write_text("x = 0\n", encoding="utf-8", newline="\n")
    _git(repo.parent, "init", "-q", "-b", "night", str(repo))
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "t")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    base = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "-q", "-b", "loop/P.1")
    for n in range(1, commits + 1):
        (repo / "a.py").write_text(f"x = {n}\n", encoding="utf-8", newline="\n")
        message = f"feat: P.1 part {n}" + (f"\n\n{_TRAILER}" if n == commits else "")
        _git(repo, "commit", "-q", "-am", message)
    return repo, base, _git(repo, "rev-parse", "HEAD")


def test_a_halt_still_lands_the_finished_work_of_the_other_workers(tmp_path: Path) -> None:
    out = _bash(_PRELUDE + _POOL_STUBS + r"""
land_next() {
  [ "${#LAND_QUEUE[@]}" -gt 0 ] || return 1
  echo "LANDED ${LAND_QUEUE[0]%% *}"; LAND_QUEUE=("${LAND_QUEUE[@]:1}")
  LANDINGS_SINCE_T2=$((LANDINGS_SINCE_T2 + 1)); return 0
}
HALT_NIGHT=1
LAND_QUEUE=("A.2 aaa" "A.3 bbb")
run_pool; echo "rc=$?"
""", tmp_path)
    assert "LANDED A.2" in out and "LANDED A.3" in out, out
    assert "T2 started" in out, "work landed during a halt must still get its slow gate"
    assert "rc=0" in out


def test_a_broken_loop_tree_parks_the_whole_queue_and_names_it(tmp_path: Path) -> None:
    out = _bash(_PRELUDE + _POOL_STUBS + r"""
check_loop_tree() { return 1; }
LAND_QUEUE=("A.2 aaa" "A.3 bbb")
run_pool; echo "rc=$?"
echo "queue=${LAND_QUEUE[*]}"
""", tmp_path)
    assert "queue=A.2 aaa A.3 bbb" in out, "no entry may be dropped when landing stops"
    assert "T2 started" not in out
    report = out.split("finished task(s) parked", 1)
    assert len(report) == 2, out
    assert "loop/A.2 at aaa" in report[1] and "loop/A.3 at bbb" in report[1], out


@pytest.mark.parametrize("rc", ["5", "7", "2"])  # no token or timeout, usage limit, leak guard
def test_a_committed_task_lands_whatever_its_session_exit_looked_like(tmp_path: Path, rc: str) -> None:
    repo, base, tip = _repo_with_task_branch(tmp_path, commits=1)
    out = _bash(_PRELUDE + r"""
cd "$TMP_REPO" || exit 9
pool_path() { echo "$TMP_REPO"; }
on_worker_done 1 P.1 "$BASE" "$RC"
echo "queue=${LAND_QUEUE[*]}"; echo "blocked=$BLOCKED_IDS"
""", tmp_path, TMP_REPO=repo.as_posix(), BASE=base, RC=rc)
    assert f"queue=P.1 {tip}" in out, out
    assert "blocked=" in out.splitlines(), "a finished commit is landed, not blocked"


def test_a_blocked_task_without_a_commit_is_still_blocked(tmp_path: Path) -> None:
    repo, base, _ = _repo_with_task_branch(tmp_path, commits=0)
    out = _bash(_PRELUDE + r"""
cd "$TMP_REPO" || exit 9
pool_path() { echo "$TMP_REPO"; }
on_worker_done 1 P.1 "$BASE" 5
echo "queue=${LAND_QUEUE[*]}"; echo "blocked=$BLOCKED_IDS"
""", tmp_path, TMP_REPO=repo.as_posix(), BASE=base)
    assert "queue=" in out.splitlines() and "blocked=P.1" in out.splitlines(), out


@pytest.mark.parametrize(("commits", "queued"), [(1, True), (2, False)])
def test_recovery_lands_only_a_single_commit_branch(tmp_path: Path, commits: int, queued: bool) -> None:
    repo, _, tip = _repo_with_task_branch(tmp_path, commits=commits)
    _git(repo, "checkout", "-q", "night")
    out = _bash(_PRELUDE + r"""
cd "$TMP_REPO" || exit 9
recover_pool_branches
echo "queue=${LAND_QUEUE[*]}"
""", tmp_path, TMP_REPO=repo.as_posix(), ROADMAP_FILE=(repo / "planning" / "ROADMAP.md").as_posix())
    assert (f"queue=P.1 {tip}" in out) is queued, out
    if not queued:
        assert "FLAG: loop/P.1 not recovered" in out, "a skipped branch must be named for the morning"


def test_git_background_gc_is_off_for_everything_the_loop_runs(tmp_path: Path) -> None:
    out = _bash(_PRELUDE + r"""
echo "gc=$(git config --get gc.auto)"
echo "maint=$(git config --get maintenance.auto)"
""", tmp_path)
    assert "gc=0" in out and "maint=false" in out, out


def test_concurrent_flags_reach_the_report_whole(tmp_path: Path) -> None:
    report = tmp_path / "human.md"
    _bash(r"""
source scripts/expand_loop.sh
log() { :; }
for i in $(seq 1 24); do
  flag_for_human "title-$i" "$(for j in $(seq 1 40); do echo "detail-$i-$j"; done)" &
done
wait
""", tmp_path, HUMAN_VERIFICATION_FILE=report.as_posix())
    text = report.read_text(encoding="utf-8")
    entries = re.split(r"\n(?=## )", text.strip())
    assert len(entries) == 24, f"{len(entries)} entries"
    for entry in entries:
        i = re.search(r"title-(\d+)", entry.splitlines()[0]).group(1)  # type: ignore[union-attr]
        assert entry.splitlines()[2:] == [f"detail-{i}-{j}" for j in range(1, 41)], entry[:200]


@pytest.mark.parametrize(("stack", "t2_pid", "gpu", "started"), [
    ("0", "", "free", True),
    ("1", "", "free", True),
    ("0", "123", "free", False),  # never beside a running slow gate
    ("1", "", "busy", False),  # an eval-stack task needs the shared GPU
])
def test_an_exclusive_task_starts_without_a_slow_gate_first(
        tmp_path: Path, stack: str, t2_pid: str, gpu: str, started: bool) -> None:
    """DEC-412: landings since the last slow gate (T2) no longer force one before an exclusive task."""
    out = _bash(_PRELUDE + r"""
cursor() { echo "PHASE=P TASK=P.1 EXCLUSIVE=1 STACK=$STACK"; }
owner_run_gate() { return 0; }
compat_gpu_lock_try() { [ "$GPU" = "free" ]; }
start_t2() { echo "T2 started"; }
start_worker() { echo "STARTED $3"; }
WORKERS=3; LANDINGS_SINCE_T2=3; T2_PID="$T2"
dispatch_ready; echo "landings=$LANDINGS_SINCE_T2"
""", tmp_path, STACK=stack, T2=t2_pid, GPU=gpu)
    assert ("STARTED P.1" in out) is started, out
    assert "T2 started" not in out and "landings=3" in out, out
