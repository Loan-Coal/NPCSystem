"""
Layer: test (unit)
Purpose: Pin which commit messages scripts/check_commit_msg.py refuses and which it lets through.
Does NOT: run git, or install a hook.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))

from check_commit_msg import main  # noqa: E402


def _check(tmp_path: Path, message: str) -> int:
    path = tmp_path / "COMMIT_EDITMSG"
    path.write_text(message, encoding="utf-8")
    return main([str(path)])


@pytest.mark.parametrize("line", [
    "Co-Authored-By: Claude Opus <noreply@example.com>",
    "co-authored-by: Someone <noreply@anthropic.com>",
    "Claude-Session: https://example.com/session/1",
    "Asked CLAUDE to write this",
    "Edit .claude/commands/expand-next.md",
    "Edit CLAUDE.md with claude",
])
def test_a_message_that_credits_or_names_the_assistant_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], line: str
) -> None:
    assert _check(tmp_path, f"feat: add a thing\n\n{line}\n") == 1
    assert line in capsys.readouterr().err


@pytest.mark.parametrize("message", [
    "docs: shorten planning/CLAUDE.md\n",
    "feat: add a thing\n\nCo-Authored-By: Sam <sam@example.com>\nLoop-Status: TASK_COMPLETE\n",
    "feat: add a thing\n# On branch claude/topic\n",  # git's own template comments
    "feat: add a thing\n# ------------------------ >8 ------------------------\n+claude\n",  # verbose diff
])
def test_an_ordinary_message_passes(tmp_path: Path, message: str) -> None:
    assert _check(tmp_path, message) == 0


def test_a_missing_file_is_an_error_not_a_pass(tmp_path: Path) -> None:
    assert main([str(tmp_path / "absent")]) == 2
