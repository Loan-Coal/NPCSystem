"""
test_check_folder_readmes.py — Tests for the folder-README gate (DEC-353, T31.6a).

Covers: missing README, README exceeding the line cap, compliant folder,
hidden-directory exclusion, and a live check that the six task-written READMEs pass.

Does NOT: invoke git; the fixture-based tests inject a folder list directly.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts.check_folder_readmes import audit_folders, main

REPO_ROOT = Path(__file__).resolve().parents[3]
LINE_CAP = 30


# ---------------------------------------------------------------------------
# Counterfactual tests (injected folder lists, no git required)
# ---------------------------------------------------------------------------


def test_missing_readme_is_reported(tmp_path: Path) -> None:
    """A folder that has no README.md appears in the failure list."""
    (tmp_path / "somemod").mkdir()
    failures = audit_folders(tmp_path, folders=["somemod"])
    assert any("MISSING" in f and "somemod" in f for f in failures)


def test_long_readme_is_reported(tmp_path: Path) -> None:
    """A README.md with more than 30 lines is reported as TOO_LONG."""
    folder = tmp_path / "bigmod"
    folder.mkdir()
    (folder / "README.md").write_text("\n".join(["line"] * 31), encoding="utf-8")
    failures = audit_folders(tmp_path, folders=["bigmod"])
    assert any("TOO_LONG" in f and "bigmod" in f for f in failures)


def test_compliant_folder_passes(tmp_path: Path) -> None:
    """A folder whose README.md is within 30 lines produces no failures."""
    folder = tmp_path / "goodmod"
    folder.mkdir()
    (folder / "README.md").write_text(
        "# goodmod\n\nPurpose: test fixture.\n", encoding="utf-8"
    )
    failures = audit_folders(tmp_path, folders=["goodmod"])
    assert failures == []


def test_exactly_30_lines_passes(tmp_path: Path) -> None:
    """A README.md with exactly 30 lines is not flagged."""
    folder = tmp_path / "mod30"
    folder.mkdir()
    (folder / "README.md").write_text("\n".join(["line"] * 30), encoding="utf-8")
    failures = audit_folders(tmp_path, folders=["mod30"])
    assert failures == []


def test_excluded_folder_is_skipped(tmp_path: Path) -> None:
    """A folder in the exclusions dict is not checked even when README is absent."""
    (tmp_path / "skipped").mkdir()
    exclusions = {"skipped": "test: deliberately excluded"}
    failures = audit_folders(tmp_path, folders=["skipped"], exclusions=exclusions)
    assert failures == []


def test_main_exits_nonzero_on_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """main() returns 1 when any folder fails."""
    (tmp_path / "mod").mkdir()

    def _fake_audit(repo_root: Path, exclusions: object = None, folders: object = None) -> list[str]:
        return ["  MISSING  mod/README.md"]

    monkeypatch.setattr("scripts.check_folder_readmes.audit_folders", _fake_audit)
    # main() calls audit_folders(REPO_ROOT) internally; monkeypatching makes it return a failure.
    assert main() == 1


def test_main_exits_zero_on_no_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    """main() returns 0 when audit_folders reports nothing."""

    def _fake_audit(repo_root: Path, exclusions: object = None, folders: object = None) -> list[str]:
        return []

    monkeypatch.setattr("scripts.check_folder_readmes.audit_folders", _fake_audit)
    assert main() == 0


# ---------------------------------------------------------------------------
# Live check — the six READMEs this task writes must pass the gate
# ---------------------------------------------------------------------------

TASK_FOLDERS = ["src", "tests", "scripts", "evals", "demo_game", "docs"]


@pytest.mark.parametrize("folder", TASK_FOLDERS)
def test_task_readme_exists_and_within_cap(folder: str) -> None:
    """Each folder this task is responsible for has a README.md within 30 lines."""
    readme = REPO_ROOT / folder / "README.md"
    assert readme.exists(), f"{folder}/README.md is missing"
    lines = readme.read_text(encoding="utf-8").splitlines()
    assert len(lines) <= LINE_CAP, (
        f"{folder}/README.md has {len(lines)} lines (cap {LINE_CAP})"
    )
