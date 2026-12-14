#!/usr/bin/env python
"""
Layer: scripts (dev tooling)
Purpose: Keep the route tables in docs/API.md generated from the live public and admin
         apps, so the document cannot list routes that do not exist (T46.1).
Does NOT: describe request or response bodies, or run as a `make check` prerequisite.
"""

from __future__ import annotations

import argparse
import inspect
import re
import sys
from pathlib import Path
from typing import Any, NamedTuple, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DOC = REPO_ROOT / "docs" / "API.md"
_SKIPPED_PATHS = frozenset({"/openapi.json", "/docs", "/redoc", "/docs/oauth2-redirect"})
_ROW = re.compile(r"^\|\s*([A-Z]+)\s*\|\s*`([^`]+)`\s*\|")
_METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE", "WS"})


class MarkerError(ValueError):
    """Raised when a routes:<name> start/end marker is missing."""


class RouteRow(NamedTuple):
    """One documented route."""

    method: str
    path: str
    summary: str


def _summary(endpoint: Any) -> str:
    """Return the first docstring line of a handler, or an empty string."""
    doc = inspect.getdoc(endpoint) or ""
    return doc.splitlines()[0].strip() if doc else ""


def collect_routes(app: Any) -> list[RouteRow]:
    """Return the app's documented routes, sorted by path then method."""
    from fastapi.routing import APIRoute, APIWebSocketRoute

    rows: set[RouteRow] = set()
    for route in app.routes:
        if route.path in _SKIPPED_PATHS:
            continue
        if isinstance(route, APIRoute):
            for method in route.methods - {"HEAD", "OPTIONS"}:
                rows.add(RouteRow(method, route.path, _summary(route.endpoint)))
        elif isinstance(route, APIWebSocketRoute):
            rows.add(RouteRow("WS", route.path, _summary(route.endpoint)))
    return sorted(rows, key=lambda r: (r.path, r.method))


def render_table(rows: Sequence[RouteRow]) -> str:
    """Render rows as a Markdown table."""
    lines = ["| Method | Path | Summary |", "|---|---|---|"]
    for row in rows:
        lines.append(f"| {row.method} | `{row.path}` | {row.summary.replace('|', chr(92) + '|')} |")
    return "\n".join(lines)


def app_tables() -> dict[str, list[RouteRow]]:
    """Build the public and admin apps and return rows keyed 'public' and 'admin'."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from api_contract_extractor import build_app

    public = build_app()
    from npc_engine.api.router_registry import build_admin_app
    from npc_engine.config import get_settings

    admin = build_admin_app(get_settings())
    return {"public": collect_routes(public), "admin": collect_routes(admin)}


def _span(text: str, name: str) -> tuple[int, int]:
    """Return the (start, end) offsets of the body between a marker pair."""
    start_marker = f"<!-- routes:{name} start -->"
    end_marker = f"<!-- routes:{name} end -->"
    start = text.find(start_marker)
    end = text.find(end_marker)
    if start < 0 or end < 0 or end < start:
        raise MarkerError(f"missing or misordered markers for routes:{name}")
    return start + len(start_marker), end


def missing_and_extra(text: str, name: str, rows: Sequence[RouteRow]) -> tuple[list[str], list[str]]:
    """Return ('METHOD path' missing from the doc, extra in the doc) for one marker pair."""
    start, end = _span(text, name)
    documented = set()
    for line in text[start:end].splitlines():
        match = _ROW.match(line)
        if match and match.group(1) in _METHODS:
            documented.add(f"{match.group(1)} {match.group(2)}")
    served = {f"{r.method} {r.path}" for r in rows}
    return sorted(served - documented), sorted(documented - served)


def replace_section(text: str, name: str, rows: Sequence[RouteRow]) -> str:
    """Return text with the named marker pair's body replaced by the rendered table."""
    start, end = _span(text, name)
    return text[:start] + "\n" + render_table(rows) + "\n" + text[end:]


def main(argv: Sequence[str] | None = None) -> int:
    """Compare (exit 1 on drift) or, with --update, write; --doc PATH overrides docs/API.md."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--update", action="store_true", help="rewrite the tables in place")
    parser.add_argument("--doc", type=Path, default=DEFAULT_DOC)
    args = parser.parse_args(list(argv) if argv is not None else [])
    text = args.doc.read_text(encoding="utf-8")
    tables = app_tables()
    print("check-api-doc:")
    try:
        if args.update:
            for name, rows in tables.items():
                text = replace_section(text, name, rows)
            args.doc.write_text(text, encoding="utf-8")
            print("  updated")
            return 0
        drift = False
        for name, rows in tables.items():
            missing, extra = missing_and_extra(text, name, rows)
            for route in missing:
                print(f"  MISSING ({name}) {route}")
            for route in extra:
                print(f"  EXTRA ({name}) {route}")
            drift = drift or bool(missing or extra)
    except MarkerError as exc:
        print(f"  FAIL - {exc}")
        return 1
    if drift:
        print("  FAIL - run `make generate-api-doc`.")
        return 1
    print("  OK - docs/API.md matches the live routes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
