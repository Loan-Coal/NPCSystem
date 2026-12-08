"""Tests for the parallel loop's integrator (DEC-372).

A worker commits its code on its own branch and never touches the ledgers. The integrator
replays that commit onto the loop branch's tip and adds the notekeeping (the tick, ISSUE
ids for the worker's inbox) in the SAME commit, so one task is still one commit and the
commit is still the transaction. Each test guards one way that could go wrong.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))

import loop_integrate  # noqa: E402

ROADMAP = (
    "# Roadmap\n"
    "<!-- LOOP:QUEUE start -->\n"
    "### Phase P\n"
    "- [ ] **P.1** do the thing\n"
    "Files: `src/a.py`.\n"
    "Deps: none\n"
    "LOC: about +1.\n"
    "- [ ] **P.2** do another thing\n"
    "Files: `src/a.py`.\n"
    "Deps: none\n"
    "<!-- LOOP:QUEUE end -->\n"
)
ISSUES = "# Issues\n\n## ISSUE-7: an old one\n**Found:** 2026-01-01\n"
RESOLVED = "# Resolved\n\n## [FIXED] ISSUE-9: a fixed one\n"
INBOX = (
    "# Inbox: P.1\n\n"
    "## Issue: the widget leaks\n"
    "**Severity:** P2 (annoying)\n"
    "**Where:** src/b.py:3\n"
    "**Description:** It leaks.\n"
    "**Why deferred:** Not this task.\n"
    "**To fix:** Close it.\n"
)


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    ).stdout.strip()


def _write(repo: Path, rel: str, text: str) -> None:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "integration")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    _write(root, "planning/ROADMAP.md", ROADMAP)
    _write(root, "planning/ISSUES.md", ISSUES)
    _write(root, "planning/archive/ISSUES_RESOLVED.md", RESOLVED)
    _write(root, "src/a.py", "x = 1\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    return root


def _worker_commit(repo: Path, task: str, files: dict[str, str]) -> str:
    """Commit ``files`` on a fresh ``loop/<task>`` branch off ``integration``; return its sha."""
    _git(repo, "checkout", "-q", "-B", f"loop/{task}", "integration")
    for rel, text in files.items():
        _write(repo, rel, text)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", f"feat: {task} work\n\nLoop-Task: {task}\nLoop-Status: TASK_COMPLETE")
    sha = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "-q", "--detach", "integration")
    return sha


def _land(repo: Path, task: str, commit: str) -> int:
    onto = _git(repo, "rev-parse", "integration")
    return loop_integrate.main(
        ["land", "--worktree", str(repo), "--task", task, "--commit", commit, "--onto", onto, "--date", "2026-12-02"]
    )


def test_landing_is_one_commit_with_code_tick_and_issue(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    sha = _worker_commit(repo, "P.1", {"src/a.py": "x = 2\n", "planning/inbox/P.1.md": INBOX})
    base = _git(repo, "rev-parse", "integration")
    assert _land(repo, "P.1", sha) == 0
    landed = capsys.readouterr().out.strip().split("LANDED=")[1]
    assert _git(repo, "rev-parse", f"{landed}~1") == base
    assert _git(repo, "show", f"{landed}:src/a.py") == "x = 2"
    roadmap = _git(repo, "show", f"{landed}:planning/ROADMAP.md")
    assert "- [x] **P.1**" in roadmap and "- [ ] **P.2**" in roadmap
    issues = _git(repo, "show", f"{landed}:planning/ISSUES.md")
    assert "## ISSUE-10: the widget leaks" in issues
    assert "**Found:** 2026-12-02, during P.1" in issues
    assert "planning/inbox/P.1.md" not in _git(repo, "ls-tree", "-r", "--name-only", landed)
    assert "Loop-Task: P.1" in _git(repo, "log", "-1", "--format=%B", landed)


def test_landing_never_moves_the_loop_branch(repo: Path) -> None:
    before = _git(repo, "rev-parse", "integration")
    sha = _worker_commit(repo, "P.1", {"src/a.py": "x = 2\n"})
    assert _land(repo, "P.1", sha) == 0
    assert _git(repo, "rev-parse", "integration") == before


def test_conflict_exits_for_requeue_and_leaves_a_clean_tree(repo: Path) -> None:
    sha = _worker_commit(repo, "P.2", {"src/a.py": "x = 3\n"})
    _git(repo, "checkout", "-q", "integration")
    _write(repo, "src/a.py", "x = 99\n")
    _git(repo, "commit", "-q", "-am", "someone else landed first")
    _git(repo, "checkout", "-q", "--detach")
    assert _land(repo, "P.2", sha) == loop_integrate.EXIT_CONFLICT
    assert _git(repo, "status", "--porcelain") == ""


def test_worker_commit_touching_a_ledger_is_refused(repo: Path) -> None:
    sha = _worker_commit(repo, "P.1", {"src/a.py": "x = 2\n", "planning/ISSUES.md": ISSUES + "## ISSUE-10: self-assigned\n"})
    assert _land(repo, "P.1", sha) == loop_integrate.EXIT_SCOPE
    assert _git(repo, "status", "--porcelain") == ""


def test_a_commit_message_that_names_the_assistant_is_refused(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _worker_commit(repo, "P.1", {"src/a.py": "x = 2\n"})
    _git(repo, "checkout", "-q", "loop/P.1")
    trailer = "Co-Authored-By: Claude <noreply@example.com>"
    _git(repo, "commit", "-q", "--amend", "-m", f"feat: P.1 work\n\nLoop-Status: TASK_COMPLETE\n{trailer}")
    sha = _git(repo, "rev-parse", "HEAD")
    assert _land(repo, "P.1", sha) == loop_integrate.EXIT_SCOPE
    assert trailer in capsys.readouterr().err


def test_next_issue_id_counts_resolved_ids_too() -> None:
    assert loop_integrate.next_issue_id([ISSUES, RESOLVED]) == 10


def test_inbox_without_issues_adds_nothing() -> None:
    block, count = loop_integrate.render_inbox_issues("# Inbox: P.1\n", 10, "P.1", "2026-12-02")
    assert (block, count) == ("", 0)


def test_gate_leftovers_in_the_integrator_never_ride_along(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    sha = _worker_commit(repo, "P.1", {"src/a.py": "x = 2\n"})
    _write(repo, "reports/leftover.txt", "written by a gate run\n")
    assert _land(repo, "P.1", sha) == 0
    landed = capsys.readouterr().out.strip().split("LANDED=")[1]
    assert "reports/leftover.txt" not in _git(repo, "ls-tree", "-r", "--name-only", landed)


def test_landing_logs_the_loc_change_in_the_same_commit(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _git(repo, "checkout", "-q", "integration")
    _write(repo, "scripts/tool.py", "a = 1\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "a counted file")
    sha = _worker_commit(repo, "P.1", {"scripts/tool.py": "a = 1\nb = 2\nc = 3\n"})
    assert _land(repo, "P.1", sha) == 0
    landed = capsys.readouterr().out.strip().split("LANDED=")[1]
    assert _git(repo, "show", f"{landed}:planning/loc_log.csv").splitlines() == [
        "date,task,change,total",
        "2026-12-02,P.1,2,3",
    ]


def test_a_task_that_leaves_loc_alone_adds_no_row(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    sha = _worker_commit(repo, "P.1", {"docs/a.md": "text\n"})
    assert _land(repo, "P.1", sha) == 0
    landed = capsys.readouterr().out.strip().split("LANDED=")[1]
    assert "planning/loc_log.csv" not in _git(repo, "ls-tree", "-r", "--name-only", landed)
