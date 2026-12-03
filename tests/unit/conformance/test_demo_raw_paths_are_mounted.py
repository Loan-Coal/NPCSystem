"""
Module: test_demo_raw_paths_are_mounted
Layer: tests/unit/conformance
Purpose: Every raw URL path a demo scene posts to directly (bypassing EngineClient) must be a
    route the app actually mounts.

DeterminismBeat posted to `/v1/batch/gossip_tick`, but the batch router is mounted under the
admin prefix, so ACT 8 died with HTTP 404 in the first live `make demo-run-live` (T2.4). Its
unit test imported the same constant it was checking, so it could never see the mismatch;
this test checks the constants against the real route table instead.

After T32.1d2, demo beats send admin-prefixed paths via _admin_client; the check now verifies
those paths are mounted on the admin app (not the public app).
"""

from __future__ import annotations
from unittest.mock import patch

import pytest

from demo_game.beats.determinism_beat import _GOSSIP_TICK_PATH
from demo_game.runners.run_scenes import _EVENT_TICK_PATH
from npc_engine.api.router_registry import build_admin_app
from npc_engine.config import Settings

_TEST_KEY = "local_dev_secret_change_this_2026"


def _admin_mounted_paths() -> set[str]:
    settings = Settings(API_KEY_SECRET=_TEST_KEY)
    with patch("npc_engine.api.router_registry.get_idempotency_service", return_value=None):
        admin_app = build_admin_app(settings)
    return {path for route in admin_app.routes if (path := getattr(route, "path", None))}


@pytest.mark.parametrize("raw_path", [_GOSSIP_TICK_PATH, _EVENT_TICK_PATH])
def test_demo_raw_path_is_a_mounted_route(raw_path: str) -> None:
    assert raw_path in _admin_mounted_paths(), f"demo posts to unmounted admin route {raw_path!r}"
