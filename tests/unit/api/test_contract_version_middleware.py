"""
test_contract_version_middleware.py - Tests that every response carries X-Contract-Version
and that /health includes contract_version in its body.

Does NOT: exercise graph or LLM dependencies.

Dependencies injected: ContractVersionMiddleware constructor.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from npc_engine.api.contract_version_middleware import ContractVersionMiddleware
from npc_engine.api.routes.admin.system import router as system_router
from npc_engine.config import CONTRACT_VERSION


def _build_middleware_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(ContractVersionMiddleware)

    @app.get("/probe")
    async def _probe() -> dict:
        return {"ok": True}

    return app


def _build_health_app() -> FastAPI:
    app = FastAPI()
    app.include_router(system_router)
    return app


def test_every_response_carries_x_contract_version_header() -> None:
    """Any route's response must carry X-Contract-Version equal to CONTRACT_VERSION."""
    client = TestClient(_build_middleware_app())
    response = client.get("/probe")
    assert response.status_code == 200
    assert response.headers.get("X-Contract-Version") == str(CONTRACT_VERSION)


def test_health_body_carries_contract_version_field() -> None:
    """GET /health data payload must include contract_version matching CONTRACT_VERSION."""
    client = TestClient(_build_health_app())
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["data"]["contract_version"] == CONTRACT_VERSION


