"""
Module: tests.unit.api.test_admin_app_port_t32
Layer: tests
Purpose: T32.1a/T32.1d1 RED anchors — verify that a second ASGI admin app can be built,
         serves admin routes, serves /server_ui, and that Settings.ADMIN_PORT defaults to 8081.
Does NOT: start Neo4j, Ollama, or any lifespan dependency.
Dependencies: fastapi.testclient, npc_engine.api.router_registry.build_admin_app,
              npc_engine.config.Settings
Used by: make test (pytest discovery)
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

pytest.importorskip("neo4j")

_TEST_KEY = "local_dev_secret_change_this_2026"
_AUTH_HEADER = {"Authorization": f"Bearer {_TEST_KEY}"}


def test_admin_port_default() -> None:
    """Settings.ADMIN_PORT must default to 8081 (DEC-330)."""
    from npc_engine.config import Settings

    settings = Settings(API_KEY_SECRET=_TEST_KEY)
    assert settings.ADMIN_PORT == 8081


def test_admin_app_serves_admin_route_with_valid_key() -> None:
    """TestClient on the admin app returns 200 for GET /v1/admin/system/engines."""
    from npc_engine.api.router_registry import build_admin_app
    from npc_engine.api.dependencies_engines import get_tick_scheduler
    from npc_engine.config import Settings

    settings = Settings(API_KEY_SECRET=_TEST_KEY)
    with patch("npc_engine.api.router_registry.get_idempotency_service", return_value=None):
        admin_app = build_admin_app(settings)

    admin_app.dependency_overrides[get_tick_scheduler] = lambda: SimpleNamespace(
        engine_status={}
    )

    client = TestClient(admin_app, raise_server_exceptions=False)
    response = client.get("/v1/admin/system/engines", headers=_AUTH_HEADER)
    assert response.status_code == 200


def test_admin_app_serves_server_ui() -> None:
    """TestClient on the admin app gets 200 for GET /server_ui/ (DEC-348, T32.1d1)."""
    from npc_engine.api.router_registry import build_admin_app
    from npc_engine.config import Settings

    settings = Settings(API_KEY_SECRET=_TEST_KEY)
    with patch("npc_engine.api.router_registry.get_idempotency_service", return_value=None):
        admin_app = build_admin_app(settings)

    client = TestClient(admin_app)
    response = client.get("/server_ui/")
    assert response.status_code == 200


def test_admin_app_serves_graph_node_route() -> None:
    """TestClient on the admin app gets a non-404 for GET /v1/graph/nodes/{node_type} (DEC-348)."""
    from npc_engine.api.router_registry import build_admin_app
    from npc_engine.config import Settings

    settings = Settings(API_KEY_SECRET=_TEST_KEY)
    with patch("npc_engine.api.router_registry.get_idempotency_service", return_value=None):
        admin_app = build_admin_app(settings)

    client = TestClient(admin_app, raise_server_exceptions=False)
    response = client.get("/v1/graph/nodes/Character", headers=_AUTH_HEADER)
    assert response.status_code != 404
