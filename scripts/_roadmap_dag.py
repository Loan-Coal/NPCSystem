"""
Module: _roadmap_dag
Layer: harness
Purpose: Pure dependency-graph logic for the parallel overnight loop (DEC-372): which open
    tasks may start now, given what is running, and the lint that keeps every task's
    ``Deps:`` line present, known and acyclic.
Dependencies: scripts/_roadmap_cursor_core (parsed phases and tasks), stdlib re/posixpath.
Used by: scripts/roadmap_cursor.py (``--ready``, ``--lint-deps``),
    tests/unit/harness/test_roadmap_dag.py.

Three rules decide what may run together, and each one is cheaper to over-apply than to miss:

* **Deps.** A task starts only when every task named on its ``Deps:`` line is ticked. A phase
  id (``T33``) means every task of that phase; a group id (``T30.4``) every lettered subtask. A task with no ``Deps:`` line
  waits for every task above it, which is the serial loop's order: lint fails it anyway.
* **Files.** Two tasks whose ``Files:`` name the same existing path never run at once. Test
  directories are exempt, because tasks add new test files there side by side.
* **Exclusive.** A task whose ``Files:`` names a ledger (ROADMAP, ISSUES, DECISIONS, PATTERNS,
  the LOC baseline), or which builds or drives the eval stack (fixed ports), runs alone. When it is the first ready task, nothing new starts until it can.
"""

from __future__ import annotations

import posixpath
import re

from _roadmap_cursor_core import PhaseEntry, TaskEntry

LEDGER_NAMES = frozenset({"ROADMAP.md", "ISSUES.md", "DECISIONS.md", "PATTERNS.md", "loc_baseline.txt"})
TEST_DIR_PREFIX = "tests/"
PATH_TOKEN_RE = re.compile(r"^[\w./-]+$")
FILE_SUFFIX_RE = re.compile(r"\.\w+$")
NEW_FILE_RE = re.compile(r"\bnew\s+`([^`]+)`")
GROUP_SUFFIX_RE = re.compile(r"^[a-z][0-9a-z]*$")
SPLIT_SUFFIX_RE = re.compile(r"^[0-9]+$")


def _tasks(phases: tuple[PhaseEntry, ...]) -> list[TaskEntry]:
    """Every task in file order."""
    return [task for phase in phases for task in phase.tasks]


def expand_dep(dep: str, ordered: list[TaskEntry]) -> tuple[str, ...]:
    """The task ids ``dep`` names: a task, every task of a phase, or a group's lettered subtasks.

    Args:
        dep: One id from a ``Deps:`` line (task id, phase id or group id).
        ordered: Every task in file order.
    Returns:
        The ids it stands for; empty when ``dep`` names nothing (an unknown id).
    """
    ids = [t.id for t in ordered]
    if dep in ids:
        return (dep,)
    phase_members = tuple(t.id for t in ordered if t.phase == dep)
    if phase_members:
        return phase_members
    members = []
    for candidate in ids:
        rest = candidate[len(dep) :] if candidate.startswith(dep) else ""
        if GROUP_SUFFIX_RE.match(rest) or (dep[-1:].isalpha() and SPLIT_SUFFIX_RE.match(rest)):
            members.append(candidate)
    return tuple(members)


def _as_path(token: str) -> str:
    """A path token; one with a ``/`` and no file suffix is a directory, so it ends in ``/``."""
    if "/" in token and not FILE_SUFFIX_RE.search(token):
        return token.rstrip("/") + "/"
    return token


def _paths(task: TaskEntry) -> frozenset[str]:
    """Path-like tokens of a task's ``Files:``, minus test directories."""
    return frozenset(
        _as_path(token)
        for token in task.files
        if PATH_TOKEN_RE.match(token)
        and ("/" in token or FILE_SUFFIX_RE.search(token))
        and not (token.startswith(TEST_DIR_PREFIX) and not FILE_SUFFIX_RE.search(token))
    )


def is_exclusive(task: TaskEntry) -> bool:
    """True when the task names a ledger file or needs the eval stack: it runs with no other worker."""
    return task.needs_stack or any(posixpath.basename(token.rstrip("/")) in LEDGER_NAMES for token in task.files)


def _same_path(left: str, right: str) -> bool:
    """Equal paths, a bare file name matching a path's name, or a directory holding a path."""
    if left == right:
        return True
    if "/" not in left or "/" not in right:
        return posixpath.basename(left) == posixpath.basename(right)
    return (left.endswith("/") and right.startswith(left)) or (right.endswith("/") and left.startswith(right))


def conflicts(first: TaskEntry, second: TaskEntry) -> bool:
    """True when the two tasks name a common path, so they must not run at once.

    A task that names no path could touch anything, so it conflicts with every task.
    """
    first_paths, second_paths = _paths(first), _paths(second)
    if not first_paths or not second_paths:
        return True
    return any(_same_path(a, b) for a in first_paths for b in second_paths)


def _deps_met(task: TaskEntry, ordered: list[TaskEntry], done: frozenset[str]) -> bool:
    """Every dependency ticked; a missing ``Deps:`` line waits for every earlier task."""
    if task.deps is None:
        return all(t.id in done for t in ordered[: ordered.index(task)])
    expanded = [expand_dep(dep, ordered) for dep in task.deps]
    return all(members and all(m in done for m in members) for members in expanded)


def ready_tasks(
    phases: tuple[PhaseEntry, ...],
    *,
    running: frozenset[str],
    slots: int,
    blocked: frozenset[str] = frozenset(),
    assume_done: frozenset[str] = frozenset(),
) -> list[TaskEntry]:
    """Tasks that may start now, in file order, at most ``slots`` of them.

    Args:
        phases: Parsed phases, file order.
        running: Ids of tasks already in flight.
        slots: Free worker slots.
        blocked: Ids the driver gave up on this run (halted, owner run pending).
        assume_done: Ids to treat as ticked (a dry run's simulated landings).
    Returns:
        Startable tasks, none conflicting with each other or with ``running``.
    """
    ordered = _tasks(phases)
    in_flight = [t for t in ordered if t.id in running]
    if any(is_exclusive(t) for t in in_flight):
        return []
    done = frozenset(t.id for t in ordered if t.done) | assume_done
    chosen: list[TaskEntry] = []
    for task in ordered:
        if len(chosen) >= slots:
            break
        if task.id in done or task.skippable or task.id in running or task.id in blocked:
            continue
        if not _deps_met(task, ordered, done):
            continue
        if is_exclusive(task):
            if not in_flight and not chosen:
                chosen.append(task)
            break
        if not any(conflicts(task, other) for other in in_flight + chosen):
            chosen.append(task)
    return chosen


def _graph(ordered: list[TaskEntry]) -> dict[str, tuple[str, ...]]:
    """Open task id -> the open task ids it depends on, groups expanded."""
    open_ids = {t.id for t in ordered if not t.done}
    return {
        t.id: tuple(m for dep in (t.deps or ()) for m in expand_dep(dep, ordered) if m in open_ids)
        for t in ordered
        if not t.done
    }


def _find_cycle(graph: dict[str, tuple[str, ...]]) -> list[str]:
    """One dependency cycle as a path of ids, or an empty list."""
    state: dict[str, int] = {}
    stack: list[str] = []

    def visit(node: str) -> list[str]:
        state[node] = 1
        stack.append(node)
        for nxt in graph.get(node, ()):
            if state.get(nxt) == 1:
                return stack[stack.index(nxt) :] + [nxt]
            if nxt not in state and (found := visit(nxt)):
                return found
        stack.pop()
        state[node] = 2
        return []

    for node in graph:
        if node not in state and (found := visit(node)):
            return found
    return []


def _ancestors(graph: dict[str, tuple[str, ...]], node: str) -> set[str]:
    """Every task ``node`` depends on, directly or not."""
    seen: set[str] = set()
    pending = list(graph.get(node, ()))
    while pending:
        current = pending.pop()
        if current not in seen:
            seen.add(current)
            pending.extend(graph.get(current, ()))
    return seen


def _hidden_dep_warnings(ordered: list[TaskEntry], lines: list[str], graph: dict[str, tuple[str, ...]]) -> list[str]:
    """A warning per open task citing a path another open task creates, without depending on it."""
    creators = {
        path: task.id for task in ordered if not task.done for path in NEW_FILE_RE.findall(task.files_text)
    }
    warnings: list[str] = []
    for task in (t for t in ordered if not t.done):
        body = "".join(lines[task.start : task.end])
        for path, creator in creators.items():
            if creator != task.id and path in body and creator not in _ancestors(graph, task.id):
                warnings.append(f"task {task.id}: cites `{path}`, which {creator} creates, but does not depend on it")
    return warnings


def lint_deps(phases: tuple[PhaseEntry, ...], lines: list[str]) -> tuple[list[str], list[str]]:
    """Check every open task's ``Deps:`` line.

    Args:
        phases: Parsed phases, file order.
        lines: Physical roadmap lines.
    Returns:
        ``(errors, warnings)``. Errors: a missing ``Deps:`` line, an unknown or self
        dependency, a cycle. Warnings: a likely hidden dependency on a file another task creates.
    """
    ordered = _tasks(phases)
    errors: list[str] = []
    for task in (t for t in ordered if not t.done):
        if task.deps is None:
            errors.append(f"task {task.id}: missing Deps: line (write `Deps: none` if it has none)")
            continue
        for dep in task.deps:
            if dep == task.id:
                errors.append(f"task {task.id}: depends on itself")
            elif not expand_dep(dep, ordered):
                errors.append(f"task {task.id}: unknown dependency {dep}")
    graph = _graph(ordered)
    cycle = _find_cycle(graph)
    if cycle:
        errors.append(f"dependency cycle: {' -> '.join(cycle)}")
    return errors, _hidden_dep_warnings(ordered, lines, graph)
