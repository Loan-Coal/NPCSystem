"""
test_check_api_doc.py - Behaviour of the generated route tables in docs/API.md (T46.1).

Does NOT: start a server.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI, WebSocket

from scripts.gates.check_api_doc import (
    MarkerError,
    RouteRow,
    collect_routes,
    main,
    missing_and_extra,
    render_table,
    replace_section,
)

ROWS = [RouteRow("GET", "/v1/a", "Read a."), RouteRow("POST", "/v1/b", "Write b.")]


def _doc(public: list[RouteRow], admin: list[RouteRow] | None = None) -> str:
    """Build a document holding both marker pairs."""
    return (
        "# API\n\n## Routes\n\n"
        f"<!-- routes:public start -->\n{render_table(public)}\n<!-- routes:public end -->\n\n"
        f"<!-- routes:admin start -->\n{render_table(admin or [])}\n<!-- routes:admin end -->\n"
    )


def test_collect_routes_lists_ws_sorts_and_skips_docs_routes() -> None:
    """WS routes appear with method WS, docs routes are left out, order is path then method."""
    app = FastAPI()

    @app.post("/z")
    def z() -> None:
        """Zed.

        More detail.
        """

    @app.get("/z")
    def z_get() -> None:
        """Zed read."""

    @app.get("/a")
    def a() -> None:
        """Alpha."""

    @app.websocket("/ws")
    async def ws(sock: WebSocket) -> None:
        """Stream."""

    rows = collect_routes(app)

    assert rows == [
        RouteRow("GET", "/a", "Alpha."),
        RouteRow("WS", "/ws", "Stream."),
        RouteRow("GET", "/z", "Zed read."),
        RouteRow("POST", "/z", "Zed."),
    ]


def test_render_table_has_one_line_per_route() -> None:
    """Each route shows its method, path and summary in the table."""
    table = render_table(ROWS)

    assert "/v1/b" in table and "POST" in table and "Write b." in table
    assert len([ln for ln in table.splitlines() if "/v1/" in ln]) == 2


def test_up_to_date_section_has_no_drift() -> None:
    """A document rendered from the rows reports nothing missing or extra."""
    assert missing_and_extra(_doc(ROWS), "public", ROWS) == ([], [])


def test_missing_route_is_reported() -> None:
    """A route the app serves but the doc lacks is listed as missing."""
    missing, extra = missing_and_extra(_doc(ROWS[:1]), "public", ROWS)

    assert missing == ["POST /v1/b"]
    assert extra == []


def test_extra_route_is_reported() -> None:
    """A route in the doc that the app does not serve is listed as extra."""
    missing, extra = missing_and_extra(_doc(ROWS), "public", ROWS[:1])

    assert missing == []
    assert extra == ["POST /v1/b"]


@pytest.mark.parametrize("marker", ["<!-- routes:public start -->", "<!-- routes:public end -->"])
def test_missing_marker_is_an_error(marker: str) -> None:
    """Dropping either marker raises instead of silently passing."""
    text = _doc(ROWS).replace(marker, "")

    with pytest.raises(MarkerError):
        missing_and_extra(text, "public", ROWS)
    with pytest.raises(MarkerError):
        replace_section(text, "public", ROWS)


def test_replace_section_fixes_drift_and_keeps_the_rest() -> None:
    """Replacing rewrites only the named section, and the result then compares clean."""
    text = _doc([], [RouteRow("GET", "/v1/admin/x", "X.")]).replace("# API", "# API\n\nkeep me")

    updated = replace_section(text, "public", ROWS)

    assert missing_and_extra(updated, "public", ROWS) == ([], [])
    assert missing_and_extra(updated, "admin", [RouteRow("GET", "/v1/admin/x", "X.")]) == ([], [])
    assert "keep me" in updated


def test_main_compare_exits_1_and_names_the_route(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """With no flag a stale document exits 1 and prints the missing route; it is not modified."""
    monkeypatch.setattr("scripts.gates.check_api_doc.app_tables", lambda: {"public": ROWS, "admin": []})
    doc = tmp_path / "API.md"
    doc.write_text(_doc(ROWS[:1]), encoding="utf-8")

    assert main(["--doc", str(doc)]) == 1
    assert "POST /v1/b" in capsys.readouterr().out
    assert doc.read_text(encoding="utf-8") == _doc(ROWS[:1])


def test_main_update_writes_then_compare_passes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """--update rewrites the tables; a following comparison exits 0."""
    monkeypatch.setattr("scripts.gates.check_api_doc.app_tables", lambda: {"public": ROWS, "admin": []})
    doc = tmp_path / "API.md"
    doc.write_text(_doc([]), encoding="utf-8")

    assert main(["--doc", str(doc), "--update"]) == 0
    assert main(["--doc", str(doc)]) == 0


def test_main_missing_marker_exits_nonzero(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A document without markers fails the comparison."""
    monkeypatch.setattr("scripts.gates.check_api_doc.app_tables", lambda: {"public": ROWS, "admin": []})
    doc = tmp_path / "API.md"
    doc.write_text("# API\n", encoding="utf-8")

    assert main(["--doc", str(doc)]) != 0


def test_real_api_doc_matches_the_live_apps() -> None:
    """docs/API.md lists exactly the routes the public and admin apps serve."""
    assert main([]) == 0
