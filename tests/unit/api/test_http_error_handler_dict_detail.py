"""
Layer: api
Purpose: Unit tests for _http_error_handler enriching dict-shaped HTTPException details
         into the canonical ErrorEnvelope code and details list.
Does NOT: test validation errors, graph outage, or content-rating handlers.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from npc_engine.api.errors.exception_handlers import register_exception_handlers
from npc_engine.api.helpers.route_helpers import error_response


def _app_with_route(detail: object, status: int = 409) -> FastAPI:
    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/boom")
    async def boom() -> None:
        raise HTTPException(status_code=status, detail=detail)

    return app


def _client(detail: object, status: int = 409) -> TestClient:
    return TestClient(_app_with_route(detail, status), raise_server_exceptions=False)


# --- RED anchor -----------------------------------------------------------

def test_error_response_list_detail_gives_two_details() -> None:
    """error_response shape with list detail must produce two ErrorDetail items."""
    resp = _client(error_response(error_code="X", message="m", detail=["a", "b"])).get("/boom")

    body = resp.json()["error"]
    assert body["code"] == "X"
    assert body["message"] == "m"
    assert len(body["details"]) == 2
    assert body["details"][0]["reason"] == "a"
    assert body["details"][1]["reason"] == "b"


# --- second dict shape (dialogue.py: {"code", "message"}) -----------------

def test_code_message_dict_detail_uses_code_field() -> None:
    """Dict detail with 'code' key must use that value, not http_NNN."""
    resp = _client({"code": "npc_not_found", "message": "NPC missing"}).get("/boom")

    body = resp.json()["error"]
    assert body["code"] == "npc_not_found"
    assert body["message"] == "NPC missing"
    assert body["details"] == []


# --- string detail --------------------------------------------------------

def test_string_detail_gives_one_error_detail() -> None:
    """error_response with a string detail must produce one ErrorDetail."""
    resp = _client(error_response(error_code="bad_state", message="oops", detail="reason here")).get("/boom")

    body = resp.json()["error"]
    assert body["code"] == "bad_state"
    assert body["message"] == "oops"
    assert len(body["details"]) == 1
    assert body["details"][0]["reason"] == "reason here"


# --- no detail field ------------------------------------------------------

def test_error_response_no_detail_gives_empty_details() -> None:
    """error_response without detail must produce empty details list."""
    resp = _client(error_response(error_code="gone", message="deleted")).get("/boom")

    body = resp.json()["error"]
    assert body["code"] == "gone"
    assert body["message"] == "deleted"
    assert body["details"] == []


# --- plain string exc.detail (existing behavior preserved) ----------------

def test_plain_string_detail_uses_http_code() -> None:
    """Non-dict detail keeps existing http_NNN code and string message."""
    resp = _client("simple string", status=403).get("/boom")

    body = resp.json()["error"]
    assert body["code"] == "http_403"
    assert body["message"] == "simple string"
    assert body["details"] == []
