---
name: npc-documentation
description: NPC Engine docstring formats — module, function, class and __init__.py. Load before writing a new Python file or a new public function.
---

# NPC Engine — documentation

Binding (DEC-249). `planning/CLAUDE.md` names each rule in one line and points here.
Gated by `make check-docstrings`.

Documentation is mandatory. The `__init__.py` debugging incident happened because
this rule was implicit. It is explicit now.

### Every Python file requires:

1. **Module docstring** at the top, in this format:

```python
"""
Layer: <one of the 18 layers — see list below>
Purpose: One sentence describing what this module does.
Does NOT: (optional) one line naming a related concern this module deliberately excludes.
"""
```

The filename states the module name; the import block states its dependencies; "Used by" rots as callers change. Those fields are dropped (DEC-363).

Valid `Layer:` values (in dependency order, lowest rank first — from `scripts/check_layers.py`):

| Layer | Rank | Notes |
|---|---|---|
| `config` | 1 | settings, environment, schema loader |
| `common` | 1 | zero-dep shared utilities |
| `type_registry` | 1 | node/edge type contract system |
| `schema` | 1 | game schema loader |
| `utils` | 1 | error hierarchy + structured logging |
| `observability` | 1 | Prometheus rules, Grafana dashboard |
| `setup` | 1 | first-run bootstrap utilities |
| `graph` | 2 | Neo4j write operations, schema enforcement |
| `mutation` | 2 | relation delta validation + logging |
| `world` | 2 | world-state data model + time utils |
| `retrieval` | 3 | graph reader, vector store, context builder |
| `services` | 4 | shared domain operations |
| `cache` | 4 | in-process dialogue context cache |
| `engines` | 5 | domain logic, LLM orchestration, tick schedulers |
| `scheduler` | 5 | tick scheduler loop |
| `api` | 6 | HTTP routes, request/response models, auth middleware |
| `auth` | 6 | API-key authentication middleware |
| `data` | 6 | admin endpoint schemas + seeders |

2. **Function docstrings** on every public function (one-line is acceptable for
   simple functions; multi-line for anything with non-obvious behavior). Format:

```python
def my_function(arg: str) -> int:
    """One-line summary.

    Args:
        arg: Description.
    Returns:
        Description.
    Raises:
        SomeError: When this happens.
    """
```

3. **Class docstrings** on every class.

### `__init__.py` files

These count as files. They get a docstring too, even if they are empty re-exports.
Format:

```python
"""
Package: <name>
Layer: <layer>
Purpose: One sentence describing what this package contains.
Public surface: List the names re-exported from this package.
Does NOT: (optional) one line naming a related concern this package deliberately excludes.
"""
```

### What does NOT need documentation

- Private functions (leading underscore) with self-evident names. Leading-underscore
  functions are allowed to skip the docstring if and only if the function is shorter
  than 10 lines and the name is self-explanatory.
- Test functions (the test name is the documentation).
- Trivial property getters/setters.
- A function whose body is a single delegating call (the name and signature already document it).

If you are unsure whether a function needs a docstring, write one. The cost of a
one-line docstring is far less than the cost of forgetting one.
