"""Layer: tests.

Purpose: pin the T49.4a census of the old judge machinery (one judge path, rule 7).
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
CENSUS = "planning/evidence/T49.4a_judging_census.txt"
VERDICTS = ("delete", "keep-and-edit", "halt")


def _git(*args: str) -> str:
    """Run git in the repo root and return stdout."""
    return subprocess.run(
        ["git", *args], cwd=REPO, check=True, capture_output=True, text=True
    ).stdout


def _hits() -> list[tuple[str, str]]:
    """Return (path, lineno) for every `judging` hit outside planning/."""
    out = _git("grep", "-n", "judging", "--", ".", ":!planning")
    pairs = []
    for line in out.splitlines():
        path, lineno, _ = line.split(":", 2)
        pairs.append((path, lineno))
    return pairs


def _census_lines() -> list[str]:
    """Return the census file's lines."""
    return (REPO / CENSUS).read_text(encoding="utf-8").splitlines()


def test_census_is_committed() -> None:
    assert _git("ls-files", CENSUS).strip() == CENSUS


def test_census_covers_every_grep_hit() -> None:
    text = "\n".join(_census_lines())
    missing = [f"{p}:{n}" for p, n in _hits() if f"{p}:{n}" not in text]
    assert missing == []


def test_census_lists_every_judging_package_file() -> None:
    text = "\n".join(_census_lines())
    files = _git("ls-files", "evals/judging").split()
    assert files, "evals/judging has no tracked files"
    assert [f for f in files if f not in text] == []


@pytest.mark.parametrize("prefix", ["src/", "e2e/"])
def test_engine_and_e2e_hits_are_halt(prefix: str) -> None:
    lines = _census_lines()
    for path, lineno in _hits():
        if not path.startswith(prefix):
            continue
        entry = [ln for ln in lines if f"{path}:{lineno}" in ln]
        assert entry, f"{path}:{lineno} not in census"
        assert all("halt" in ln for ln in entry), entry


def test_every_hit_line_has_a_verdict() -> None:
    lines = _census_lines()
    for path, lineno in _hits():
        entry = [ln for ln in lines if f"{path}:{lineno}" in ln]
        assert entry, f"{path}:{lineno} not in census"
        assert any(v in ln for ln in entry for v in VERDICTS), entry
