"""
test_old_quest_path_removed.py - /v1/action is the only quest path; the old offer/choose path is gone.

Does NOT: test the action route's behaviour.
"""

from __future__ import annotations

import importlib
import importlib.util
from pathlib import Path

import pytest

pytest.importorskip("neo4j")

from fastapi.routing import APIRoute

from npc_engine.main import create_app

DELETED_MODULES = [
    "npc_engine.api.routes.quest.quest",
    "npc_engine.api.helpers.action_helpers",
    "npc_engine.engines.quest.quest_reward_router",
    "npc_engine.engines.interaction.quest_handler",
    "npc_engine.engines.interaction.quest_verifier",
    "npc_engine.graph.repositories.quest_reward_repository",
    "npc_engine.graph.quest.quest_verification_queries",
]


def _schema(path: Path) -> None:
    path.write_text('schema_version: "1.0"\ncore_types: {}\nenum_extensions: {}\n', encoding="utf-8")


@pytest.fixture
def route_table(monkeypatch, tmp_path: Path) -> set[tuple[str, str]]:
    """(method, path) pairs registered by create_app."""
    schema = tmp_path / "game_schema.yaml"
    _schema(schema)
    monkeypatch.setenv("API_KEY_SECRET", "local_dev_secret_change_this_2026")
    monkeypatch.setenv("GAME_SCHEMA_PATH", str(schema))
    from npc_engine.config import get_settings

    get_settings.cache_clear()
    app = create_app()
    return {(m, r.path) for r in app.routes if isinstance(r, APIRoute) for m in r.methods}


def test_old_quest_routes_are_not_registered(route_table: set[tuple[str, str]]) -> None:
    """POST /v1/quest/offer and /v1/quest/{id}/choose no longer exist."""
    assert ("POST", "/v1/quest/offer") not in route_table
    assert ("POST", "/v1/quest/{quest_id}/choose") not in route_table


def test_surviving_quest_paths_are_registered(route_table: set[tuple[str, str]]) -> None:
    """The action route and the player quest list remain."""
    assert ("POST", "/v1/action") in route_table
    assert ("GET", "/v1/player/{player_id}/quests") in route_table


@pytest.mark.parametrize("module", DELETED_MODULES)
def test_deleted_module_is_not_importable(module: str) -> None:
    """Each module the old path owned is gone."""
    assert importlib.util.find_spec(module) is None


def test_chain_resolver_has_no_resolve_or_choose() -> None:
    """QuestChainResolver keeps its class but loses resolve and choose."""
    from npc_engine.engines.quest.quest_chain_resolver import QuestChainResolver

    assert not hasattr(QuestChainResolver, "resolve")
    assert not hasattr(QuestChainResolver, "choose")
