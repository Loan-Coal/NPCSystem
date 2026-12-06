"""
Module: roadmap_cursor
Layer: harness
Purpose: The ONLY reader and writer of the overnight loop's roadmap grammar — finds the
    next actionable task, slices one phase's body, ticks a task, audits the queue, reports deferred work,
    gates owner-run tasks on their evidence, and lints for unmarked long runs.
Dependencies: scripts/_roadmap_cursor_core (pure logic), stdlib argparse/pathlib/os.
Used by: scripts/expand_loop.sh, .claude/commands/expand-linear-next.md, `make roadmap-verify`,
    `make check-roadmap-long-runs`.

Both the loop and the skill go through this CLI; nothing else parses ROADMAP.md. That
one-parser rule is why a marker written by ``--mark`` always parses back on the next run.

**Uniform line endings are load-bearing here.** ROADMAP.md uses one terminator throughout
(LF since ``.gitattributes`` landed 2026-08-31; CRLF before it).
The upstream kit used ``Path.read_text``/``write_text``, whose universal-newline handling
would silently rewrite every line on each ``--mark`` — turning one-line task commits
into whole-file diffs and destroying the "the commit is the transaction" property. Every
read and write below therefore passes ``newline=""``.

**stdout is forced to UTF-8.** On Windows the default console encoding is cp1252, which
cannot encode the roadmap's own grammar characters — ``⏸️`` is ``DEFERRED_TOKEN`` and ``✅``
appears in every ``--mark`` marker. ``--slice`` therefore died with ``UnicodeEncodeError``
on any phase containing either, which is the FIRST command ``/expand-linear-next`` runs.
Found 2026-08-28; it had been failing on both the current and the archived roadmap.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):  # pragma: no cover - platform dependent
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _roadmap_cursor_core import (  # noqa: E402
    RoadmapCursorError,
    brief_lines,
    fence_bounds,
    find_task,
    flag_evidence,
    long_run_findings,
    missing_evidence,
    parse_roadmap,
    render_marked,
    slice_range,
    verify,
)
from _roadmap_dag import is_exclusive, lint_deps, ready_tasks  # noqa: E402

DEFAULT_ROADMAP = "planning/ROADMAP.md"
ALL_DONE = "ALL_DONE"
EXIT_USAGE = 2
# --owner-run-check: the owner's batch has not produced every evidence file yet (DEC-361).
EXIT_OWNER_RUN_NEEDED = 3
# First line of an evidence file the owner's command finished (`make judge-agreement-run`).
EVIDENCE_COMPLETE_LINE = "status: complete"


def _roadmap_path() -> Path:
    """Resolve the roadmap path from ``ROADMAP_FILE`` or the repo-relative default."""
    override = os.environ.get("ROADMAP_FILE", "").strip()
    if override:
        return Path(override)
    return Path(__file__).resolve().parent.parent / DEFAULT_ROADMAP


def _read(path: Path) -> list[str]:
    """Read physical lines, preserving each line's original terminator."""
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read().splitlines(keepends=True)


def _write(path: Path, lines: list[str]) -> None:
    """Atomically replace ``path`` with ``lines``, preserving terminators verbatim."""
    temp_path = path.with_suffix(path.suffix + ".tmp")
    with open(temp_path, "w", encoding="utf-8", newline="") as handle:
        handle.write("".join(lines))
    os.replace(temp_path, path)


def _id_set(raw: str) -> frozenset[str]:
    """Comma-separated ids as a set; empty string gives the empty set."""
    return frozenset(part.strip() for part in raw.split(",") if part.strip())


def _cmd_ready(lines: list[str], args: argparse.Namespace) -> str:
    """Render the ``--ready`` answer: one ``PHASE= TASK= EXCLUSIVE= STACK=`` row per startable task.

    ``STACK=1`` marks a task that drives the eval stack (Ollama, so the shared GPU); an
    exclusive ledger-only task is ``EXCLUSIVE=1 STACK=0`` and needs no GPU lock.

    ``ALL_DONE`` when no actionable task is left at all; ``WAIT open=<n>`` when some are left
    but none can start now (deps pending, a conflict, an exclusive task waiting, or blocked).
    """
    phases = parse_roadmap(lines)
    assumed = _id_set(args.assume_done)
    found = ready_tasks(
        phases, running=_id_set(args.running), slots=args.slots, blocked=_id_set(args.blocked), assume_done=assumed
    )
    if found:
        return "\n".join(
            f"PHASE={t.phase} TASK={t.id} EXCLUSIVE={int(is_exclusive(t))} STACK={int(t.needs_stack)}" for t in found
        )
    remaining = sum(1 for p in phases for task_id in p.pending if task_id not in assumed)
    return ALL_DONE if remaining == 0 else f"WAIT open={remaining}"


def _cmd_lint_deps(lines: list[str]) -> int:
    """Exit 1 when an open task's ``Deps:`` line is missing, unknown or cyclic (DEC-372)."""
    errors, warnings = lint_deps(parse_roadmap(lines), lines)
    for warning in warnings:
        print(f"DEPS WARNING: {warning}", file=sys.stderr)
    for error in errors:
        print(f"DEPS: {error}", file=sys.stderr)
    if errors:
        return 1
    print(f"ROADMAP DEPS OK ({len(warnings)} warnings)")
    return 0


def _cmd_status(lines: list[str]) -> str:
    """Render a one-line-per-phase queue summary, plus a totals line."""
    phases = parse_roadmap(lines)
    rows: list[str] = []
    total_open = total_done = total_flagged = 0
    for phase in phases:
        done = sum(1 for t in phase.tasks if t.done)
        flagged = sum(1 for t in phase.tasks if t.skippable and not t.done)
        openx = sum(1 for t in phase.tasks if not t.done and not t.skippable)
        total_open += openx
        total_done += done
        total_flagged += flagged
        state = "DONE" if phase.is_done else "OPEN"
        rows.append(f"{state:4s} {phase.id:12s} open={openx} done={done} flagged={flagged}")
    rows.append(f"TOTAL open={total_open} done={total_done} flagged={total_flagged}")
    return "\n".join(rows)


def _cmd_flagged(lines: list[str]) -> str:
    """List every not-done task the loop will refuse to auto-attempt, with its reasons."""
    phases = parse_roadmap(lines)
    rows = [
        f"{task.id}\t{','.join(sorted(task.flags))}"
        for phase in phases
        for task in phase.tasks
        if task.skippable and not task.done
    ]
    return "\n".join(rows)


def _cmd_audit_deferred(lines: list[str]) -> tuple[str, int]:
    """Report every flagged, unticked task with the line that raised each flag (T0B.2).

    ``compute_next`` never returns these, so without this report they are passed over in
    silence. Exit 1 while any exist, so a script can tell; it is a report, not a gate.
    """
    rows: list[str] = []
    for phase in parse_roadmap(lines):
        for task in phase.tasks:
            if task.done or not task.skippable:
                continue
            title = lines[task.start].split(f"**{task.id}**", 1)[1].strip()
            flags = ",".join(sorted(task.flags))
            rows.append(f"{task.id}\tphase={phase.id}\tflags={flags}\t{title}")
            for flag, hits in flag_evidence(lines, task).items():
                rows.extend(f"    {flag}: {hit}" for hit in hits)
    count = sum(1 for row in rows if not row.startswith(" "))
    rows.append(f"DEFERRED_TOTAL={count}")
    return "\n".join(rows), 1 if count else 0


def _tracked_present(root: Path, paths: tuple[str, ...]) -> frozenset[str]:
    """Those of ``paths`` tracked by git under ``root`` whose file says the run completed."""
    listed = subprocess.run(
        ["git", "-C", str(root), "ls-files", "--", *paths],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    return frozenset(p for p in listed if _is_complete(root / p))


def _is_complete(path: Path) -> bool:
    """True when ``path``'s first line after any ``#`` header is ``EVIDENCE_COMPLETE_LINE``."""
    if not path.is_file():
        return False
    with open(path, encoding="utf-8", errors="replace") as handle:
        return next((ln.strip() for ln in handle if not ln.startswith("#")), "") == EVIDENCE_COMPLETE_LINE


def _cmd_owner_run_check(path: Path, lines: list[str], task_id: str) -> int:
    """Exit 3 and name the owner's command while ``task_id``'s evidence is incomplete.

    Evidence paths are relative to the git toplevel holding the roadmap. A file counts only
    when it is tracked by git AND its first line after any ``#`` header is ``status: complete``: the owner's command
    writes it atomically when a judge's run finishes and commits it. An untracked file also
    fails the loop's clean-tree preflight.
    """
    owner_run = find_task(parse_roadmap(lines), task_id).owner_run
    if owner_run is None:
        print("OWNER_RUN=none")
        return 0
    root = Path(
        subprocess.run(
            ["git", "-C", str(path.resolve().parent), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    )
    missing = missing_evidence(owner_run, _tracked_present(root, owner_run.evidence))
    if not missing:
        print("OWNER_RUN=evidence-present")
        return 0
    print(f"owner run needed: {owner_run.command}")
    print(f"task: {task_id}")
    for item in missing:
        print(f"missing (absent or untracked): {item}")
    return EXIT_OWNER_RUN_NEEDED


def _cmd_lint_long_runs(lines: list[str]) -> int:
    """Exit 1 when an open task asks for a long run without an Owner-run line."""
    findings = long_run_findings(parse_roadmap(lines), lines)
    for finding in findings:
        print(f"LONG RUN: {finding}", file=sys.stderr)
    if findings:
        print("add an `Owner-run:` line, or bound the run (e.g. --limit 5)", file=sys.stderr)
        return 1
    print("ROADMAP LONG-RUN LINT OK")
    return 0


def _cmd_phase_done(lines: list[str], phase_id: str) -> int:
    """Exit 0 iff every task in ``phase_id`` is done or flagged (roadmap state, not tokens)."""
    phases = parse_roadmap(lines)
    matches = [p for p in phases if p.id == phase_id]
    if not matches:
        print(f"phase {phase_id} not found", file=sys.stderr)
        return EXIT_USAGE
    return 0 if matches[0].is_done else 1


def _build_parser() -> argparse.ArgumentParser:
    """Construct the CLI parser (one mutually exclusive action per invocation)."""
    parser = argparse.ArgumentParser(description="Overnight-loop roadmap cursor.")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--ready", action="store_true", help="tasks that may start now (DEC-372)")
    action.add_argument("--lint-deps", action="store_true", help="every open task has valid Deps:")
    action.add_argument("--slice", metavar="PHASE", help="print only PHASE's body")
    action.add_argument("--brief", metavar="TASK", help="sprint goal, phase intro and TASK's block only")
    action.add_argument("--mark", metavar="TASK", help="tick TASK and append a marker")
    action.add_argument("--verify", action="store_true", help="audit the queue's grammar")
    action.add_argument("--status", action="store_true", help="per-phase queue summary")
    action.add_argument("--list-flagged", action="store_true", help="tasks the loop will skip")
    action.add_argument(
        "--audit-deferred", action="store_true", help="flagged tasks + the line raising each"
    )
    action.add_argument("--phase-done", metavar="PHASE", help="exit 0 if PHASE is complete")
    action.add_argument(
        "--owner-run-check", metavar="TASK", help="exit 3 while TASK's owner-run evidence is missing"
    )
    action.add_argument(
        "--lint-long-runs", action="store_true", help="open tasks asking for an unmarked long run"
    )
    parser.add_argument("--date", default="", help="ISO date for --mark")
    parser.add_argument("--unverified", default=None, help="mark as UNVERIFIED with this reason")
    parser.add_argument("--running", default="", help="--ready: comma-separated task ids in flight")
    parser.add_argument("--blocked", default="", help="--ready: comma-separated task ids given up on")
    parser.add_argument("--slots", type=int, default=1, help="--ready: free worker slots")
    parser.add_argument("--assume-done", default="", help="--ready: ids to treat as ticked (dry run)")
    return parser


def _dispatch(args: argparse.Namespace, path: Path, lines: list[str]) -> int:
    """Execute the selected action; returns the process exit code."""
    if args.ready:
        print(_cmd_ready(lines, args))
        return 0
    if args.lint_deps:
        return _cmd_lint_deps(lines)
    if args.slice:
        start, end = slice_range(parse_roadmap(lines), args.slice)
        sys.stdout.write("".join(lines[start:end]))
        return 0
    if args.brief:
        sys.stdout.write("".join(brief_lines(lines, parse_roadmap(lines), args.brief)))
        return 0
    if args.mark:
        if not args.date:
            print("--mark requires --date", file=sys.stderr)
            return EXIT_USAGE
        task = find_task(parse_roadmap(lines), args.mark)
        _write(path, render_marked(lines, task, args.date, args.unverified))
        print(f"MARKED={args.mark}")
        return 0
    if args.status:
        print(_cmd_status(lines))
        return 0
    if args.list_flagged:
        print(_cmd_flagged(lines))
        return 0
    if args.audit_deferred:
        report, code = _cmd_audit_deferred(lines)
        print(report)
        return code
    if args.phase_done:
        return _cmd_phase_done(lines, args.phase_done)
    if args.owner_run_check:
        return _cmd_owner_run_check(path, lines, args.owner_run_check)
    if args.lint_long_runs:
        return _cmd_lint_long_runs(lines)
    return _cmd_verify(lines)


def _cmd_verify(lines: list[str]) -> int:
    """Print every grammar finding to stderr; exit 1 if any, else print the OK line."""
    findings = verify(parse_roadmap(lines), lines)
    low, high = fence_bounds(lines)
    for finding in findings:
        print(f"ROADMAP: {finding}", file=sys.stderr)
    if findings:
        return 1
    print(f"ROADMAP OK (queue lines {low + 1}-{high}, {len(parse_roadmap(lines))} phases)")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Parse arguments, run one action, and map cursor errors onto exit codes."""
    args = _build_parser().parse_args(argv)
    path = _roadmap_path()
    try:
        lines = _read(path)
        return _dispatch(args, path, lines)
    except RoadmapCursorError as error:
        print(f"ROADMAP ERROR [{error.kind}]: {error}", file=sys.stderr)
        return 1
    except FileNotFoundError:
        print(f"ROADMAP ERROR [missing]: {path}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
