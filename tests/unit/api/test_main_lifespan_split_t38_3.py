"""
test_main_lifespan_split_t38_3.py - Structural checks for lifespan after T38.3 split.

Verifies that the lifespan function is within DEC-335 limits after extraction of
_clear_singleton_caches, _connect_infrastructure, _warm_up_services,
_start_background_tasks, and _teardown helpers.

Does NOT: exercise runtime behaviour (covered by test_main_reconciler_lifespan.py).
"""

from __future__ import annotations

import ast
from pathlib import Path

_MAIN_PATH = Path(__file__).resolve().parents[3] / "src" / "npc_engine" / "main.py"
_STMT_LIMIT = 40
_DEPTH_LIMIT = 3


def _statement_count(source: str, func_name: str) -> int:
    """Return the AST statement count for a named function in source."""
    tree = ast.parse(source)
    return max(
        sum(isinstance(s, ast.stmt) for s in ast.walk(x)) - 1
        for x in ast.walk(tree)
        if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef)) and x.name == func_name
    )


def _nesting_depth(source: str, func_name: str) -> int:
    """Return the maximum control-flow nesting depth for a named function in source."""
    branch_nodes = (
        ast.If, ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith, ast.Try
    )

    def depth(node: ast.AST, k: int = 0) -> int:
        return max(
            [k]
            + [depth(c, k + isinstance(c, branch_nodes)) for c in ast.iter_child_nodes(node)]
        )

    tree = ast.parse(source)
    return max(
        depth(x)
        for x in ast.walk(tree)
        if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef)) and x.name == func_name
    )


def test_lifespan_statement_count_within_limit() -> None:
    """lifespan must have no more than 40 AST statements after the T38.3 split."""
    source = _MAIN_PATH.read_text(encoding="utf-8")
    count = _statement_count(source, "lifespan")
    assert count <= _STMT_LIMIT, (
        f"lifespan has {count} AST statements; limit is {_STMT_LIMIT}. "
        "Split helpers as described in T38.3."
    )


def test_lifespan_nesting_depth_within_limit() -> None:
    """lifespan control-flow nesting must be no deeper than 3 after the T38.3 split."""
    source = _MAIN_PATH.read_text(encoding="utf-8")
    d = _nesting_depth(source, "lifespan")
    assert d <= _DEPTH_LIMIT, (
        f"lifespan nesting depth is {d}; limit is {_DEPTH_LIMIT}. "
        "Split helpers as described in T38.3."
    )


def test_warm_up_services_statement_count_within_limit() -> None:
    """_warm_up_services must stay within the 40-statement limit after T42.4 additions."""
    source = _MAIN_PATH.read_text(encoding="utf-8")
    count = _statement_count(source, "_warm_up_services")
    assert count <= _STMT_LIMIT, (
        f"_warm_up_services has {count} AST statements; limit is {_STMT_LIMIT}."
    )


def test_warm_up_services_nesting_depth_within_limit() -> None:
    """_warm_up_services control-flow nesting must be no deeper than 3."""
    source = _MAIN_PATH.read_text(encoding="utf-8")
    d = _nesting_depth(source, "_warm_up_services")
    assert d <= _DEPTH_LIMIT, (
        f"_warm_up_services nesting depth is {d}; limit is {_DEPTH_LIMIT}."
    )
