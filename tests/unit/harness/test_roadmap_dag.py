"""Tests for the parallel loop's dependency graph over ROADMAP.md (DEC-372).

The scheduler may start two tasks at once only when nothing orders them. A wrong "ready"
answer merges a task before the code it needs exists, so every rule below guards a way a
parallel night breaks: a missing ``Deps:`` line, an unknown or cyclic dependency, two tasks
editing one file, a task that must run alone, a hidden dependency on a file another task creates.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))

from _roadmap_cursor_core import parse_roadmap  # noqa: E402
from _roadmap_dag import lint_deps, ready_tasks  # noqa: E402
from roadmap_cursor import _cmd_ready  # noqa: E402

ROADMAP = (
    "<!-- LOOP:QUEUE start -->\n"
    "### Phase A\n"
    "- [x] **A.1** done already\n"
    "Files: `src/a.py`.\n"
    "Deps: none\n"
    "- [ ] **A.2** needs A.1 only\n"
    "Files: `src/b.py`; tests in `tests/unit/a/`.\n"
    "Deps: A.1\n"
    "- [ ] **A.3a** first half, creates a module\n"
    "Files: a new `src/base.py`; `src/c.py`.\n"
    "Deps: none\n"
    "- [ ] **A.3b** second half\n"
    "Files: `src/d.py`; tests in `tests/unit/a/`.\n"
    "Spec: derives from the class in `src/base.py`.\n"
    "Deps: A.3a\n"
    "- [ ] **A.4** waits for the whole A.3 group\n"
    "Files: `src/e.py`.\n"
    "Deps: A.3\n"
    "- [ ] **A.5** phase last\n"
    "Files: `scripts/loc_baseline.txt`.\n"
    "Deps: A.2, A.3, A.4\n"
    "### Phase B\n"
    "- [ ] **B.1** edits the same file as A.2\n"
    "Files: `src/b.py`.\n"
    "Deps: none\n"
    "- [ ] **B.2** independent, crosses the phase line\n"
    "Files: `src/z.py`.\n"
    "Deps: none\n"
    "<!-- LOOP:QUEUE end -->\n"
)


def _phases(text: str = ROADMAP) -> tuple:
    return parse_roadmap(text.splitlines(keepends=True))


def _ids(found: list) -> list[str]:
    return [task.id for task in found]


def test_deps_and_files_are_parsed_from_the_task_block() -> None:
    task = next(t for p in _phases() for t in p.tasks if t.id == "A.3b")
    assert task.deps == ("A.3a",)
    assert "src/d.py" in task.files


def test_deps_none_parses_to_an_empty_tuple_and_a_missing_line_to_none() -> None:
    text = ROADMAP.replace("Deps: none\n- [ ] **A.3b**", "- [ ] **A.3b**")
    task = next(t for p in _phases(text) for t in p.tasks if t.id == "A.3a")
    assert task.deps is None
    b2 = next(t for p in _phases() for t in p.tasks if t.id == "B.2")
    assert b2.deps == ()


def test_ready_respects_deps_and_crosses_phases() -> None:
    found = ready_tasks(_phases(), running=frozenset(), slots=8)
    assert _ids(found) == ["A.2", "A.3a", "B.2"]


def test_two_tasks_naming_one_existing_file_never_run_together() -> None:
    found = ready_tasks(_phases(), running=frozenset({"A.2"}), slots=8)
    assert "B.1" not in _ids(found)
    together = ready_tasks(_phases(), running=frozenset(), slots=8)
    assert not {"A.2", "B.1"} <= set(_ids(together))


def test_shared_test_directory_is_not_a_conflict() -> None:
    text = ROADMAP.replace("- [ ] **A.3a**", "- [x] **A.3a**")
    found = ready_tasks(_phases(text), running=frozenset({"A.2"}), slots=8)
    assert "A.3b" in _ids(found)


def test_group_id_waits_for_every_lettered_subtask() -> None:
    text = ROADMAP.replace("- [ ] **A.3a**", "- [x] **A.3a**")
    assert "A.4" not in _ids(ready_tasks(_phases(text), running=frozenset(), slots=8))
    text = text.replace("- [ ] **A.3b**", "- [x] **A.3b**")
    assert "A.4" in _ids(ready_tasks(_phases(text), running=frozenset(), slots=8))


def test_phase_id_waits_for_every_task_of_the_phase() -> None:
    text = ROADMAP.replace("- [ ] **B.2** independent, crosses the phase line\nFiles: `src/z.py`.\nDeps: none",
                           "- [ ] **B.2** after phase A\nFiles: `src/z.py`.\nDeps: A")
    assert "B.2" not in _ids(ready_tasks(_phases(text), running=frozenset(), slots=8))
    errors, _ = lint_deps(_phases(text), text.splitlines(keepends=True))
    assert errors == []


def test_assume_done_advances_a_dry_run_schedule() -> None:
    found = ready_tasks(_phases(), running=frozenset(), slots=8, assume_done=frozenset({"A.3a", "A.2"}))
    assert _ids(found) == ["A.3b", "B.1", "B.2"]


def test_slots_cap_the_answer() -> None:
    assert len(ready_tasks(_phases(), running=frozenset(), slots=1)) == 1


def test_blocked_task_is_never_ready() -> None:
    found = ready_tasks(_phases(), running=frozenset(), slots=8, blocked=frozenset({"A.3a"}))
    assert "A.3a" not in _ids(found)


def _all_but_last_done(text: str = ROADMAP) -> str:
    for task_id in ("A.2", "A.3a", "A.3b", "A.4"):
        text = text.replace(f"- [ ] **{task_id}**", f"- [x] **{task_id}**")
    return text


def test_exclusive_task_runs_alone() -> None:
    text = _all_but_last_done()
    assert _ids(ready_tasks(_phases(text), running=frozenset({"B.2"}), slots=8)) == []
    assert _ids(ready_tasks(_phases(text), running=frozenset(), slots=8)) == ["A.5"]


def test_a_task_needing_the_eval_stack_is_exclusive() -> None:
    text = ROADMAP.replace("Deps: A.1\n", "Deps: A.1\nValidation: `bash scripts/eval_stack_at.sh HEAD --reset`.\n")
    assert _ids(ready_tasks(_phases(text), running=frozenset({"B.2"}), slots=8)) == []
    assert _ids(ready_tasks(_phases(text), running=frozenset(), slots=8)) == ["A.2"]


def _ready_rows(text: str) -> dict[str, str]:
    """The ``--ready`` rows keyed by task id."""
    args = argparse.Namespace(assume_done="", running="", blocked="", slots=8)
    rows = _cmd_ready(text.splitlines(keepends=True), args).splitlines()
    return {row.split("TASK=")[1].split()[0]: row for row in rows}


def test_ready_row_flags_stack_only_for_a_task_that_drives_the_eval_stack() -> None:
    stack = ROADMAP.replace("Deps: A.1\n", "Deps: A.1\nValidation: `bash scripts/eval_stack_at.sh HEAD --reset`.\n")
    assert "STACK=1" in _ready_rows(stack)["A.2"]
    assert "STACK=0" in _ready_rows(ROADMAP)["A.2"]


def test_a_ledger_only_task_is_exclusive_but_does_not_need_the_gpu() -> None:
    row = _ready_rows(_all_but_last_done())["A.5"]
    assert "EXCLUSIVE=1" in row
    assert "STACK=0" in row


def test_nothing_starts_beside_a_running_exclusive_task() -> None:
    text = _all_but_last_done()
    assert ready_tasks(_phases(text), running=frozenset({"A.5"}), slots=8) == []


def test_lint_is_clean_on_a_well_formed_roadmap() -> None:
    errors, _warnings = lint_deps(_phases(), ROADMAP.splitlines(keepends=True))
    assert errors == []


def test_lint_fails_an_open_task_without_a_deps_line() -> None:
    text = ROADMAP.replace("Deps: none\n- [ ] **B.2**", "- [ ] **B.2**")
    errors, _ = lint_deps(_phases(text), text.splitlines(keepends=True))
    assert any("B.1" in e and "Deps:" in e for e in errors)


def test_lint_exempts_done_tasks() -> None:
    text = ROADMAP.replace("Deps: none\n- [ ] **A.2**", "- [ ] **A.2**")
    errors, _ = lint_deps(_phases(text), text.splitlines(keepends=True))
    assert errors == []


def test_lint_fails_an_unknown_dependency() -> None:
    text = ROADMAP.replace("Deps: A.3a", "Deps: Z.9")
    errors, _ = lint_deps(_phases(text), text.splitlines(keepends=True))
    assert any("Z.9" in e for e in errors)


def test_lint_fails_a_cycle() -> None:
    text = ROADMAP.replace("Deps: none\n- [ ] **A.3b**", "Deps: A.3b\n- [ ] **A.3b**")
    errors, _ = lint_deps(_phases(text), text.splitlines(keepends=True))
    assert any("cycle" in e for e in errors)


def test_lint_warns_on_a_hidden_dependency_on_a_new_file() -> None:
    text = ROADMAP.replace("Deps: A.3a", "Deps: none")
    _, warnings = lint_deps(_phases(text), text.splitlines(keepends=True))
    assert any("A.3b" in w and "src/base.py" in w for w in warnings)


def test_a_task_without_files_conflicts_with_everything() -> None:
    text = ROADMAP.replace("Files: `src/z.py`.\n", "")
    assert "B.2" not in _ids(ready_tasks(_phases(text), running=frozenset({"A.2"}), slots=8))


def test_a_directory_named_without_a_slash_holds_its_files() -> None:
    text = ROADMAP.replace("Files: `src/z.py`.", "Files: `src/pkg`.").replace("Files: `src/b.py`; tests", "Files: `src/pkg/b.py`; tests")
    assert "B.2" not in _ids(ready_tasks(_phases(text), running=frozenset({"A.2"}), slots=8))
