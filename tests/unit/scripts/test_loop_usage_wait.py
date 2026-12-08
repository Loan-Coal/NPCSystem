"""
Module: test_loop_usage_wait
Layer: test (unit)
Purpose: Pin how the overnight loop survives a usage limit (DEC-379): it waits in the same
    process, then continues the interrupted sessions in their own worktrees.
Does NOT: launch claude, sleep for real, or touch the real roadmap or worktrees.
Dependencies: scripts/expand_loop.sh (sourced, its `main` guarded), Git Bash.
Used by: pytest (make test / make test-loop)

Why this exists: on 2026-12-06 the loop re-executed itself with an argument list the parser had
already emptied, so 3 workers became 1, and every interrupted task was redone from zero.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
_GIT_BASH = Path("C:/Program Files/Git/bin/bash.exe")
_SESSION = "11111111-2222-4333-8444-555555555555"

pytestmark = pytest.mark.skipif(not _GIT_BASH.exists(), reason="Git Bash required to source the loop script")

_PRELUDE = r"""
source scripts/expand_loop.sh
flag_for_human() { echo "FLAG: $1"; }
log() { echo "LOG: $*"; }
"""

# A clock that only moves when the driver sleeps.
_FAKE_CLOCK = r"""
NOW=1000000
date() { if [ "$1" = "+%s" ]; then echo "$NOW"; else command date "$@"; fi; }
sleep() { NOW=$((NOW + $1)); }
usage_reset_sleep_secs() { echo "$RESET_SECS"; }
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
    done = subprocess.run([str(_GIT_BASH), "-c", script], cwd=_REPO_ROOT, env=env, capture_output=True,
                          text=True, encoding="utf-8", timeout=120, check=False)
    return done.stdout + done.stderr


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


def _interrupted_worktree(tmp_path: Path) -> tuple[Path, str]:
    """A worker tree on loop/P.1 with uncommitted work, as a usage limit leaves it."""
    repo = tmp_path / "w1"
    _git(tmp_path, "init", "-q", "-b", "night", str(repo))
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "t")
    (repo / "ROADMAP.md").write_text("- [ ] **P.1** work\n", encoding="utf-8", newline="\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    _git(repo, "checkout", "-q", "-b", "loop/P.1")
    (repo / "half.py").write_text("x = 1\n", encoding="utf-8", newline="\n")
    return repo, _git(repo, "rev-parse", "HEAD")


def test_the_wait_lasts_until_the_reset_and_then_carries_on(tmp_path: Path) -> None:
    out = _bash(_PRELUDE + _FAKE_CLOCK + 'STOP_EPOCH=""\nwait_for_usage_reset; echo "rc=$? now=$NOW"', tmp_path,
                RESET_SECS="600")
    assert "rc=0 now=1000600" in out, out


def test_a_reset_after_the_stop_time_ends_the_night_without_waiting(tmp_path: Path) -> None:
    out = _bash(_PRELUDE + _FAKE_CLOCK + 'STOP_EPOCH=1000500\nwait_for_usage_reset; echo "rc=$? now=$NOW"', tmp_path,
                RESET_SECS="600")
    assert "rc=1 now=1000000" in out, out


def test_a_limit_straight_after_the_reset_stops_instead_of_spinning(tmp_path: Path) -> None:
    out = _bash(_PRELUDE + _FAKE_CLOCK + r"""
STOP_EPOCH=""
wait_for_usage_reset; echo "first=$?"
NOW=$((NOW + 60)); wait_for_usage_reset; echo "second=$?"
""", tmp_path, RESET_SECS="600")
    assert "first=0" in out and "second=1" in out and "FLAG:" in out, out


def test_two_limits_with_no_landing_between_them_do_not_stop_the_run(tmp_path: Path) -> None:
    """The old no-progress guard ended the night here; a long task may span two windows."""
    out = _bash(_PRELUDE + _FAKE_CLOCK + r"""
STOP_EPOCH=""
for i in 1 2 3 4 5 6; do wait_for_usage_reset; echo "wait$i=$?"; NOW=$((NOW + 9000)); done
""", tmp_path, RESET_SECS="600")
    assert [f"wait{i}=0" in out for i in range(1, 7)] == [True] * 6, out


def test_the_pool_keeps_its_workers_stop_time_and_blocked_list_across_a_limit(tmp_path: Path) -> None:
    out = _bash(_PRELUDE + r"""
DRY_RUN=1; POOL_POLL_SECS=0; WORKERS=3; STOP_EPOCH=9999999999
recover_pool_branches() { :; }
reap_workers() { :; }
reap_t2() { :; }
resume_interrupted() { :; }
wait_for_usage_reset() { echo "WAITED"; return 0; }
dispatch_ready() { echo "DISPATCH workers=$WORKERS stop=$STOP_EPOCH blocked=$BLOCKED_IDS"; }
BLOCKED_IDS="A.9"; USAGE_HIT=1
run_pool; echo "rc=$?"
""", tmp_path)
    assert out.index("WAITED") < out.index("DISPATCH workers=3 stop=9999999999 blocked=A.9"), out
    assert "rc=0" in out


def test_a_usage_limit_records_the_session_and_keeps_the_worktree(tmp_path: Path) -> None:
    repo, base = _interrupted_worktree(tmp_path)
    out = _bash(_PRELUDE + r"""
cd "$TMP_REPO" || exit 9
pool_path() { echo "$TMP_REPO"; }
run_one_task() { LAST_SESSION_ID="$SID"; return 7; }
pool_provision() { :; }
pool_prepare() { :; }
start_worker 1 P P.1
wait; reap_workers
echo "record=$(cat "$LOOP_STATE_DIR/resume-w1")"
echo "branch=$(git symbolic-ref --short HEAD) half=$(cat half.py) usage=$USAGE_HIT blocked=$BLOCKED_IDS."
""", tmp_path, TMP_REPO=repo.as_posix(), BASE=base, SID=_SESSION)
    assert f"record=P P.1 {_SESSION} {base} 0" in out, out
    assert "branch=loop/P.1 half=x = 1 usage=1 blocked=." in out, out


_RESUME = _PRELUDE + r"""
cd "$TMP_REPO" || exit 9
WORKERS=2
pool_path() { echo "$TMP_REPO"; }
pool_prepare() { echo "PREPARED"; }
run_one_task() { echo "RUN $*"; return 0; }
on_worker_done() { :; }
printf '%s\n' "$RECORD" > "$LOOP_STATE_DIR/resume-w${SLOT:-1}"
resume_interrupted; wait
echo "left=$(ls "$LOOP_STATE_DIR" | grep -c resume-) running=$(in_flight_ids)"
"""


def test_the_interrupted_session_continues_in_its_own_worktree(tmp_path: Path) -> None:
    repo, base = _interrupted_worktree(tmp_path)
    out = _bash(_RESUME, tmp_path, TMP_REPO=repo.as_posix(), RECORD=f"P P.1 {_SESSION} {base} 0",
                ROADMAP_FILE=(repo / "ROADMAP.md").as_posix())
    assert f"RUN P P.1 -w1 {_SESSION} {base}" in out, out
    assert "PREPARED" not in out, "preparing the slot would wipe the half-done work"
    assert "left=0 running=P.1" in out, out


@pytest.mark.parametrize("case", ["ticked", "slot-gone", "branch-moved"])
def test_a_session_that_cannot_be_resumed_is_dropped(tmp_path: Path, case: str) -> None:
    repo, base = _interrupted_worktree(tmp_path)
    if case == "ticked":
        (repo / "ROADMAP.md").write_text("- [x] **P.1** work\n", encoding="utf-8", newline="\n")
    if case == "branch-moved":
        _git(repo, "checkout", "-q", "--detach")
    out = _bash(_RESUME, tmp_path, TMP_REPO=repo.as_posix(), RECORD=f"P P.1 {_SESSION} {base} 0",
                ROADMAP_FILE=(repo / "ROADMAP.md").as_posix(), SLOT="3" if case == "slot-gone" else "1")
    assert "RUN " not in out and "left=0 running=" in out, out


_STACK_RESUME = _RESUME.replace("resume_interrupted; wait\n", r"""
compat_gpu_lock_try() { [ "$GPU" = "free" ]; }
start_t2() { echo "T2 STARTED"; LANDINGS_SINCE_T2=0; }
LANDINGS_SINCE_T2="$LANDED"; RETRY_NOTE="note of another task"
run_one_task() { echo "RUN $* note=[$RETRY_NOTE]"; }
resume_interrupted; echo "resumed=$? gpu=${GPU_TASK:-}"; wait
""")


@pytest.mark.parametrize(("gpu", "landed", "wait_secs", "expected"), [
    ("free", "0", "60", ["resumed=0 gpu=P.1", "note=[]", "left=0 running=P.1"]),
    ("busy", "0", "60", ["resumed=1 gpu=", "left=1 running="]),
    ("free", "2", "60", ["resumed=0 gpu=P.1", "note=[]", "left=0 running=P.1"]),  # DEC-412: no T2 first
    ("busy", "0", "-1", ["resumed=0 gpu=", "left=0 running="]),
])
def test_an_eval_stack_task_resumes_alone_and_never_blocks_the_scheduler(
        tmp_path: Path, gpu: str, landed: str, wait_secs: str, expected: list[str]) -> None:
    """Busy GPU: the record waits for the next poll, up to the lock timeout. Landings never delay it."""
    repo, base = _interrupted_worktree(tmp_path)
    script = _STACK_RESUME.replace("WORKERS=2\n", f"WORKERS=2; GPU_LOCK_WAIT_SECS={wait_secs}\n")
    out = _bash(script, tmp_path, TMP_REPO=repo.as_posix(), RECORD=f"P P.1 {_SESSION} {base} 1",
                ROADMAP_FILE=(repo / "ROADMAP.md").as_posix(), GPU=gpu, LANDED=landed)
    assert all(text in out for text in expected), out
    assert ("RUN " in out) == ("note=[]" in expected), out
    assert "T2 STARTED" not in out, out


def test_nothing_is_dispatched_while_an_interrupted_stack_task_waits(tmp_path: Path) -> None:
    out = _bash(_PRELUDE + r"""
DRY_RUN=1; POOL_POLL_SECS=0; TRIES=0
recover_pool_branches() { :; }
reap_workers() { :; }
reap_t2() { :; }
resume_interrupted() { TRIES=$((TRIES + 1)); echo "TRY $TRIES"; [ "$TRIES" -ge 3 ]; }
dispatch_ready() { echo "DISPATCH after $TRIES"; }
run_pool; echo "rc=$?"
""", tmp_path)
    assert "DISPATCH after 3" in out and "DISPATCH after 1" not in out and "rc=0" in out, out


_SESSION_HARNESS = _PRELUDE + r"""
cd "$TMP_REPO" || exit 9
CALLS=0
run_claude_session() { CALLS=$((CALLS + 1)); echo "CALL ${5:-}"; cp "$SEQ_DIR/call$CALLS.log" "$1"; }
post_session_checks() { return 0; }
run_one_task P P.1 -w1 "$SID" "$BASE"
echo "rc=$? calls=$CALLS half=$(ls half.py 2>/dev/null)"
"""


def test_a_resume_passes_the_saved_session_id(tmp_path: Path) -> None:
    repo, base = _interrupted_worktree(tmp_path)
    (tmp_path / "call1.log").write_text("AUTO_STATUS: TASK_COMPLETE\n", encoding="utf-8")
    out = _bash(_SESSION_HARNESS, tmp_path, TMP_REPO=repo.as_posix(), BASE=base, SID=_SESSION,
                SEQ_DIR=tmp_path.as_posix(), PY_RUN="true")
    assert f"CALL --resume {_SESSION}" in out and "rc=0 calls=1 half=half.py" in out, out


def test_a_lost_session_starts_fresh_on_a_clean_tree(tmp_path: Path) -> None:
    repo, base = _interrupted_worktree(tmp_path)
    (tmp_path / "call1.log").write_text(f"No conversation found with session ID: {_SESSION}\n", encoding="utf-8")
    (tmp_path / "call2.log").write_text("AUTO_STATUS: TASK_COMPLETE\n", encoding="utf-8")
    out = _bash(_SESSION_HARNESS, tmp_path, TMP_REPO=repo.as_posix(), BASE=base, SID=_SESSION,
                SEQ_DIR=tmp_path.as_posix(), PY_RUN="true")
    assert "CALL --session-id " in out, out
    assert "rc=0 calls=2 half=" in out.splitlines(), out


def test_a_dry_run_lands_resumes_and_tags_nothing(tmp_path: Path) -> None:
    """2026-12-06: a dry run landed three recovered branches on the loop branch, with no gate."""
    repo, base = _interrupted_worktree(tmp_path)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "feat: P.1\n\nLoop-Status: TASK_COMPLETE")
    _git(repo, "checkout", "-q", "--detach", base)
    before = _git(repo, "for-each-ref")
    out = _bash(_PRELUDE + r"""
cd "$TMP_REPO" || exit 9
DRY_RUN=1; WORKERS=2
start_worker() { echo "STARTED $*"; }
echo "P P.1 $SID $BASE 0" > "$LOOP_STATE_DIR/resume-w1"
recover_pool_branches; resume_interrupted; write_night_tag
echo "queue=${#LAND_QUEUE[@]} done=$DRY_DONE records=$(ls "$LOOP_STATE_DIR" | grep -c resume-)"
""", tmp_path, TMP_REPO=repo.as_posix(), BASE=base, SID=_SESSION,
                ROADMAP_FILE=(repo / "ROADMAP.md").as_posix())
    assert "queue=0 done=P.1 records=1" in out and "STARTED" not in out, out
    assert _git(repo, "for-each-ref") == before
