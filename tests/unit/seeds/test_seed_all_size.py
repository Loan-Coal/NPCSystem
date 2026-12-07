"""
Module: test_seed_all_size
Layer: tests/unit/seeds
Purpose: Guards that seed_all in both main seeders is split to ≤40 AST statements (T38.5).
Dependencies: ast, pathlib
Used by: pytest tests/unit/seeds -q
"""

from __future__ import annotations

import ast
import pathlib

REPO = pathlib.Path(__file__).resolve().parents[3]


def _stmt_count(path: pathlib.Path, fn_name: str) -> int:
    """Return the AST statement count for fn_name in path."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return max(
        sum(isinstance(s, ast.stmt) for s in ast.walk(x)) - 1
        for x in ast.walk(tree)
        if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef)) and x.name == fn_name
    )


def test_seed_all_in_seed_py_is_at_most_40_statements() -> None:
    """seed.py:seed_all must be ≤40 AST statements (was 105)."""
    path = REPO / "demo_game" / "seeds" / "seed.py"
    assert _stmt_count(path, "seed_all") <= 40


def test_seed_all_in_seed_village_world_is_at_most_40_statements() -> None:
    """seed_village_world.py:seed_all must be ≤40 AST statements (was 45)."""
    path = REPO / "demo_game" / "seeds" / "worlds" / "seed_village_world.py"
    assert _stmt_count(path, "seed_all") <= 40
