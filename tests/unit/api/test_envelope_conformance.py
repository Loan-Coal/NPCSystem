"""
Module: test_envelope_conformance
Layer: api
Purpose: Conformance test — every HTTP route's response_model must be OkEnvelope[...].
         Routes not yet migrated are listed in ENVELOPE_ALLOWLIST (DEC-337, T32.3a).
         T32.3b1–T32.3b3 and T32.3c empty the list.
Does NOT: test route behaviour, middleware, or auth.
"""

from __future__ import annotations

import pytest
from fastapi.routing import APIRoute

from npc_engine.api.helpers.route_helpers import OkEnvelope
from npc_engine.main import create_app

# (method, path) pairs whose response_model is not yet OkEnvelope[...].
# T32.3b1 empties the GET entries; T32.3b2/T32.3b3 empty the POST entry; T32.3c deletes this.
ENVELOPE_ALLOWLIST: frozenset[tuple[str, str]] = frozenset(
    {
        ("POST", "/v1/dialogue"),
        ("GET", "/v1/dialogue/pending"),
        ("GET", "/v1/npc/{npc_id}/emotion"),
    }
)


def _is_ok_envelope(response_model: object) -> bool:
    """Return True when response_model is OkEnvelope or a parameterised subclass."""
    if response_model is None:
        return False
    try:
        return isinstance(response_model, type) and issubclass(response_model, OkEnvelope)
    except TypeError:
        return False


def test_all_http_routes_use_ok_envelope() -> None:
    """Every HTTP route's response_model must be OkEnvelope[...] unless allowlisted.

    With an empty ENVELOPE_ALLOWLIST the test fails and prints the offending routes,
    giving a clear migration target. T32.3b1–T32.3c empty the list.
    """
    app = create_app()
    offenders: list[str] = []

    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        for method in sorted(route.methods or ()):
            if (method, route.path) in ENVELOPE_ALLOWLIST:
                continue
            if not _is_ok_envelope(route.response_model):
                offenders.append(f"  {method} {route.path} → {route.response_model}")

    assert not offenders, (
        "Routes missing OkEnvelope[...] response_model "
        "(add to ENVELOPE_ALLOWLIST or fix):\n" + "\n".join(offenders)
    )
