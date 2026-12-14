"""Layer: tests.

Purpose: pin the 0.2.0 release text: changelog entry, package version, API stability prose.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def _changelog_lines() -> list[str]:
    """Return the changelog lines."""
    return (REPO / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()


def _section_020() -> list[str]:
    """Return the lines of the 0.2.0 section, heading included."""
    lines = _changelog_lines()
    start = next((i for i, ln in enumerate(lines) if ln.startswith("## [0.2.0]")), None)
    assert start is not None, "CHANGELOG.md has no 0.2.0 section"
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## [")), len(lines))
    return lines[start:end]


def test_changelog_has_exactly_one_020_heading_dated() -> None:
    """One `## [0.2.0] - YYYY-MM-DD` heading exists."""
    headings = [ln for ln in _changelog_lines() if ln.startswith("## [0.2.0]")]
    assert len(headings) == 1
    assert re.fullmatch(r"## \[0.2.0\] - \d{4}-\d{2}-\d{2}", headings[0])


def test_changelog_020_sits_between_unreleased_and_010() -> None:
    """The 0.2.0 entry follows [Unreleased] and precedes [0.1.0]."""
    order = [ln.split("]")[0] for ln in _changelog_lines() if ln.startswith("## [")]
    assert order.index("## [Unreleased") < order.index("## [0.2.0") < order.index("## [0.1.0")


def test_changelog_020_is_at_most_40_lines_and_not_empty() -> None:
    """The entry is a real body of at most 40 lines."""
    body = [ln for ln in _section_020()[1:] if ln.strip()]
    assert len(body) >= 5
    assert len(_section_020()) <= 40


def test_changelog_020_names_action_route_and_limits() -> None:
    """The entry names /v1/action and lists known limits."""
    text = "\n".join(_section_020())
    assert "/v1/action" in text
    assert re.search(r"(?i)limit", text)


def test_changelog_020_drops_stale_action_limit() -> None:
    """The 0.1.0 claim that /v1/action does nothing is not repeated in 0.2.0."""
    assert "does nothing yet" not in "\n".join(_section_020())


def test_pyproject_version_is_020() -> None:
    """The package version is 0.2.0."""
    data = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    assert data["project"]["version"] == "0.2.0"


def test_api_stability_no_longer_names_old_quest_routes() -> None:
    """API_STABILITY.md drops the quest-offer exception and the /v1/action caveat."""
    text = (REPO / "docs" / "API_STABILITY.md").read_text(encoding="utf-8")
    assert "/v1/quest/offer" not in text
    assert "/v1/quest/{quest_id}/choose" not in text
    assert "not usable before 0.2.0" not in text
