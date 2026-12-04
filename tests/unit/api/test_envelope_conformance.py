"""
Module: test_envelope_conformance
Layer: api
Purpose: Conformance test — every HTTP route's response_model must be OkEnvelope[...].
         Migration completed by T32.3b1–T32.3c (DEC-337).
Does NOT: test route behaviour, middleware, or auth.
"""

from __future__ import annotations

from fastapi.routing import APIRoute

from npc_engine.api.helpers.route_helpers import OkEnvelope
from npc_engine.main import create_app


def _is_ok_envelope(response_model: object) -> bool:
    """Return True when response_model is OkEnvelope or a parameterised subclass."""
    if response_model is None:
        return False
    try:
        return isinstance(response_model, type) and issubclass(response_model, OkEnvelope)
    except TypeError:
        return False


def test_all_http_routes_use_ok_envelope() -> None:
    """Every HTTP route's response_model must be OkEnvelope[...].

    All routes were migrated by T32.3b1–T32.3c. Any regression is a bug.
    """
    app = create_app()
    offenders: list[str] = []

    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        for method in sorted(route.methods or ()):
            if not _is_ok_envelope(route.response_model):
                offenders.append(f"  {method} {route.path} → {route.response_model}")

    assert not offenders, (
        "Routes missing OkEnvelope[...] response_model:\n" + "\n".join(offenders)
    )
