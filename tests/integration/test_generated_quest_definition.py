"""
Layer: tests/integration
Purpose: Verifies that a quest created by QuestGenerationEngine with a stub LLM stores
    a parseable QuestDefinition in the graph, and that the definition is readable back
    with the correct objectives and rewards.
Does NOT: test LLM calls; uses a synchronous stub returning pre-canned fills.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from npc_engine.config import Settings
from npc_engine.engines.quest.quest_definition import QuestDefinition
from npc_engine.engines.quest_generation.quest_generation_engine import QuestGenerationEngine
from npc_engine.engines.quest_generation.template_loader import load_templates
from npc_engine.graph.infra.db import GraphDB
from npc_engine.graph.repositories.quest_generation_repository import (
    Neo4jQuestGenerationRepository,
)
from npc_engine.graph.quest.quest_node_service import get_quest

_TEMPLATES_DIR = (
    Path(__file__).resolve().parent.parent.parent
    / "src" / "npc_engine" / "prompts" / "quest_generation" / "templates"
)
_PROMPTS_DIR = (
    Path(__file__).resolve().parent.parent.parent
    / "src" / "npc_engine" / "prompts" / "quest_generation"
)


def _make_graph_db() -> GraphDB:
    """Return a GraphDB wired to the eval-stack Neo4j, or skip if env vars are absent."""
    uri = os.getenv("NEO4J_URI")
    user = os.getenv("NEO4J_USER")
    password = os.getenv("NEO4J_PASSWORD")
    if not uri or not user or not password:
        pytest.skip("NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD required for integration tests")
    settings = Settings(
        API_KEY_SECRET="local_dev_secret_change_this_2026",
        NEO4J_URI=uri,
        NEO4J_USER=user,
        NEO4J_PASSWORD=password,
    )
    return GraphDB(settings)


def _ids(*names: str) -> dict[str, str]:
    """Return {name: '<name>-<8 hex>'} unique per test run."""
    suffix = uuid4().hex[:8]
    return {name: f"{name}-{suffix}" for name in names}


@pytest.mark.asyncio
async def test_generated_quest_definition_roundtrip() -> None:
    """Quest created via engine has a definition readable back from the graph."""
    graph_db = _make_graph_db()
    ids = _ids("giver", "item", "world")

    seed_cypher = """
    CREATE (:Character {id: $giver, name: 'Merchant Bob', archetype: 'merchant'})
    CREATE (:Item {id: $item, name: 'Iron Sword'})
    CREATE (:WorldState {
        id: $world, epoch: 'age_of_war', day: 1,
        quest_generation_rate: 1.0, active_conditions: '[]', faction_standings: '{}'
    })
    """
    cleanup_cypher = "MATCH (n) WHERE n.id IN $ids DETACH DELETE n"

    await graph_db.connect()
    try:
        async with graph_db.get_session() as session:
            result = await session.run(seed_cypher, **ids)
            await result.consume()

        repo = Neo4jQuestGenerationRepository(graph_db)

        templates = load_templates(_TEMPLATES_DIR)
        fetch_item = next(t for t in templates if t.id == "fetch_item_v1")

        llm_client = MagicMock()
        llm_client.generate_structured = AsyncMock(
            side_effect=[
                {"item": ids["item"]},
                {"description": "Retrieve the sword.", "npc_plea": "Please!"},
            ]
        )

        engine = QuestGenerationEngine(
            llm_client=llm_client,
            templates=[fetch_item],
            prompts_dir=_PROMPTS_DIR,
            quest_gen_repo=repo,
            slot_validation_repo=repo,
        )

        result_quest = await engine.generate(quest_giver_id=ids["giver"])

        async with graph_db.get_session() as session:
            quest_row = await get_quest(session, quest_id=result_quest.quest_id)

        assert quest_row is not None
        raw_definition: str | None = quest_row.get("definition")
        assert raw_definition, "definition must be stored on the Quest node"

        definition = QuestDefinition.model_validate_json(raw_definition)
        assert definition.title == "Fetch Item"
        assert len(definition.objectives) == 1
        obj = definition.objectives[0]
        assert obj.objective_type == "deliver"
        assert obj.target_id == ids["item"]
        assert definition.deliver_to_id == ids["giver"]
        assert definition.currency_reward == 10

    finally:
        async with graph_db.get_session() as session:
            await session.run(cleanup_cypher, ids=list(ids.values()))
        await graph_db.close()
