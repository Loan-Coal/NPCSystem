"""Layer: tests.

Purpose: pin the T45.15 live-check evidence for the action and quest integration tests.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
EVIDENCE = "planning/evidence/T45.15_live_check.txt"
SUMMARY = re.compile(r"^=*\s*(\d+ \w+(?:, \d+ \w+)*)\s+in [\d.]+s", re.MULTILINE)
TEST_FILES = (
    "test_action_move_integration.py",
    "test_action_quest_integration.py",
    "test_action_report_event_integration.py",
    "test_action_standing_integration.py",
    "test_action_trade_integration.py",
    "test_generated_quest_definition.py",
    "test_quest_completion_integration.py",
    "test_quest_objective_integration.py",
    "test_quest_repository_integration.py",
    "test_seeded_quest_fork.py",
)


def _text() -> str:
    """Return the evidence file text."""
    return (REPO / EVIDENCE).read_text(encoding="utf-8")


def _summary_counts() -> dict[str, int]:
    """Return the pytest summary line as {outcome: count}."""
    match = SUMMARY.search(_text())
    assert match, "no pytest summary line (e.g. '14 passed in 3.2s') in the evidence file"
    return {word: int(n) for n, word in (p.split(" ", 1) for p in match.group(1).split(", "))}


def test_evidence_is_committed() -> None:
    """Git tracks the evidence file."""
    out = subprocess.run(
        ["git", "ls-files", EVIDENCE], cwd=REPO, check=True, capture_output=True, text=True
    ).stdout
    assert out.strip() == EVIDENCE


def test_evidence_names_command_and_sha() -> None:
    """The evidence names every test file that ran and the commit it ran on."""
    text = _text()
    missing = [f for f in TEST_FILES if f"tests/integration/{f}" not in text]
    assert missing == []
    assert re.search(r"\b[0-9a-f]{7,40}\b", text), "no git sha in the evidence file"


def test_every_test_passed_with_none_skipped() -> None:
    """The pytest summary line counts passes only."""
    counts = _summary_counts()
    assert counts.get("passed", 0) > 0
    bad = {k: v for k, v in counts.items() if k not in ("passed", "warning", "warnings")}
    assert bad == {}
