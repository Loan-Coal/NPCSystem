"""
test_engine_registry.py - Guards EngineRegistry and TickScheduler.__init__ compactness.

Does NOT: open Neo4j, call an LLM, or perform real graph I/O.
"""
from __future__ import annotations

import ast
import inspect
import textwrap
import typing

import pytest

from npc_engine.scheduler.engine_registry import EngineRegistry
from npc_engine.scheduler.tick_scheduler import TickScheduler


def test_engine_registry_is_first_positional_param() -> None:
    """TickScheduler.__init__ must take EngineRegistry as its first positional parameter."""
    params = list(inspect.signature(TickScheduler.__init__).parameters.values())
    assert len(params) > 1, "TickScheduler.__init__ has no parameters besides self"
    second_param = params[1]
    assert second_param.name == "engines", (
        f"Expected first positional param to be 'engines', got '{second_param.name}'"
    )
    # from __future__ import annotations makes annotations strings; resolve them.
    hints = typing.get_type_hints(TickScheduler.__init__)
    assert hints.get("engines") is EngineRegistry, (
        f"Expected 'engines' param annotated EngineRegistry, got {hints.get('engines')!r}"
    )


def test_tick_scheduler_init_under_40_ast_statements() -> None:
    """TickScheduler.__init__ must have fewer than 40 AST statements."""
    src = textwrap.dedent(inspect.getsource(TickScheduler.__init__))
    stmts = len([n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.stmt)])
    assert stmts < 40, f"TickScheduler.__init__ has {stmts} AST statements; limit is 40"
