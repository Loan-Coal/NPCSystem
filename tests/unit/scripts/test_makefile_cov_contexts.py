"""
Module: tests.unit.scripts.test_makefile_cov_contexts
Layer: tests
Purpose: Pin that every test path named in a Makefile COV_*_CONTEXTS list exists.
Dependencies: pathlib, re
Used by: make test (pytest discovery)

WHY THIS FILE EXISTS
The coverage slice floors (test-cov-v13, test-cov-evals) count only lines covered by
the tests their COV_*_CONTEXTS list names. `coverage report --contexts` treats a
regex that matches nothing as no error: it silently contributes zero lines. T34.2
(d9dc08d3) deleted tests/unit/config/test_schema_resolvers.py but left it in
COV_V13_CONTEXTS, so the v13 slice dropped to 78.82% and the overnight loop went red
at T2 with no hint that a stale context was the cause (ISSUE-412). This test makes
the rot visible at T1, naming the missing path.
"""

from __future__ import annotations

import re
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[3]
_CONTEXTS_PATTERN = re.compile(r"^(COV_\w+_CONTEXTS)\s*:=\s*(.+)$", re.MULTILINE)
_EMPTY_CONTEXT = r"^\Z"


def _context_lists() -> dict[str, list[str]]:
    """Return each COV_*_CONTEXTS variable mapped to its comma-separated entries."""
    makefile_text = (_REPO_ROOT / "Makefile").read_text(encoding="utf-8")
    return {
        name: [entry.strip() for entry in value.split(",") if entry.strip()]
        for name, value in _CONTEXTS_PATTERN.findall(makefile_text)
    }


def test_the_makefile_declares_coverage_context_lists() -> None:
    """Guard against a vacuous pass: a renamed variable must not silence the check."""
    lists = _context_lists()
    assert "COV_V13_CONTEXTS" in lists
    assert "COV_EVALS_CONTEXTS" in lists


def test_every_coverage_context_path_exists() -> None:
    """RED anchor: COV_V13_CONTEXTS named test_schema_resolvers.py after T34.2 deleted it."""
    missing = [
        f"{name}: {entry}"
        for name, entries in _context_lists().items()
        for entry in entries
        if entry != _EMPTY_CONTEXT and not (_REPO_ROOT / entry.removeprefix("^")).exists()
    ]
    assert not missing, (
        "Makefile coverage contexts name paths that do not exist; their tests no longer "
        "count toward the slice floor:\n" + "\n".join(missing)
    )


def test_every_coverage_include_pattern_matches_a_file() -> None:
    """RED anchor: COV_V13_INCLUDE kept a pre-move embedding_reconciler path that matched nothing."""
    makefile_text = (_REPO_ROOT / "Makefile").read_text(encoding="utf-8")
    includes = re.findall(r"^(COV_\w+_INCLUDE)\s*:=\s*(.+)$", makefile_text, re.MULTILINE)
    assert includes, "no COV_*_INCLUDE variable found; the check would pass vacuously"
    unmatched = [
        f"{name}: {pattern}"
        for name, value in includes
        for pattern in (p.strip() for p in value.split(","))
        if pattern and not any(_REPO_ROOT.glob(pattern))
    ]
    assert not unmatched, (
        "Makefile coverage include patterns match no file, so they measure nothing:\n"
        + "\n".join(unmatched)
    )
