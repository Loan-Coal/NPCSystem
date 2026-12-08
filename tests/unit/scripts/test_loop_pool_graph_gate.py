"""
Module: test_loop_pool_graph_gate
Layer: test (unit)
Purpose: Pin the two landing-path additions in scripts/loop_pool.sh: the T1 gate runs the
    integration files matching a changed graph module against the eval stack's Neo4j (red when
    one fails, "not run" and flagged when it cannot run, a known baseline failure never red),
    and land_next saves the ledger edits the integrator dropped (`DROPPED:` line) as a patch.
Does NOT: need Docker, Neo4j or a real pytest run: `python` is a stub that replays a canned
    pytest output, and the integrator is a stub that prints the lines under test.
Dependencies: scripts/expand_loop.sh (sourced, its `main` guarded), Git Bash, git.
Used by: pytest (make test / make check)
"""

from __future__ import annotations

import os
import re
import socket
import subprocess
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
_GIT_BASH = Path("C:/Program Files/Git/bin/bash.exe")

pytestmark = pytest.mark.skipif(
    not _GIT_BASH.exists(), reason="Git Bash required to source the loop script"
)

_SECRET = "s3cret-pw-do-not-log"
_QUEST_CHANGE = {"src/npc_engine/graph/quest/quest_queries.py": "RETURN 2\n"}
_BASELINE_NODE = "tests/integration/test_faction_gossip_integration.py::test_hostile_pairs_rank_lower_than_neutral_pairs"
_QUEST_NODE = "tests/integration/test_quest_repository_integration.py::test_reward_is_granted"

_BASE_FILES = {
    "src/npc_engine/graph/quest/quest_queries.py": "RETURN 1\n",
    "src/npc_engine/graph/location/location_writer.py": "x = 1\n",
    "src/npc_engine/engines/quest_engine.py": "x = 1\n",
    "src/a.py": "x = 1\n",
    "planning/ROADMAP.md": "- [ ] **P.1** work\n",
    "planning/ISSUES.md": "# Issues\n",
    "tests/integration/test_quest_repository_integration.py": "",
    "tests/integration/test_quest_generation_repository_integration.py": "",
    "tests/integration/test_faction_gossip_integration.py": "",
}

# What `python -m pytest` is replaced by inside the integrator worktree: it shows what the gate
# gave it (arguments, working directory, the Neo4j variables) and replays a canned output.
# The password is only compared, never printed.
_FAKE_PYTHON = f"""#!/usr/bin/env bash
echo "FAKE_PYTEST args: $*"
echo "uri=$NEO4J_URI user=$NEO4J_USER base=$EVAL_BASE_URL evalneo=$EVAL_NEO4J_URI cwd=$(basename "$PWD")"
[ "$NEO4J_PASSWORD" = "{_SECRET}" ] && echo "password=matches-env-file"
cat "$FAKE_OUT"
exit "$FAKE_RC"
"""

# Stands in for `python` as PY_RUN: the integrator call prints the canned lines, the gate's own
# helper script runs for real.
_FAKE_PY_RUN = """#!/usr/bin/env bash
case "$1" in
  *loop_integrate.py)
    echo "LANDED=$LANDED_SHA"
    [ -n "$DROPPED_LINE" ] && echo "$DROPPED_LINE" >&2
    exit 0 ;;
  *) exec "$REAL_PY" "$@" ;;
esac
"""

_HARNESS = r"""
source scripts/expand_loop.sh
cd "$TMP_REPO" || exit 9
INT_WT="$TMP_INT"; DRY_RUN=0; T1_TIMEOUT_SECS=60; MAX_LAND_ATTEMPTS=3
flag_for_human() { echo "FLAG: $1 | $2"; }
log() { echo "LOG: $*"; }
after_landing() { :; }
int_make() { return 0; }
compat_run_timeout() { local logf="$2"; shift 2; "$@" > "$logf" 2>&1; }
if [ "$STUB_GATE" = "1" ]; then gate_t1() { return 0; }; fi
[ -n "$STACK_TASK" ] && GPU_TASK="$STACK_TASK"
[ -n "$T2_RUNNING" ] && T2_PID="$T2_RUNNING"
LOGF="$LOOP_LOG_DIR/t1.log"
"""

_GATE = _HARNESS + 'gate_t1 P.1 "$LOGF"; echo "rc=$?"\n'
_LAND = _HARNESS + r"""
LOOP_TIP="$(git rev-parse HEAD)"
LANDED_SHA="$(git -C "$TMP_INT" rev-parse HEAD)"; export LANDED_SHA
LAND_QUEUE=("P.1 $LANDED_SHA")
land_next; echo "rc=$? tasks=$TASKS_DONE moved=$([ "$(git rev-parse HEAD)" = "$LANDED_SHA" ] && echo 1 || echo 0)"
echo "why=${RETRY_WHY[P.1]:-}"
echo "reason_blocked=$BLOCKED_IDS"
"""


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


def _write(root: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8", newline="\n")


def _fixture(tmp_path: Path, changed: dict[str, str]) -> tuple[Path, Path]:
    """A repo at the loop tip B, and the integrator worktree at B + a commit changing `changed`."""
    repo, wt = tmp_path / "repo", tmp_path / "int"
    _git(tmp_path, "init", "-q", "-b", "night", str(repo))
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "t")
    _write(repo, _BASE_FILES)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    _git(repo, "checkout", "-q", "-b", "loop/P.1")
    _write(repo, changed)
    _git(repo, "commit", "-q", "-am", "feat: P.1\n\nLoop-Task: P.1\nLoop-Status: TASK_COMPLETE")
    sha = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "-q", "night")
    _git(repo, "worktree", "add", "-q", "--detach", str(wt), sha)
    _write(wt, {".env": f"NEO4J_USER=neo4j-test\nNEO4J_PASSWORD=\"{_SECRET}\"\n"})
    fake = wt / ".venv" / "bin" / "python"
    fake.parent.mkdir(parents=True)
    fake.write_text(_FAKE_PYTHON, encoding="utf-8", newline="\n")
    return repo, wt


def _msys(path: Path) -> str:
    """C:/x/y as /c/x/y: the loop's own paths are POSIX style, and PATH entries are split on ':'."""
    posix = path.as_posix()
    return f"/{posix[0].lower()}{posix[2:]}" if posix[1:3] == ":/" else posix


def _closed_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _run(tmp_path: Path, script: str, changed: dict[str, str], **extra: str) -> tuple[str, Path]:
    repo, wt = _fixture(tmp_path, changed)
    logs, state = tmp_path / "logs", tmp_path / "state"
    logs.mkdir(), state.mkdir()
    fake_out = tmp_path / "pytest.out"
    fake_out.write_text(extra.pop("pytest_out", "3 passed in 1.00s\n"), encoding="utf-8", newline="\n")
    py_run = tmp_path / "py_run"
    py_run.write_text(_FAKE_PY_RUN, encoding="utf-8", newline="\n")
    env = {
        **os.environ,
        "TMP_REPO": _msys(repo), "TMP_INT": _msys(wt), "LOOP_LOG_DIR": logs.as_posix(),
        "LOOP_STATE_DIR": state.as_posix(), "ROADMAP_FILE": (repo / "planning" / "ROADMAP.md").as_posix(),
        "PY_RUN": py_run.as_posix(), "REAL_PY": Path(sys.executable).as_posix(),
        "FAKE_OUT": fake_out.as_posix(), "FAKE_RC": extra.pop("pytest_rc", "0"),
        "STUB_GATE": "0", "STACK_TASK": "", "T2_RUNNING": "", "DROPPED_LINE": "",
        **extra,
    }
    done = subprocess.run([str(_GIT_BASH), "-c", script], cwd=_REPO_ROOT, env=env,
                          capture_output=True, text=True, timeout=180, check=False)
    return done.stdout + done.stderr, logs


def _listening(port_holder: list[socket.socket]) -> str:
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port_holder.append(listener)
    return f"bolt://127.0.0.1:{listener.getsockname()[1]}"


@pytest.fixture
def neo4j_uri() -> str:
    """A bolt address something is listening on (the stub of the eval stack's Neo4j)."""
    held: list[socket.socket] = []
    yield _listening(held)
    held[0].close()


def _flags(out: str) -> list[str]:
    return [line for line in out.splitlines() if line.startswith("FLAG: ")]


def test_a_graph_change_runs_its_integration_files_on_the_eval_neo4j_only(tmp_path: Path, neo4j_uri: str) -> None:
    out, logs = _run(tmp_path, _GATE, _QUEST_CHANGE, T1_EVAL_NEO4J_URI=neo4j_uri)
    assert "rc=0" in out, out
    command, environment, password = (logs / "t1.log.int").read_text(encoding="utf-8").splitlines()[:3]
    assert [arg for arg in command.split() if arg.endswith(".py")] == [
        "tests/integration/test_quest_generation_repository_integration.py",
        "tests/integration/test_quest_repository_integration.py",
    ]
    # The app stays out of reach (ISSUE-410): only Neo4j becomes reachable.
    assert environment.split() == [
        f"uri={neo4j_uri}", "user=neo4j-test", "base=http://127.0.0.1:9", "evalneo=bolt://127.0.0.1:9", "cwd=int",
    ]
    assert password == "password=matches-env-file"
    assert _flags(out) == []


def test_the_password_never_reaches_a_log_or_the_driver_output(tmp_path: Path, neo4j_uri: str) -> None:
    out, logs = _run(tmp_path, _GATE, _QUEST_CHANGE, T1_EVAL_NEO4J_URI=neo4j_uri)
    assert _SECRET not in out
    assert all(_SECRET not in p.read_text(encoding="utf-8") for p in logs.iterdir())


def test_no_graph_change_means_no_extra_work(tmp_path: Path, neo4j_uri: str) -> None:
    out, logs = _run(tmp_path, _GATE, {"src/npc_engine/engines/quest_engine.py": "x = 2\n"}, T1_EVAL_NEO4J_URI=neo4j_uri)
    assert "rc=0" in out and _flags(out) == []
    assert not (logs / "t1.log.int").exists()


def test_a_graph_change_no_test_matches_means_no_extra_work(tmp_path: Path, neo4j_uri: str) -> None:
    changed = {"src/npc_engine/graph/location/location_writer.py": "x = 2\n"}
    out, logs = _run(tmp_path, _GATE, changed, T1_EVAL_NEO4J_URI=neo4j_uri)
    assert "rc=0" in out and _flags(out) == []
    assert not (logs / "t1.log.int").exists()


def test_a_failing_integration_test_is_red_with_its_name_in_the_retry_reason(tmp_path: Path, neo4j_uri: str) -> None:
    pytest_out = f"E   assert 1 == 2\nFAILED {_QUEST_NODE} - assert 1 == 2\n1 failed, 2 passed in 3.00s\n"
    out, _logs = _run(tmp_path, _LAND, _QUEST_CHANGE, T1_EVAL_NEO4J_URI=neo4j_uri, pytest_out=pytest_out, pytest_rc="1")
    assert "moved=0" in out, out
    reason = re.search(r"requeue P\.1 on the new tip \((.*)\)", out)
    assert reason and _QUEST_NODE in reason.group(1), out
    why = out.split("why=", 1)[1]
    assert f"FAILED {_QUEST_NODE}" in why and "E   assert 1 == 2" in why


def test_a_red_run_keeps_the_unit_log_and_joins_the_failure_through_the_test_log(tmp_path: Path, neo4j_uri: str) -> None:
    pytest_out = f"FAILED {_QUEST_NODE} - boom\n1 failed in 1.00s\n"
    out, logs = _run(tmp_path, _GATE, _QUEST_CHANGE, T1_EVAL_NEO4J_URI=neo4j_uri, pytest_out=pytest_out, pytest_rc="1")
    assert "rc=1" in out, out
    assert f"FAILED {_QUEST_NODE}" in (logs / "t1.log.test").read_text(encoding="utf-8")


def test_the_flaky_rerun_is_never_used_for_graph_integration_failures(tmp_path: Path, neo4j_uri: str) -> None:
    # rerun_failed_tests has no Neo4j: a failed integration test would skip there and count as passing.
    out, _ = _run(tmp_path, _GATE + 'echo "reran=$(ls "$LOOP_LOG_DIR" | grep -c rerun)"\n', _QUEST_CHANGE,
                  T1_EVAL_NEO4J_URI=neo4j_uri, pytest_out=f"FAILED {_QUEST_NODE} - boom\n1 failed in 1s\n", pytest_rc="1")
    assert "rc=1" in out and "reran=0" in out, out


def test_a_known_baseline_failure_is_not_red(tmp_path: Path, neo4j_uri: str) -> None:
    pytest_out = f"FAILED {_BASELINE_NODE} - known\n1 failed, 2 passed in 3.00s\n"
    out, _ = _run(tmp_path, _GATE, _QUEST_CHANGE, T1_EVAL_NEO4J_URI=neo4j_uri, pytest_out=pytest_out, pytest_rc="1")
    assert "rc=0" in out and _flags(out) == [], out


def test_a_run_where_every_test_skipped_is_not_red_but_is_flagged(tmp_path: Path, neo4j_uri: str) -> None:
    out, _ = _run(tmp_path, _GATE, _QUEST_CHANGE, T1_EVAL_NEO4J_URI=neo4j_uri, pytest_out="3 skipped in 0.10s\n")
    assert "rc=0" in out, out
    assert any("graph integration tests not run" in line and "P.1" in line for line in _flags(out)), out
    assert "LOG: T1: graph integration tests not run" in out


def test_an_unreachable_eval_neo4j_is_not_red_but_is_flagged_and_nothing_runs(tmp_path: Path) -> None:
    out, logs = _run(tmp_path, _GATE, _QUEST_CHANGE, T1_EVAL_NEO4J_URI=f"bolt://127.0.0.1:{_closed_port()}")
    assert "rc=0" in out, out
    assert any("graph integration tests not run" in line for line in _flags(out)), out
    assert not (logs / "t1.log.int").exists()


@pytest.mark.parametrize(("stack_task", "t2_running"), [("T9.9", ""), ("", "4242")])
def test_a_stack_in_use_by_a_worker_or_the_slow_gate_means_not_run(
    tmp_path: Path, neo4j_uri: str, stack_task: str, t2_running: str
) -> None:
    out, logs = _run(tmp_path, _GATE, _QUEST_CHANGE, T1_EVAL_NEO4J_URI=neo4j_uri,
                     STACK_TASK=stack_task, T2_RUNNING=t2_running)
    assert "rc=0" in out, out
    assert any("graph integration tests not run" in line and "in use" in line for line in _flags(out)), out
    assert not (logs / "t1.log.int").exists()


def test_a_red_unit_gate_skips_the_graph_run(tmp_path: Path, neo4j_uri: str) -> None:
    script = _GATE.replace("int_make() { return 0; }", "int_make() { return 1; }")
    out, logs = _run(tmp_path, script, _QUEST_CHANGE, T1_EVAL_NEO4J_URI=neo4j_uri)
    assert "rc=1" in out and not (logs / "t1.log.int").exists()


def test_the_default_neo4j_address_is_the_one_the_makefile_gives_the_eval_stack() -> None:
    makefile = (_REPO_ROOT / "Makefile").read_text(encoding="utf-8")
    make_uri = re.search(r"^EVAL_NEO4J_URI \?= (\S+)", makefile, re.MULTILINE)
    done = subprocess.run([str(_GIT_BASH), "-c", 'source scripts/expand_loop.sh; echo "$T1_EVAL_NEO4J_URI"'],
                          cwd=_REPO_ROOT, capture_output=True, text=True, timeout=60, check=True,
                          env={k: v for k, v in os.environ.items() if k != "T1_EVAL_NEO4J_URI"})
    assert make_uri and done.stdout.strip().splitlines()[-1] == make_uri.group(1)


# --- the integrator's DROPPED line ---------------------------------------------------------

_LEDGER_CHANGE = {
    "planning/ROADMAP.md": "- [x] **P.1** work\n- [ ] **P.2** a task the worker invented\n",
    "planning/ISSUES.md": "# Issues\n- ISSUE-9 found by the worker\n",
    "src/a.py": "x = 2\n",
}


def test_dropped_ledger_edits_are_saved_as_a_patch_and_flagged(tmp_path: Path) -> None:
    out, logs = _run(tmp_path, _LAND, _LEDGER_CHANGE, STUB_GATE="1",
                     DROPPED_LINE="DROPPED: planning/ROADMAP.md, planning/ISSUES.md")
    assert "moved=1" in out, out
    patches = list(logs.glob("dropped-P.1-*.patch"))
    assert len(patches) == 1, out
    patch = patches[0].read_text(encoding="utf-8")
    assert "a task the worker invented" in patch and "ISSUE-9 found by the worker" in patch
    assert "src/a.py" not in patch
    flags = [line for line in _flags(out) if "dropped" in line.lower()]
    assert len(flags) == 1 and "planning/ROADMAP.md" in flags[0] and "planning/ISSUES.md" in flags[0], out
    assert patches[0].name in out.split("FLAG: dropped", 1)[1]
    assert any(line.startswith("LOG: ") and "planning/ROADMAP.md" in line for line in out.splitlines())


def test_a_landing_without_a_dropped_line_saves_and_flags_nothing(tmp_path: Path) -> None:
    out, logs = _run(tmp_path, _LAND, _LEDGER_CHANGE, STUB_GATE="1")
    assert "moved=1" in out, out
    assert list(logs.glob("dropped-*")) == [] and _flags(out) == []


def test_only_the_dropped_paths_are_in_the_patch(tmp_path: Path) -> None:
    out, logs = _run(tmp_path, _LAND, _LEDGER_CHANGE, STUB_GATE="1", DROPPED_LINE="DROPPED: planning/ISSUES.md")
    patch = next(logs.glob("dropped-P.1-*.patch")).read_text(encoding="utf-8")
    assert "ISSUE-9" in patch and "planning/ROADMAP.md" not in patch, out
