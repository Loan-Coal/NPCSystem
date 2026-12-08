"""
Module: loop_integrate
Layer: harness
Purpose: The parallel loop's integrator (DEC-372). Replays one worker's task commit onto the
    loop branch's tip in a detached HEAD and adds the notekeeping the worker may not do: the
    roadmap tick, ISSUE ids for the issues the worker left in its inbox file, and the task's
    LOC change (planning/loc_log.csv, DEC-379). Code, tick and notes land as ONE commit, so
    the commit is still the transaction.
Dependencies: scripts/_roadmap_cursor_core (tick), scripts/_roadmap_dag (exclusive tasks),
    scripts/gates/check_ledger_ids (ISSUE declarations), scripts/check_loc_ratchet, git on PATH.
Used by: scripts/loop_pool.sh (`land_task`), tests/unit/scripts/test_loop_integrate.py.

It never moves a branch. It prints ``LANDED=<sha>``; the driver gates that commit (tier T1)
and only then fast-forwards the loop branch to it. A crash before that leaves the branch as it was.

A worker may not edit the ledger files (LEDGER_PATHS) unless its task owns them (an exclusive task).
Instead of failing the task, the integrator DROPS those edits: each such path is restored to its
version on the tip (or removed when the tip has none), even when the hunks conflict with the tip.
The rest of the commit lands, and one line ``DROPPED: <path>, <path>`` (sorted) goes to stderr.

Exit codes: 0 landed; 1 error; 3 a non-ledger path does not apply to the new tip (requeue the task);
4 a scope breach, halt the task: the commit message is refused (scripts/check_commit_msg.py), or
nothing but ledger files was touched, so there is no work to land and the task must not be ticked.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "gates"))

from _roadmap_cursor_core import find_task, parse_roadmap, render_marked  # noqa: E402
from _roadmap_dag import is_exclusive  # noqa: E402
from check_commit_msg import refused_lines  # noqa: E402
from check_ledger_ids import declarations  # noqa: E402
from check_loc_ratchet import LOC_LOG_REL, append_log, count_all  # noqa: E402

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_CONFLICT = 3
EXIT_SCOPE = 4
ROADMAP_PATH = "planning/ROADMAP.md"
ISSUES_PATH = "planning/ISSUES.md"
RESOLVED_PATH = "planning/archive/ISSUES_RESOLVED.md"
INBOX_DIR = "planning/inbox"
LEDGER_PATHS = frozenset(
    {ROADMAP_PATH, ISSUES_PATH, "planning/DECISIONS.md", "planning/PATTERNS.md", "scripts/loc_baseline.txt"}
    | {LOC_LOG_REL.as_posix()}
)
# Kept by `git clean` in the integrator worktree: its environment and tool caches.
CLEAN_KEEP = (".venv", ".env", ".mypy_cache", ".ruff_cache", ".pytest_cache")
ISSUE_HEADING_RE =re.compile(r"^## Issue:\s*(?P<title>.+?)\s*$", re.MULTILINE)


class GitError(Exception):
    """A git command failed; carries its stderr."""


def _git(worktree: Path, *args: str) -> str:
    """Run git in ``worktree``; return stdout, or raise ``GitError`` on a non-zero exit."""
    done = subprocess.run(["git", "-C", str(worktree), *args], capture_output=True, text=True)
    if done.returncode != 0:
        raise GitError(f"git {' '.join(args)}: {done.stderr.strip()}")
    return done.stdout.strip()


def _read(path: Path) -> str:
    """File text with its line endings untouched ('' when absent)."""
    if not path.is_file():
        return ""
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def _write(path: Path, text: str) -> None:
    """Write text with its line endings untouched."""
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)


def next_issue_id(texts: list[str]) -> int:
    """The next free ISSUE number across every ledger text given (open and resolved)."""
    numbers = [int(ident.split("-")[1]) for text in texts for ident in declarations(text, "ISSUE")]
    return max(numbers, default=0) + 1


def render_inbox_issues(inbox: str, first_id: int, task: str, date: str) -> tuple[str, int]:
    """Turn the inbox's ``## Issue: <title>`` sections into numbered ISSUES.md entries.

    Args:
        inbox: The worker's inbox file text.
        first_id: The number the first issue gets.
        task: The task that found them (the ``**Found:**`` line).
        date: ISO date for the ``**Found:**`` line.
    Returns:
        ``(markdown to append, number of issues)``; ``("", 0)`` when there are none.
    """
    heads = list(ISSUE_HEADING_RE.finditer(inbox))
    blocks: list[str] = []
    for offset, head in enumerate(heads):
        end = heads[offset + 1].start() if offset + 1 < len(heads) else len(inbox)
        body = inbox[head.end() : end].strip()
        blocks.append(
            f"\n## ISSUE-{first_id + offset}: {head.group('title')}\n"
            f"**Found:** {date}, during {task}\n{body}\n"
        )
    return "".join(blocks), len(blocks)


def _owns_ledgers(worktree: Path, task_id: str) -> bool:
    """True when the task is exclusive (its ``Files:`` names a ledger it may edit)."""
    lines = _read(worktree / ROADMAP_PATH).splitlines(keepends=True)
    return is_exclusive(find_task(parse_roadmap(lines), task_id))


def _apply_inbox(worktree: Path, task: str, date: str) -> None:
    """Number the inbox's issues into ISSUES.md and delete the inbox file."""
    inbox = worktree / INBOX_DIR / f"{task}.md"
    if not inbox.is_file():
        return
    issues = worktree / ISSUES_PATH
    first = next_issue_id([_read(issues), _read(worktree / RESOLVED_PATH)])
    block, count = render_inbox_issues(_read(inbox), first, task, date)
    if count:
        _write(issues, _read(issues).rstrip("\n") + "\n" + block)
    _git(worktree, "rm", "-q", "-f", f"{INBOX_DIR}/{task}.md")


def _tick(worktree: Path, task: str, date: str) -> None:
    """Tick the task in the worktree's roadmap."""
    path = worktree / ROADMAP_PATH
    lines = _read(path).splitlines(keepends=True)
    _write(path, "".join(render_marked(lines, find_task(parse_roadmap(lines), task), date)))


def _log_loc(worktree: Path, task: str, date: str, before: int) -> None:
    """Stage a LOC-log row for the task when the non-test total moved."""
    total = count_all(worktree)["total"]
    if total == before:
        return
    append_log(worktree / LOC_LOG_REL, date, task, total - before, total)
    _git(worktree, "add", "--", LOC_LOG_REL.as_posix())


def _drop_ledger_edits(worktree: Path, onto: str, paths: list[str]) -> None:
    """Restore each path to its ``onto`` version (or remove it when ``onto`` has none)."""
    for path in paths:
        if subprocess.run(["git", "-C", str(worktree), "cat-file", "-e", f"{onto}:{path}"], capture_output=True).returncode == 0:
            _git(worktree, "checkout", onto, "--", path)
        else:
            _git(worktree, "rm", "-q", "-f", "--ignore-unmatch", "--", path)


def _replay(worktree: Path, commit: str, onto: str, droppable: list[str]) -> str | None:
    """Cherry-pick ``commit`` without committing; return an error text when it cannot apply.

    A conflict confined to ``droppable`` paths is not an error: those paths are dropped anyway.
    """
    try:
        _git(worktree, "cherry-pick", "--no-commit", commit)
    except GitError as error:
        unmerged = set(_git(worktree, "diff", "--name-only", "--diff-filter=U").splitlines())
        if not unmerged or not unmerged <= set(droppable):
            _git(worktree, "reset", "-q", "--hard", onto)
            return str(error)
    return None


def land(worktree: Path, task: str, commit: str, onto: str, date: str) -> int:
    """Build the landing commit for ``task`` on a detached ``onto``; print ``LANDED=<sha>``.

    Ledger edits by a task that does not own ledgers are dropped (see the module docstring).

    Args:
        worktree: The integrator's worktree (its HEAD is moved; no branch is).
        task: The roadmap task id.
        commit: The worker's single task commit.
        onto: The loop branch's current tip.
        date: ISO date for the tick and the issues.
    Returns:
        An exit code (see the module docstring).
    """
    _git(worktree, "checkout", "-q", "--detach", onto)
    # Gate runs leave untracked files here; none may ride along with a task's commit.
    _git(worktree, "clean", "-q", "-fdx", *(arg for keep in CLEAN_KEEP for arg in ("-e", keep)))
    touched = set(_git(worktree, "diff-tree", "--no-commit-id", "--name-only", "-r", commit).splitlines())
    dropped = [] if _owns_ledgers(worktree, task) else sorted(touched & LEDGER_PATHS)
    refused = refused_lines(_git(worktree, "log", "-1", "--format=%B", commit))
    if refused:
        print(f"SCOPE: {task}: refused commit message (check_commit_msg.py): {'; '.join(refused)}", file=sys.stderr)
        return EXIT_SCOPE
    if dropped and not touched - set(dropped):
        print(f"SCOPE: {task} touched only ledger files ({', '.join(dropped)}): nothing to land", file=sys.stderr)
        return EXIT_SCOPE
    loc_before = count_all(worktree)["total"]
    failure = _replay(worktree, commit, onto, dropped)
    if failure is not None:
        print(f"CONFLICT: {task}: {failure}", file=sys.stderr)
        return EXIT_CONFLICT
    _drop_ledger_edits(worktree, onto, dropped)
    if dropped:
        print(f"DROPPED: {', '.join(dropped)}", file=sys.stderr)
    _apply_inbox(worktree, task, date)
    _tick(worktree, task, date)
    _log_loc(worktree, task, date, loc_before)
    _git(worktree, "add", "--", ROADMAP_PATH, ISSUES_PATH)
    _git(worktree, "commit", "-q", "--no-verify", "-C", commit)
    print(f"LANDED={_git(worktree, 'rev-parse', 'HEAD')}")
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    """Parse ``land`` arguments and run it, resetting the worktree on any error."""
    parser = argparse.ArgumentParser(description="Parallel-loop integrator (DEC-372).")
    sub = parser.add_subparsers(dest="action", required=True)
    cmd = sub.add_parser("land", help="replay a worker commit with its tick onto the tip")
    for flag in ("--worktree", "--task", "--commit", "--onto", "--date"):
        cmd.add_argument(flag, required=True)
    args = parser.parse_args(argv)
    worktree = Path(args.worktree)
    try:
        return land(worktree, args.task, args.commit, args.onto, args.date)
    except GitError as error:
        print(f"INTEGRATE ERROR: {error}", file=sys.stderr)
        subprocess.run(["git", "-C", str(worktree), "reset", "-q", "--hard", args.onto], check=False)
        return EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
