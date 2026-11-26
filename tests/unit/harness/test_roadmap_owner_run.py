"""Tests for the roadmap's owner-run marker and the long-run lint.

An ``Owner-run:`` line names a command only the owner runs (a multi-hour judge batch) and
the evidence files that run produces. The loop must STOP before spawning a session while any
evidence file is missing or untracked — on 2026-11-26 a T31.4c session backgrounded the
mixtral judge, ended its turn, and the run died 11 records in. The lint is the other half:
an open task that asks for a long run without the marker reds ``make check``.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))

import roadmap_cursor  # noqa: E402
from _roadmap_cursor_core import (  # noqa: E402
    OwnerRun,
    find_task,
    long_run_findings,
    missing_evidence,
    parse_roadmap,
    verify,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
REAL_ROADMAP = REPO_ROOT / "planning" / "ROADMAP.md"

ROADMAP = (
    "<!-- LOOP:QUEUE start -->\n"
    "### Phase A\n"
    "- [ ] **A.1** Verify the tone evidence\n"
    "Owner-run: `make judge-agreement-run` evidence: `ev/tone.txt`\n"
    "Spec: the owner runs the full judge; this task only verifies.\n"
    "- [ ] **A.2** Verify two files\n"
    "Owner-run: `make judge-agreement-run` evidence: `ev/a.txt`, `ev/b.txt`\n"
    "- [ ] **A.3** plain work\n"
    "<!-- LOOP:QUEUE end -->\n"
)


def _lines(text: str = ROADMAP) -> list[str]:
    return text.splitlines(keepends=True)


def test_owner_run_line_is_parsed_into_command_and_evidence() -> None:
    task = find_task(parse_roadmap(_lines()), "A.2")
    assert task.owner_run == OwnerRun(command="make judge-agreement-run", evidence=("ev/a.txt", "ev/b.txt"))


def test_a_task_without_the_line_has_no_owner_run() -> None:
    assert find_task(parse_roadmap(_lines()), "A.3").owner_run is None


def test_an_owner_run_task_is_not_skippable() -> None:
    """Owner decision: stop, not skip — the task stays next in the queue."""
    assert find_task(parse_roadmap(_lines()), "A.1").skippable is False


def test_missing_evidence_lists_every_absent_path_in_order() -> None:
    run = OwnerRun(command="c", evidence=("x", "y", "z"))
    assert missing_evidence(run, frozenset({"y"})) == ("x", "z")
    assert missing_evidence(run, frozenset({"x", "y", "z"})) == ()


def test_verify_reports_a_malformed_owner_run_line() -> None:
    """A typo must not silently dispatch the task to a session that runs the judge."""
    bad = ROADMAP.replace("evidence: `ev/tone.txt`", "evidence ev/tone.txt")
    findings = verify(parse_roadmap(_lines(bad)), _lines(bad))
    assert any("A.1" in f and "Owner-run" in f for f in findings)


def test_lint_flags_a_long_run_without_the_marker() -> None:
    text = ROADMAP.replace(
        "- [ ] **A.3** plain work\n",
        "- [ ] **A.3** plain work\nValidation: `make check-judge-agreement`\n",
    )
    findings = long_run_findings(parse_roadmap(_lines(text)), _lines(text))
    assert len(findings) == 1
    assert "A.3" in findings[0] and "judge-agreement" in findings[0]


@pytest.mark.parametrize(
    "body",
    [
        "Spec: a full judge run over every record.\n",
        "Spec: start a batch run of the corpus.\n",
        "Spec: a full eval run against the stack.\n",
        "Spec: score it with mixtral:8x7b.\n",
    ],
)
def test_lint_flags_each_documented_pattern(body: str) -> None:
    text = ROADMAP.replace("- [ ] **A.3** plain work\n", f"- [ ] **A.3** plain work\n{body}")
    assert long_run_findings(parse_roadmap(_lines(text)), _lines(text))


def test_lint_allows_a_limited_sample_and_ignores_marked_and_done_tasks() -> None:
    text = ROADMAP.replace(
        "- [ ] **A.3** plain work\n",
        '- [ ] **A.3** plain work\n`make check-judge-agreement ARGS="--limit 5"`\n'
        "- [x] **A.4** done\nSpec: a full judge run.\n",
    )
    assert long_run_findings(parse_roadmap(_lines(text)), _lines(text)) == []


def test_the_real_roadmap_marks_t31_4c_and_d_as_owner_run() -> None:
    lines = REAL_ROADMAP.read_text(encoding="utf-8").splitlines(keepends=True)
    phases = parse_roadmap(lines)
    tone = find_task(phases, "T31.4c").owner_run
    rest = find_task(phases, "T31.4d").owner_run
    assert tone is not None and rest is not None
    assert tone.command == rest.command == "make judge-agreement-run"
    assert tone.evidence == ("planning/evidence/T31.4_agreement_tone_judge.txt",)
    assert rest.evidence == (
        "planning/evidence/T31.4_agreement_affirms_judge.txt",
        "planning/evidence/T31.4_agreement_commits_judge.txt",
    )


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A throwaway git repo holding ROADMAP at ``plan/ROADMAP.md``."""
    _git(tmp_path, "init", "-q")
    (tmp_path / "plan").mkdir()
    (tmp_path / "plan" / "ROADMAP.md").write_text(ROADMAP, encoding="utf-8")
    monkeypatch.setenv("ROADMAP_FILE", str(tmp_path / "plan" / "ROADMAP.md"))
    return tmp_path


def test_cli_owner_run_check_exits_3_and_names_the_command_when_evidence_is_missing(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (repo / "ev").mkdir()
    (repo / "ev" / "a.txt").write_text("done\n", encoding="utf-8")  # untracked = missing
    assert roadmap_cursor.main(["--owner-run-check", "A.2"]) == 3
    out = capsys.readouterr().out
    assert out.splitlines()[0] == "owner run needed: make judge-agreement-run"
    assert "ev/a.txt" in out and "ev/b.txt" in out


def test_cli_owner_run_check_exits_0_once_every_file_is_tracked(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (repo / "ev").mkdir()
    for name in ("a.txt", "b.txt"):
        (repo / "ev" / name).write_text("status: complete\nkappa: 0.41\n", encoding="utf-8")
    _git(repo, "add", "ev")
    assert roadmap_cursor.main(["--owner-run-check", "A.2"]) == 0
    assert roadmap_cursor.main(["--owner-run-check", "A.3"]) == 0


def test_cli_owner_run_check_treats_a_tracked_file_without_the_complete_line_as_missing(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The owner's command writes `status: complete` first; anything else is not done."""
    (repo / "ev").mkdir()
    (repo / "ev" / "a.txt").write_text("status: complete\n", encoding="utf-8")
    (repo / "ev" / "b.txt").write_text("status: partial\n", encoding="utf-8")
    _git(repo, "add", "ev")
    assert roadmap_cursor.main(["--owner-run-check", "A.2"]) == 3
    out = capsys.readouterr().out
    assert "ev/b.txt" in out and "ev/a.txt" not in out


def test_cli_lint_long_runs_exits_1_with_a_finding(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    roadmap = repo / "plan" / "ROADMAP.md"
    roadmap.write_text(ROADMAP.replace("plain work", "plain work, a batch run"), encoding="utf-8")
    assert roadmap_cursor.main(["--lint-long-runs"]) == 1
    assert "A.3" in capsys.readouterr().err


def test_cli_owner_run_check_accepts_the_judge_writers_real_evidence(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Writer/reader contract: the judge's evidence opens with a `#` header line, then
    `status: complete`. On 2026-11-26 the gate read only line 1 and refused all three
    committed, complete evidence files, so the loop would have stopped at T31.4c."""
    sys.path.insert(0, str(REPO_ROOT))
    from evals.check_judge_agreement import AgreementReport
    from evals.judge_agreement_run import render_evidence

    (repo / "ev").mkdir()
    for name in ("a", "b"):
        report = AgreementReport(judge=name, n_total=2, n_infra_failure=0, n_scored=2, agreement=1.0, kappa=None)
        (repo / "ev" / f"{name}.txt").write_text(render_evidence(report, ["git_head: abc"]), encoding="utf-8")
    _git(repo, "add", "ev")
    assert roadmap_cursor.main(["--owner-run-check", "A.2"]) == 0
    assert capsys.readouterr().out.strip() == "OWNER_RUN=evidence-present"
