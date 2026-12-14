"""Layer: tests.

Purpose: pin the T46.6 release-proof evidence file: six PASS steps, no FAIL, no secret.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
EVIDENCE = "planning/evidence/T46.6_release_proof.txt"


def _text() -> str:
    """Return the evidence file text."""
    return (REPO / EVIDENCE).read_text(encoding="utf-8")


def test_evidence_is_committed() -> None:
    """Git tracks the evidence file."""
    out = subprocess.run(
        ["git", "ls-files", EVIDENCE], cwd=REPO, check=True, capture_output=True, text=True
    ).stdout
    assert out.strip() == EVIDENCE


def test_six_pass_lines_and_no_fail() -> None:
    """Exactly six lines say PASS and none says FAIL."""
    lines = _text().splitlines()
    assert sum("PASS" in ln for ln in lines) == 6
    assert not any("FAIL" in ln for ln in lines)


def test_each_step_is_recorded_as_pass() -> None:
    """Steps 1 to 6 each carry their own PASS line."""
    text = _text()
    for step in range(1, 7):
        assert re.search(rf"(?im)^.*\bstep\s*{step}\b.*\bPASS\b", text), f"step {step} has no PASS line"


def test_evidence_names_stack_sha_and_commands() -> None:
    """The file records the stack sha and the key commands run."""
    text = _text()
    assert re.search(r"\b[0-9a-f]{7,40}\b", text), "no stack sha"
    for needle in ("demo-run-live", "mira_innkeeper", "no-such-model:1b", "captain_sorn"):
        assert needle in text, needle


def test_evidence_holds_no_api_key() -> None:
    """No API key value or key header is written in the file."""
    text = _text()
    assert not re.search(r"(?i)(x-api-key|api[_-]?key)\s*[:=]\s*\S{8,}", text)
    assert not re.search(r"\bsk-[A-Za-z0-9_-]{16,}", text)
