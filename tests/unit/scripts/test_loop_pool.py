"""
Module: test_loop_pool
Layer: test (unit)
Purpose: Pin the parallel loop's dispatch order (DEC-372) by running scripts/loop_pool.sh's
    run_pool in --dry-run over a fixture roadmap: deps respected, independent tasks side by
    side, an exclusive task alone, a blocked task's dependents never started.
Does NOT: launch claude, create worktrees, land anything, or touch the real roadmap.
Dependencies: scripts/expand_loop.sh (sourced, its `main` guarded), Git Bash.
Used by: pytest (make test / make check)
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
_GIT_BASH = Path("C:/Program Files/Git/bin/bash.exe")

pytestmark = pytest.mark.skipif(
    not _GIT_BASH.exists(), reason="Git Bash required to source the loop script"
)

ROADMAP = (
    "<!-- LOOP:QUEUE start -->\n"
    "### Phase A\n"
    "- [ ] **A.1** first\n"
    "Files: `src/one.py`.\n"
    "Deps: none\n"
    "- [ ] **A.2** independent of A.1\n"
    "Files: `src/two.py`.\n"
    "Deps: none\n"
    "- [ ] **A.3** needs A.1\n"
    "Files: `src/three.py`.\n"
    "Deps: A.1\n"
    "### Phase B\n"
    "- [ ] **B.1** edits a ledger, so it runs alone\n"
    "Files: `planning/DECISIONS.md`.\n"
    "Deps: none\n"
    "<!-- LOOP:QUEUE end -->\n"
)

# run_one_task runs inside each background worker; the stub blocks the task named in
# $BLOCK_TASK and "completes" every other one. Session guards are stubbed: nothing real runs.
_HARNESS = r"""
source scripts/expand_loop.sh
DRY_RUN=1; WORKERS=2; POOL_POLL_SECS=0
SESSION_LOG="$LOOP_LOG_DIR/session.log"
flag_for_human() { echo "FLAG: $1"; }
log() { echo "LOG: $*"; }
owner_run_gate() { return 0; }
run_one_task() { [ "$2" = "$BLOCK_TASK" ] && return 5; return 0; }
recover_pool_branches() { :; }
run_pool
echo "rc=$?"
"""


def _run(tmp_path: Path, block: str = "") -> list[str]:
    roadmap = tmp_path / "ROADMAP.md"
    roadmap.write_text(ROADMAP, encoding="utf-8", newline="\n")
    (tmp_path / "logs").mkdir()
    (tmp_path / "state").mkdir()
    env = {
        **os.environ,
        "ROADMAP_FILE": roadmap.as_posix(),
        "LOOP_LOG_DIR": (tmp_path / "logs").as_posix(),
        "LOOP_STATE_DIR": (tmp_path / "state").as_posix(),
        "PY_RUN": Path(sys.executable).as_posix(),
        "BLOCK_TASK": block,
    }
    done = subprocess.run(
        [str(_GIT_BASH), "-c", _HARNESS], cwd=_REPO_ROOT, env=env,
        capture_output=True, text=True, timeout=120, check=False,
    )
    assert "rc=0" in done.stdout, f"pool did not finish: {done.stdout!r} {done.stderr!r}"
    return done.stdout.splitlines()


def _events(lines: list[str]) -> list[tuple[str, str]]:
    """('start'|'done', task) in log order."""
    events: list[tuple[str, str]] = []
    for line in lines:
        if "LOG: dispatched " in line:
            events.append(("start", line.split("dispatched ")[1].split()[0]))
        elif "would land now" in line:
            events.append(("done", line.split("dry run: ")[1].split()[0]))
    return events


def test_independent_tasks_start_together_and_deps_wait(tmp_path: Path) -> None:
    events = _events(_run(tmp_path))
    assert events[:2] == [("start", "A.1"), ("start", "A.2")]
    assert events.index(("done", "A.1")) < events.index(("start", "A.3"))
    assert {task for kind, task in events if kind == "done"} == {"A.1", "A.2", "A.3", "B.1"}


def test_an_exclusive_task_runs_with_nothing_beside_it(tmp_path: Path) -> None:
    events = _events(_run(tmp_path))
    start, done = events.index(("start", "B.1")), events.index(("done", "B.1"))
    running = {t for kind, t in events[:start] if kind == "start"} - {t for kind, t in events[:start] if kind == "done"}
    assert running == set()
    assert all(kind == "done" or task == "B.1" for kind, task in events[start:done + 1])


def test_a_blocked_task_holds_back_only_its_dependents(tmp_path: Path) -> None:
    lines = _run(tmp_path, block="A.1")
    events = _events(lines)
    started = {task for kind, task in events if kind == "start"}
    assert "A.3" not in started
    assert {"A.2", "B.1"} <= {task for kind, task in events if kind == "done"}
    assert any("FLAG: task A.1 blocked" in line for line in lines)


_LAND_HARNESS = r"""
source scripts/expand_loop.sh
cd "$TMP_REPO" || exit 9
INT_WT="$TMP_INT"
gate_t1() { return 0; }
flag_for_human() { echo "FLAG: $1"; }
log() { echo "LOG: $*"; }
run_soft_review() { :; }
LOOP_TIP="$(git rev-parse HEAD)"
LAND_QUEUE=("P.1 $WORKER_SHA")
land_next
echo "rc=$? tasks=$TASKS_DONE"
echo "subject=$(git log -1 --format=%s)"
echo "dirty=$(git status --porcelain | wc -l)"
echo "branch=$(git branch --list 'loop/P.1' | wc -l)"
"""


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


def test_a_finished_worker_lands_as_one_ticked_commit_on_the_loop_branch(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "planning" / "archive").mkdir(parents=True)
    (repo / "src").mkdir()
    (repo / "planning" / "ROADMAP.md").write_text(
        "<!-- LOOP:QUEUE start -->\n### Phase P\n- [ ] **P.1** work\nFiles: `src/a.py`.\nDeps: none\n"
        "<!-- LOOP:QUEUE end -->\n", encoding="utf-8", newline="\n")
    (repo / "planning" / "ISSUES.md").write_text("# Issues\n", encoding="utf-8", newline="\n")
    (repo / "planning" / "archive" / "ISSUES_RESOLVED.md").write_text("# R\n", encoding="utf-8", newline="\n")
    (repo / "src" / "a.py").write_text("x = 1\n", encoding="utf-8", newline="\n")
    _git(repo.parent, "init", "-q", "-b", "night", str(repo))
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "t")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    _git(repo, "checkout", "-q", "-b", "loop/P.1")
    (repo / "src" / "a.py").write_text("x = 2\n", encoding="utf-8", newline="\n")
    _git(repo, "commit", "-q", "-am", "feat: P.1\n\nLoop-Task: P.1\nLoop-Status: TASK_COMPLETE")
    sha = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "-q", "night")
    _git(repo, "worktree", "add", "-q", "--detach", str(tmp_path / "int"), "HEAD")
    for sub in ("logs", "state"):
        (tmp_path / sub).mkdir()
    env = {
        **os.environ,
        "TMP_REPO": repo.as_posix(), "TMP_INT": (tmp_path / "int").as_posix(), "WORKER_SHA": sha,
        "ROADMAP_FILE": (repo / "planning" / "ROADMAP.md").as_posix(),
        "LOOP_LOG_DIR": (tmp_path / "logs").as_posix(), "LOOP_STATE_DIR": (tmp_path / "state").as_posix(),
        "PY_RUN": Path(sys.executable).as_posix(),
    }
    done = subprocess.run([str(_GIT_BASH), "-c", _LAND_HARNESS], cwd=_REPO_ROOT, env=env,
                          capture_output=True, text=True, timeout=120, check=False)
    out = done.stdout
    assert "rc=0 tasks=1" in out, f"{out!r} {done.stderr!r}"
    assert "subject=feat: P.1" in out and "dirty=0" in out and "branch=0" in out
    assert _git(repo, "rev-list", "--count", "HEAD") == "2"
    assert "- [x] **P.1**" in _git(repo, "show", "HEAD:planning/ROADMAP.md")
    assert _git(repo, "show", "HEAD:src/a.py") == "x = 2"


def _bash(script: str, env_extra: dict[str, str], tmp_path: Path) -> str:
    for sub in ("logs", "state"):
        (tmp_path / sub).mkdir(exist_ok=True)
    env = {
        **os.environ, **env_extra,
        "LOOP_LOG_DIR": (tmp_path / "logs").as_posix(), "LOOP_STATE_DIR": (tmp_path / "state").as_posix(),
        "PY_RUN": Path(sys.executable).as_posix(),
    }
    done = subprocess.run([str(_GIT_BASH), "-c", script], cwd=_REPO_ROOT, env=env,
                          capture_output=True, text=True, timeout=120, check=False)
    return done.stdout + done.stderr


def test_the_t1_gate_cannot_reach_the_eval_stack(tmp_path: Path) -> None:
    # ISSUE-410: a worker left the eval stack reset and unseeded, and every later T1 failed on it.
    (tmp_path / "int").mkdir()
    (tmp_path / "int" / "Makefile").write_text(
        "show:\n\t@echo base=$$EVAL_BASE_URL neo=$$EVAL_NEO4J_URI\n", encoding="utf-8", newline="\n")
    script = (
        "source scripts/expand_loop.sh\n"
        'INT_WT="$TMP_INT"\n'
        'compat_run_timeout() { shift 2; "$@"; }\n'
        "EVAL_BASE_URL=http://localhost:8001 EVAL_NEO4J_URI=bolt://localhost:7688 int_make 60 x show\n"
    )
    out = _bash(script, {"TMP_INT": (tmp_path / "int").as_posix()}, tmp_path)
    assert "base=http://127.0.0.1:9 neo=bolt://127.0.0.1:9" in out, out


def _finished_worker_repo(tmp_path: Path) -> tuple[Path, str, str]:
    repo = tmp_path / "w1"
    _git(tmp_path, "init", "-q", "-b", "night", str(repo))
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "t")
    (repo / "a.txt").write_text("1\n", encoding="utf-8", newline="\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "a.txt").write_text("2\n", encoding="utf-8", newline="\n")
    _git(repo, "commit", "-q", "-am", "feat: P.1\n\nLoop-Task: P.1\nLoop-Status: TASK_COMPLETE")
    return repo, base, _git(repo, "rev-parse", "HEAD")


_DONE_HARNESS = r"""
source scripts/expand_loop.sh
cd "$TMP_REPO" || exit 9
DRY_RUN=0
pool_path() { echo "$TMP_REPO"; }
flag_for_human() { echo "FLAG: $1"; }
log() { echo "LOG: $*"; }
stash0="$(git stash list | wc -l)"
[ "$TOUCH_STASH" = "1" ] && { echo x > b.txt; git stash push -q -u -m other-worker; }
on_worker_done 1 P.1 "$BASE" 0 "$stash0"
echo "queued=${#LAND_QUEUE[@]}"
"""


@pytest.mark.parametrize(("touch", "queued", "blocked"), [("0", 1, False), ("1", 0, True)])
def test_a_worker_is_blocked_when_the_shared_stash_moved(
    tmp_path: Path, touch: str, queued: int, blocked: bool
) -> None:
    # ISSUE-409: the stash is one ref for every worktree; a pop carried T35.5's files into T37.1.
    repo, base, _sha = _finished_worker_repo(tmp_path)
    _git(repo, "checkout", "-q", "-b", "loop/P.1")
    out = _bash(_DONE_HARNESS, {"TMP_REPO": repo.as_posix(), "BASE": base, "TOUCH_STASH": touch}, tmp_path)
    assert f"queued={queued}" in out, out
    assert ("FLAG: task P.1 blocked" in out) is blocked, out


def test_the_slow_gate_reseeds_the_eval_stack_before_integration_tests(tmp_path: Path) -> None:
    repo, _base, sha = _finished_worker_repo(tmp_path)
    script = (
        "source scripts/expand_loop.sh\n"
        'INT_WT="$TMP_REPO"; LOOP_TIP="$SHA"; DRY_RUN=0\n'
        'log() { :; }\n'
        'compat_run_timeout() { echo "RAN: $*"; }\n'
        "start_t2; wait\n"
    )
    out = _bash(script, {"TMP_REPO": repo.as_posix(), "SHA": sha}, tmp_path)
    ran = next(line for line in out.splitlines() if line.startswith("RAN: "))
    assert "make --no-print-directory test-integration-fresh" in ran, ran


@pytest.mark.parametrize(
    ("gate_log", "gate_rc", "frozen", "flag"),
    [
        ("all good", 0, 0, None),
        ("1 failed", 2, 1, "FLAG: slow gate (T2) red"),
        ("test-integration-fresh: FAIL - no integration test ran", 2, 1, "FLAG: slow gate (T2) could not run"),
        ("check-integration-baseline: FAIL - only 11 test(s) executed", 2, 1, "FLAG: slow gate (T2) could not run"),
    ],
)
def test_a_slow_gate_that_could_not_run_freezes_landings_and_says_why(
    tmp_path: Path, gate_log: str, gate_rc: int, frozen: int, flag: str | None
) -> None:
    """DEC-387: skipped integration tests are not GREEN, and no commit is accused of them."""
    repo, _base, sha = _finished_worker_repo(tmp_path)
    script = (
        "source scripts/expand_loop.sh\n"
        'cd "$TMP_REPO"\n'
        'log() { echo "LOG: $*"; }\n'
        'flag_for_human() { echo "FLAG: $1"; }\n'
        'push_verified() { echo "PUSHED"; }\n'
        'T2_SHA="$SHA"; LAST_GREEN_T2="$SHA"; T2_LOG="$TMP_REPO/t2.log"; FROZEN=0\n'
        'echo "$GATE_LOG" > "$T2_LOG"\n'
        '(exit "$GATE_RC") & T2_PID=$!\n'
        'while kill -0 "$T2_PID" 2>/dev/null; do sleep 0.1; done\n'
        'reap_t2; echo "frozen=$FROZEN"\n'
    )
    env = {"TMP_REPO": repo.as_posix(), "SHA": sha, "GATE_LOG": gate_log, "GATE_RC": str(gate_rc)}
    out = _bash(script, env, tmp_path)
    assert f"frozen={frozen}" in out, out
    assert (flag in out and "PUSHED" not in out) if flag else ("PUSHED" in out), out


def test_the_fresh_integration_target_fails_when_the_stack_cannot_be_built() -> None:
    """DEC-387: no fallback that skips the suite, and the suite runs on the eval Neo4j."""
    makefile = (Path(__file__).resolve().parents[3] / "Makefile").read_text(encoding="utf-8")
    recipe = makefile.split("\ntest-integration-fresh:", 1)[1].split("\n\n", 1)[0]
    assert "exit 1" in recipe
    assert "NEO4J_URI=$(EVAL_NEO4J_URI)" in recipe
    assert "check_integration_baseline.py" in recipe
    assert "127.0.0.1:9" not in recipe


def test_the_leak_guard_skips_the_owners_lab_but_not_the_primary_checkout() -> None:
    """DEC-388: the owner works in the LLM lab while the loop runs; a leak into the primary still halts."""
    sys.path.insert(0, str(_REPO_ROOT / "scripts"))
    from worktree_guard import is_ignored

    harness = "source scripts/expand_loop.sh; POOL_PARENT=C:/repo; guard_ignore_args"
    env = {key: value for key, value in os.environ.items() if key != "GUARD_IGNORE_NAMES"}
    done = subprocess.run(
        [str(_GIT_BASH), "-c", harness], cwd=_REPO_ROOT, env=env,
        capture_output=True, text=True, timeout=60, check=True,
    )
    prefixes = tuple(token for token in done.stdout.split() if token != "--ignore")
    assert is_ignored("C:/repo/NPCSystem-llm-lab", prefixes)
    assert not is_ignored("C:/repo/NPCSystem", prefixes)
