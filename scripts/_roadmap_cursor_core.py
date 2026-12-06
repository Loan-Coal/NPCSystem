"""
Module: _roadmap_cursor_core
Layer: harness
Purpose: Pure parsing/marking logic for the overnight loop's view of ROADMAP.md — the one
    true understanding of the queue fence, phase/task grammar and DONE markers, so that a
    marker written here always parses back here.
Dependencies: pydantic (v2) only. No I/O, no argparse — every function is pure over a
    list of physical lines produced by ``str.splitlines(keepends=True)``.
Used by: scripts/roadmap_cursor.py (thin CLI), tests/unit/harness/test_roadmap_cursor.py,
    tests/unit/harness/test_roadmap_owner_run.py.

Grammar notes specific to THIS repo (they differ from the upstream kit):

* **Done is the checkbox, never the ✅ glyph.** This roadmap uses ✅ freely in prose
  ("DEC-147 ✅ ACCEPTED", "✅ a9a7d0b"), so keying on a ✅ token — as the upstream kit
  does — would mark almost every task done on sight. Only ``- [x]`` means done.
* **Phase ids are strings, not integers** (``EVAL-P0``, ``PERF``, ``H``), so phases are
  ordered by file position rather than numerically.
* **Nothing outside the LOOP:QUEUE fence exists.** 19 open tasks live elsewhere in the
  file (Phase PERF, Phase EVAL, two bullets inside "## Completed", Parked, optional
  PR-9); the fence is what keeps them structurally unreachable at 3am.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict

# --- grammar (every magic string named) --------------------------------------------
FENCE_START = "<!-- LOOP:QUEUE start -->"
FENCE_END = "<!-- LOOP:QUEUE end -->"
PHASE_HEADING_RE = re.compile(r"^### Phase ([A-Za-z0-9][A-Za-z0-9._-]*)")
PHASE_HEADING_PREFIX = "### Phase "
SPRINT_HEADING_PREFIX = "# SPRINT"
TASK_BULLET_RE = re.compile(r"^- \[([ xX])\]\s+\*\*([A-Za-z0-9][A-Za-z0-9._-]*)")
# A task block runs to the next top-level bullet, heading, rule, or the fence end.
BLOCK_END_RE = re.compile(r"^(?:- \[[ xX]\]|#{2,4} |---|<!-- LOOP:QUEUE end)")

# Flags parsed out of a task's body so the loop can skip without spending a session.
ASK_GATE_RE = re.compile(r"ask-gate", re.IGNORECASE)
LIVE_RE = re.compile(r"\(live[;,)\s]", re.IGNORECASE)
DEFERRED_TOKEN = "⏸️"
FLAG_ASK_GATE = "ask-gate"
FLAG_LIVE = "live"
FLAG_DEFERRED = "deferred"

# Owner-run marker (DEC-361). A task line of the form
#   Owner-run: `<command>` evidence: `<path>`[, `<path>`...]
# names a long batch only the owner runs, and the repo-relative files it writes. The driver
# stops before dispatching such a task until every file exists and is tracked by git.
OWNER_RUN_PREFIX = "Owner-run:"
OWNER_RUN_RE = re.compile(
    r"^Owner-run:\s+`(?P<command>[^`]+)`\s+evidence:\s+(?P<paths>`[^`]+`(?:\s*,\s*`[^`]+`)*)"
)
BACKTICKED_RE = re.compile(r"`([^`]+)`")

# Parallel-loop fields (DEC-372). ``Deps:`` is mandatory on every open task; ``Files:`` may
# wrap onto continuation lines, which end at the next ``Field:`` line.
DEPS_RE = re.compile(r"^Deps:\s*(?P<ids>.*)$")
DEPS_NONE = "none"
FILES_PREFIX = "Files:"
FIELD_LINE_RE = re.compile(r"^[A-Z][A-Za-z -]*:")
# A task that builds or drives the eval stack (fixed ports, one Neo4j) must run alone.
STACK_RE = re.compile(r"eval_stack_at\.sh|eval-stack-|running stack|demo-run-live", re.IGNORECASE)

# Long-run lint: an open task whose body matches one of these, with no Owner-run line, asks
# an unattended session for a multi-hour run (the 26.4 GB mixtral judge runs on the CPU at
# ~1.5 min/record). Explicit and small on purpose; widen it when a new long run appears.
LONG_RUN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("full judge run", re.compile(r"\bfull judge", re.IGNORECASE)),
    ("judge-agreement without --limit", re.compile(r"judge-agreement(?!.*--limit)", re.IGNORECASE)),
    ("full eval run", re.compile(r"\bfull eval(?:uation)? run", re.IGNORECASE)),
    ("batch run", re.compile(r"\bbatch run", re.IGNORECASE)),
    ("mixtral", re.compile(r"mixtral", re.IGNORECASE)),
)

MARKER_TEMPLATE = " ✅ AUTO ({task_id}, {date})"
UNVERIFIED_TEMPLATE = " ✅ AUTO ⚠️ UNVERIFIED ({task_id}, {reason}, {date})"
CHECKED_BOX = "- [x]"
UNCHECKED_BOX = "- [ ]"


class RoadmapCursorError(Exception):
    """Raised when the roadmap cannot be parsed or a requested phase/task is absent."""

    def __init__(self, message: str, *, kind: str) -> None:
        super().__init__(message)
        self.kind = kind


class OwnerRun(BaseModel):
    """A task's ``Owner-run:`` marker: the owner's command and the evidence it writes."""

    model_config = ConfigDict(frozen=True)

    command: str
    evidence: tuple[str, ...]


class TaskEntry(BaseModel):
    """One ``- [ ] **ID**`` task: id, phase, done state, skip flags, owner run, line span."""

    model_config = ConfigDict(frozen=True)

    id: str
    phase: str
    done: bool
    flags: frozenset[str]
    start: int
    end: int
    owner_run: OwnerRun | None = None
    deps: tuple[str, ...] | None = None
    files: tuple[str, ...] = ()
    files_text: str = ""
    needs_stack: bool = False

    @property
    def skippable(self) -> bool:
        """True when a flag says an unattended session must not attempt this task."""
        return bool(self.flags)


class PhaseEntry(BaseModel):
    """One ``### Phase <id>`` section inside the fence: its id, line span and tasks."""

    model_config = ConfigDict(frozen=True)

    id: str
    start: int
    end: int
    tasks: tuple[TaskEntry, ...]

    @property
    def is_done(self) -> bool:
        """A phase is done iff it has tasks and none remain actionable."""
        return bool(self.tasks) and all(t.done or t.skippable for t in self.tasks)

    @property
    def pending(self) -> tuple[str, ...]:
        """Ids of this phase's actionable (not done, not flagged) tasks, in file order."""
        return tuple(t.id for t in self.tasks if not t.done and not t.skippable)


def fence_bounds(lines: list[str]) -> tuple[int, int]:
    """Return the ``[start, end)`` line span *inside* the LOOP:QUEUE fence.

    Args:
        lines: Physical lines of the roadmap.
    Returns:
        Half-open span covering everything between the two fence markers.
    Raises:
        RoadmapCursorError: If either marker is missing or they are out of order.
    """
    starts = [i for i, line in enumerate(lines) if line.startswith(FENCE_START)]
    ends = [i for i, line in enumerate(lines) if line.startswith(FENCE_END)]
    if len(starts) != 1 or len(ends) != 1:
        raise RoadmapCursorError(
            f"expected exactly one {FENCE_START} and one {FENCE_END}; "
            f"found {len(starts)} and {len(ends)}",
            kind="fence",
        )
    if ends[0] <= starts[0]:
        raise RoadmapCursorError("LOOP:QUEUE end precedes start", kind="fence")
    return starts[0] + 1, ends[0]


def _block_end(lines: list[str], bullet: int, limit: int) -> int:
    """First line after ``bullet`` that opens a new block, capped at ``limit``."""
    for index in range(bullet + 1, limit):
        if BLOCK_END_RE.match(lines[index]):
            return index
    return limit


def _flags_for(lines: list[str], start: int, end: int) -> frozenset[str]:
    """Skip-flags found anywhere in a task's block body."""
    body = "".join(lines[start:end])
    found: set[str] = set()
    if ASK_GATE_RE.search(body):
        found.add(FLAG_ASK_GATE)
    if LIVE_RE.search(body):
        found.add(FLAG_LIVE)
    if DEFERRED_TOKEN in body:
        found.add(FLAG_DEFERRED)
    return frozenset(found)


def _owner_run_for(lines: list[str], start: int, end: int) -> OwnerRun | None:
    """The first well-formed ``Owner-run:`` line in a task block, parsed; else None."""
    for line in lines[start:end]:
        match = OWNER_RUN_RE.match(line.strip())
        if match:
            paths = tuple(BACKTICKED_RE.findall(match.group("paths")))
            return OwnerRun(command=match.group("command"), evidence=paths)
    return None


def missing_evidence(owner_run: OwnerRun, present: frozenset[str]) -> tuple[str, ...]:
    """Evidence paths of ``owner_run`` not in ``present`` (exists and tracked), in order.

    Args:
        owner_run: The task's parsed marker.
        present: Repo-relative paths that exist on disk and are tracked by git.
    Returns:
        The missing paths; empty when the owner's run is complete.
    """
    return tuple(path for path in owner_run.evidence if path not in present)


def long_run_findings(phases: tuple[PhaseEntry, ...], lines: list[str]) -> list[str]:
    """One finding per open, unmarked task line that asks for a long run.

    Args:
        phases: Parsed phases, file order.
        lines: Physical roadmap lines.
    Returns:
        ``task <id>: line <n>: <pattern>: <text>`` rows; empty when the queue is clean.
    """
    findings: list[str] = []
    for task in (t for p in phases for t in p.tasks if not t.done and t.owner_run is None):
        for index in range(task.start, task.end):
            hits = [name for name, rx in LONG_RUN_PATTERNS if rx.search(lines[index])]
            if hits:
                text = lines[index].strip()
                findings.append(f"task {task.id}: line {index + 1}: {', '.join(hits)}: {text}")
    return findings


def flag_evidence(lines: list[str], task: TaskEntry) -> dict[str, tuple[str, ...]]:
    """Map each flag on ``task`` to the stripped lines of its block that raised it.

    Applies the same three matchers as ``_flags_for``, line by line, so the audit can
    never report a flag the cursor did not raise. A flag can be raised by text that is
    not the task's own (ISSUE-134: a level-1 ``# SPRINT`` heading does not end a block),
    and naming the line is what makes that visible.

    Args:
        lines: Physical lines of the roadmap.
        task: A parsed task whose ``[start, end)`` span is searched.
    Returns:
        Flag name to matching lines, in file order; flags with no hit are omitted.
    """
    block = lines[task.start : task.end]
    matchers = (
        (FLAG_ASK_GATE, lambda text: ASK_GATE_RE.search(text) is not None),
        (FLAG_LIVE, lambda text: LIVE_RE.search(text) is not None),
        (FLAG_DEFERRED, lambda text: DEFERRED_TOKEN in text),
    )
    evidence: dict[str, tuple[str, ...]] = {}
    for flag, matches in matchers:
        hits = tuple(line.strip() for line in block if matches(line))
        if hits:
            evidence[flag] = hits
    return evidence


def _deps_for(lines: list[str], start: int, end: int) -> tuple[str, ...] | None:
    """The task's ``Deps:`` ids; ``()`` for ``Deps: none``; ``None`` when the line is absent."""
    for line in lines[start:end]:
        match = DEPS_RE.match(line.strip())
        if match:
            raw = match.group("ids").strip().rstrip(".")
            if raw.lower() == DEPS_NONE:
                return ()
            return tuple(part.strip().strip("`*") for part in raw.split(",") if part.strip())
    return None


def _files_text_for(lines: list[str], start: int, end: int) -> str:
    """The ``Files:`` field's text, joined across its continuation lines."""
    for index in range(start, end):
        if lines[index].strip().startswith(FILES_PREFIX):
            parts = [lines[index].strip()]
            for follow in lines[index + 1 : end]:
                if not follow.strip() or FIELD_LINE_RE.match(follow.strip()):
                    break
                parts.append(follow.strip())
            return " ".join(parts)
    return ""


def _parse_tasks(lines: list[str], phase_id: str, start: int, end: int) -> tuple[TaskEntry, ...]:
    """Parse every task bullet inside a phase's ``[start, end)`` span."""
    tasks: list[TaskEntry] = []
    for index in range(start, end):
        match = TASK_BULLET_RE.match(lines[index])
        if not match:
            continue
        block_end = _block_end(lines, index, end)
        files_text = _files_text_for(lines, index, block_end)
        tasks.append(
            TaskEntry(
                id=match.group(2),
                phase=phase_id,
                done=match.group(1).lower() == "x",
                flags=_flags_for(lines, index, block_end),
                start=index,
                end=block_end,
                owner_run=_owner_run_for(lines, index, block_end),
                deps=_deps_for(lines, index, block_end),
                files=tuple(BACKTICKED_RE.findall(files_text)),
                files_text=files_text,
                needs_stack=bool(STACK_RE.search("".join(lines[index:block_end]))),
            )
        )
    return tuple(tasks)


def parse_roadmap(lines: list[str]) -> tuple[PhaseEntry, ...]:
    """Parse every phase and its tasks from inside the fence, in file order."""
    low, high = fence_bounds(lines)
    heads = [
        (i, PHASE_HEADING_RE.match(lines[i]).group(1))  # type: ignore[union-attr]
        for i in range(low, high)
        if PHASE_HEADING_RE.match(lines[i])
    ]
    phases: list[PhaseEntry] = []
    for position, (start, phase_id) in enumerate(heads):
        end = heads[position + 1][0] if position + 1 < len(heads) else high
        phases.append(
            PhaseEntry(
                id=phase_id,
                start=start,
                end=end,
                tasks=_parse_tasks(lines, phase_id, start, end),
            )
        )
    return tuple(phases)


def slice_range(phases: tuple[PhaseEntry, ...], phase_id: str) -> tuple[int, int]:
    """The ``[start, end)`` line span of one phase; error if absent or duplicated."""
    matches = [p for p in phases if p.id == phase_id]
    if not matches:
        raise RoadmapCursorError(f"Phase {phase_id} not found.", kind="not_found")
    if len(matches) > 1:
        raise RoadmapCursorError(f"Phase {phase_id} is duplicated.", kind="duplicate")
    return matches[0].start, matches[0].end


def find_task(phases: tuple[PhaseEntry, ...], task_id: str) -> TaskEntry:
    """Locate a task by id; error if absent or duplicated."""
    matches = [t for p in phases for t in p.tasks if t.id == task_id]
    if not matches:
        raise RoadmapCursorError(f"Task {task_id} not found.", kind="not_found")
    if len(matches) > 1:
        raise RoadmapCursorError(f"Task {task_id} is duplicated.", kind="duplicate")
    return matches[0]


def brief_lines(lines: list[str], phases: tuple[PhaseEntry, ...], task_id: str) -> list[str]:
    """Everything one worker needs of the roadmap: sprint goal, phase intro, its task block.

    Args:
        lines: Physical roadmap lines.
        phases: Parsed phases, file order.
        task_id: The task to brief.
    Returns:
        The three spans joined, with no other task's text.
    Raises:
        RoadmapCursorError: If the task is absent or duplicated.
    """
    task = find_task(phases, task_id)
    phase = next(p for p in phases if p.id == task.phase)
    floor = max((p.start for p in phases if p.start < phase.start), default=fence_bounds(lines)[0])
    sprints = [i for i in range(floor, phase.start) if lines[i].startswith(SPRINT_HEADING_PREFIX)]
    intro_start = sprints[-1] if sprints else phase.start
    # A level-1 heading does not end a task block (ISSUE-134), so cut the next sprint off here.
    task_end = next((i for i in range(task.start, task.end) if lines[i].startswith(SPRINT_HEADING_PREFIX)), task.end)
    return [*lines[intro_start : phase.tasks[0].start], *lines[task.start : task_end]]


def _last_content_line(lines: list[str], start: int, end: int) -> int:
    """Index of the last non-blank line in ``[start, end)`` — where the marker lands."""
    for index in range(end - 1, start - 1, -1):
        if lines[index].strip():
            return index
    return start


def _append_marker(line: str, marker: str) -> str:
    """Append ``marker`` before the line's trailing newline, preserving CRLF."""
    for ending in ("\r\n", "\n"):
        if line.endswith(ending):
            return f"{line[: -len(ending)]}{marker}{ending}"
    return f"{line}{marker}"


def render_marked(
    lines: list[str], task: TaskEntry, date: str, unverified: str | None = None
) -> list[str]:
    """Return new lines with ``task``'s checkbox ticked and an audit marker appended.

    Two edits, both inside the task's own block: the ``- [ ]`` becomes ``- [x]`` (the
    authoritative done signal) and a provenance marker is appended to the block's last
    content line. When the task's own gate was red the marker records it as UNVERIFIED
    rather than hiding the debt.

    Args:
        lines: Physical roadmap lines.
        task: The task to mark.
        date: ISO date for the marker.
        unverified: Reason string when the gate was red, else None.
    Returns:
        A new list of lines; the input is not mutated.
    Raises:
        RoadmapCursorError: If the task's bullet line is not an unticked checkbox.
    """
    updated = list(lines)
    bullet = updated[task.start]
    if UNCHECKED_BOX not in bullet:
        raise RoadmapCursorError(f"Task {task.id} is not an open checkbox.", kind="not_open")
    updated[task.start] = bullet.replace(UNCHECKED_BOX, CHECKED_BOX, 1)
    template = UNVERIFIED_TEMPLATE if unverified else MARKER_TEMPLATE
    marker = template.format(task_id=task.id, reason=unverified, date=date)
    target = _last_content_line(updated, task.start, task.end)
    updated[target] = _append_marker(updated[target], marker)
    return updated


def verify(phases: tuple[PhaseEntry, ...], lines: list[str]) -> list[str]:
    """Return every structural finding (empty list means the queue is well-formed)."""
    findings: list[str] = []
    low, high = fence_bounds(lines)
    if not phases:
        findings.append("queue: no '### Phase' headings inside the LOOP:QUEUE fence")
    first_phase = phases[0].start if phases else high
    for index in range(low, first_phase):
        if TASK_BULLET_RE.match(lines[index]):
            findings.append(f"line {index + 1}: task bullet precedes any '### Phase' heading")
    for index in range(low, high):
        line = lines[index]
        if line.startswith(PHASE_HEADING_PREFIX) and not PHASE_HEADING_RE.match(line):
            findings.append(f"line {index + 1}: unparseable phase heading: {line.strip()}")
    seen_phases: set[str] = set()
    seen_tasks: set[str] = set()
    for phase in phases:
        if phase.id in seen_phases:
            findings.append(f"phase {phase.id}: duplicate phase id")
        seen_phases.add(phase.id)
        if not phase.tasks:
            findings.append(f"phase {phase.id}: no tasks")
        for task in phase.tasks:
            if task.id in seen_tasks:
                findings.append(f"task {task.id}: duplicate task id")
            seen_tasks.add(task.id)
            findings.extend(_owner_run_findings(lines, task))
    return findings


def _owner_run_findings(lines: list[str], task: TaskEntry) -> list[str]:
    """A finding for each ``Owner-run:`` line in ``task`` that does not parse."""
    return [
        f"task {task.id}: line {i + 1}: unparseable {OWNER_RUN_PREFIX} line "
        "(want: Owner-run: `<command>` evidence: `<path>`[, `<path>`])"
        for i in range(task.start, task.end)
        if lines[i].strip().startswith(OWNER_RUN_PREFIX) and not OWNER_RUN_RE.match(lines[i].strip())
    ]
