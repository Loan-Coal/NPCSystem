"""
Module: tests.unit.scripts.test_check_rules
Layer: tests
Purpose: Unit tests for scripts/check_rules.py — verifies the R006 (function-length)
         gate uses AST-statement counting rather than physical-line counting so that
         functions with large docstrings are not falsely flagged.
Dependencies: pathlib, sys, pytest, check_rules
Used by: make test (pytest discovery)
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))

from check_rules import _oversized_functions  # noqa: E402

# ---------------------------------------------------------------------------
# RED anchor — must fail before check_rules.py is updated to use AST counting
# ---------------------------------------------------------------------------

_DOCSTRING_HEAVY_SRC = """\
def heavy_docstring_function(x: int) -> int:
    \"\"\"
    This function exists only to test the physical-vs-AST-statement rule.
    It has many docstring lines to inflate the physical line count
    beyond forty lines while keeping the actual statement count well below
    the threshold.

    Line 7.
    Line 8.
    Line 9.
    Line 10.
    Line 11.
    Line 12.
    Line 13.
    Line 14.
    Line 15.
    Line 16.
    Line 17.
    Line 18.
    Line 19.
    Line 20.
    Line 21.
    Line 22.
    Line 23.
    Line 24.
    Line 25.
    \"\"\"
    a = x + 1
    b = a * 2
    c = b - a
    d = c + x
    e = d * 3
    f = e + 1
    g = f - 1
    h = g * x
    i = h + 2
    j = i - 1
    k = j + a
    l = k * 2
    m = l - b
    n = m + 1
    return n
"""


def test_docstring_heavy_function_not_flagged_by_ast_gate() -> None:
    """42 physical lines, 16 AST statements — must not trigger R006.

    Before the fix: physical-line counting flags it (42 > 40).
    After the fix: AST-statement counting does not flag it (16 < 40).
    """
    violations = _oversized_functions(_DOCSTRING_HEAVY_SRC, "fake/module.py")
    assert violations == set(), f"unexpected R006 violation: {violations}"


# ---------------------------------------------------------------------------
# Companion: a function with many real statements IS still flagged
# ---------------------------------------------------------------------------

_MANY_STMTS_SRC = "\n".join(
    ["def many_statements(x: int) -> int:"]
    + [f"    v{i} = x + {i}" for i in range(45)]
    + ["    return x"]
)


def test_function_with_many_ast_statements_is_flagged() -> None:
    """A function whose body has 46 AST statements must trigger R006 after the fix."""
    violations = _oversized_functions(_MANY_STMTS_SRC, "fake/module.py")
    assert any("R006" in v for v in violations), (
        f"expected R006 violation for many-statement function, got: {violations}"
    )
