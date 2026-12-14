"""
test_docs_routes.py - Evidence checks that the prose docs match the code and docs/API.md.

Does NOT: start the engine, a gate or a test suite.

Dependencies injected: None.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PATH_RE = re.compile(r"/v1/[a-zA-Z0-9_/{}*-]+")
DOCS_WITH_PATHS = [
    "docs/ENGINES.md",
    "docs/DEMO_SCRIPT.md",
    "docs/INTEGRATION.md",
    "docs/ARCHITECTURE.md",
    "docs/overview.md",
    "docs/BUSINESS_REQUIREMENTS.md",
    "docs/DEMO.md",
    "README.md",
    "docker-compose.freeze.yml",
]
DEAD_ENGINES = ["Mood contagion", "Clique formation", "Skills & XP", "Deception", "Currency"]


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def _norm(path: str) -> str:
    return path.rstrip("/.,*-")


def _api_paths() -> set[str]:
    table_lines = [ln for ln in _read("docs/API.md").splitlines() if ln.startswith("|")]
    return {_norm(p) for ln in table_lines for p in PATH_RE.findall(ln)}


@pytest.mark.parametrize("rel", DOCS_WITH_PATHS)
def test_every_v1_path_is_in_the_api_tables(rel: str) -> None:
    """Each /v1/ path a doc names must be a route in the docs/API.md tables."""

    known = _api_paths()
    unknown = sorted({_norm(p) for p in PATH_RE.findall(_read(rel))} - known)

    assert unknown == [], f"{rel} names routes absent from docs/API.md: {unknown}"


@pytest.mark.parametrize("name", DEAD_ENGINES)
def test_engines_doc_has_no_row_for_a_deleted_engine(name: str) -> None:
    """ENGINES.md keeps no row for an engine with no directory under engines/."""

    rows = [ln for ln in _read("docs/ENGINES.md").splitlines() if ln.startswith("| **")]

    assert [ln for ln in rows if name.lower() in ln.split("|")[1].lower()] == []


def test_engines_doc_dead_engine_grep_count_is_zero() -> None:
    """The RED anchor: the three dead engine names no longer appear in ENGINES.md."""

    text = _read("docs/ENGINES.md")

    assert len(re.findall(r"Mood contagion|Clique formation|Skills & XP", text)) == 0


def test_engines_doc_quest_lifecycle_points_to_action_route() -> None:
    """The quest lifecycle row names POST /v1/action."""

    rows = [ln for ln in _read("docs/ENGINES.md").splitlines() if "uest lifecycle" in ln and ln.startswith("|")]

    assert rows, "no quest lifecycle row"
    assert all("POST /v1/action" in ln for ln in rows)


def test_engines_doc_chapter_row_says_no_route_reads_chapters() -> None:
    """The chapter row states that no route or client reads chapters today."""

    rows = [ln for ln in _read("docs/ENGINES.md").splitlines() if ln.startswith("| **Chapter")]

    assert rows, "no chapter row"
    assert all("no route or client reads chapters" in ln.lower() for ln in rows)


def test_freeze_compose_comment_uses_public_clock_route() -> None:
    """The freeze compose comment names POST /v1/clock/advance, not the admin path."""

    text = _read("docker-compose.freeze.yml")

    assert "POST /v1/clock/advance" in text
    assert "/v1/admin/clock/advance" not in text


def test_demo_script_act_table_lists_every_act_of_scenes() -> None:
    """Every ACT n announced by a SCENES cue in run.py has a row in the DEMO_SCRIPT act table."""

    source = _read("demo_game/runners/run.py")
    scenes_src = source[source.index("SCENES: list[Scene]"):source.index("class DemoRunner")]
    cue_acts = {int(n) for n in re.findall(r"(?:\[ACT |\"ACT )(\d+)", scenes_src)}
    table = _read("docs/DEMO_SCRIPT.md").split("## Act Structure", 1)[1].split("\n---", 1)[0]
    rows = {int(n) for n in re.findall(r"^\|\s*(\d+)\s*[—-]", table, flags=re.M)}

    assert cue_acts - rows == set(), f"acts missing from the table: {sorted(cue_acts - rows)}"
