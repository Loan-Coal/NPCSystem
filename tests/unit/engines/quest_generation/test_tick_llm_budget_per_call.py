"""
Module: test_tick_llm_budget_per_call
Layer: tests/unit
Purpose: RED anchor for T29.2a — per-tick quest LLM cap must be enforced per backend
         call, not per trigger invocation.  Seven triggers that each make 2 LLM calls
         (14 total) must be capped at QUEST_TRIGGER_MAX_LLM_INVOCATIONS_PER_TICK=10.
Does NOT: perform I/O, touch Neo4j, or use a real LLM.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from npc_engine.config import QUEST_TRIGGER_MAX_LLM_INVOCATIONS_PER_TICK
from npc_engine.engines.quest_generation.need_quest_trigger import NeedQuestTrigger
from npc_engine.engines.quest_generation.quest_generation_engine import QuestGenerationEngine
from npc_engine.engines.quest_generation.slot_models import (
    CompletionTemplate,
    ObjectiveTemplate,
    QuestTemplateRecord,
    SlotDefinition,
)
from npc_engine.engines.quest_generation.tick_llm_budget import TickLLMBudget

_TICK_ID: int = 1
_PROMPTS_DIR: Path = (
    Path(__file__).resolve().parent.parent.parent.parent.parent
    / "src" / "npc_engine" / "prompts" / "quest_generation"
)

# Seven triggers × 2 LLM calls each (1 slot-fill success + 1 flavor) = 14 total.
# Against a cap of 10, the fixed code must emit at most 10 actual LLM calls.
_N_NEEDS: int = 7
_CALLS_PER_INVOCATION: int = 2  # slot-fill succeeds on first try + flavor


def _make_template() -> QuestTemplateRecord:
    """Minimal template with one required item slot."""
    return QuestTemplateRecord(
        id="fetch_item_v1",
        name="Fetch Item",
        archetype="guard_captain",
        severity=20,
        slot_definitions=(SlotDefinition(name="item", node_type="item", required=True),),
        description_template="Retrieve {item}.",
        reward_template="10 gold",
        completion=CompletionTemplate(
            objectives=(ObjectiveTemplate(
                objective_id="deliver_item",
                objective_type="deliver",
                target_slot="item",
            ),),
            deliver_to_giver=True,
            currency_reward=10,
        ),
    )


def _make_quest_gen_repo() -> Any:
    """Mock graph port supplying valid candidates so slot-fill succeeds on first try."""
    repo = MagicMock()
    repo.get_world_state_day_and_rate = AsyncMock(return_value=(1, 1.0))
    repo.get_world_state_context = AsyncMock(return_value={"epoch": "war", "active_conditions": []})
    repo.get_character_info = AsyncMock(return_value=("guard_captain", "Sorn"))
    repo.get_giver_context = AsyncMock(return_value={
        "goals": [], "beliefs": [], "mood": "neutral", "mood_intensity": 0,
        "needs": [], "inventory": [], "location": "barracks", "faction": [],
    })
    # item-001 satisfies the item slot; label "Item" matches node_type "item".
    repo.get_candidate_ids_by_label = AsyncMock(return_value=["item-001"])
    repo.check_node_labels = AsyncMock(return_value=["Item"])
    repo.get_template_skill_requirements = AsyncMock(return_value=[])
    repo.check_skill_threshold = AsyncMock(return_value=True)
    repo.create_quest = AsyncMock()
    repo.record_causation = AsyncMock()
    return repo


def _make_llm_mock(call_counter: list[int]) -> Any:
    """Mock LLM that succeeds on first slot-fill try and returns valid flavor text.

    Returns ``{"item": "item-001"}`` for slot-fill calls (schema has no ``npc_plea``)
    and ``{"description": "...", "npc_plea": "..."}`` for flavor calls.  Each call
    increments ``call_counter[0]`` regardless of which kind it is.
    """
    async def _generate_structured(
        prompt: str,
        schema: dict[str, Any],
        max_tokens: int,
        system: str = "",
    ) -> dict[str, Any]:
        call_counter[0] += 1
        if "npc_plea" in str(schema):  # flavor call
            return {"description": "Fetch the item.", "npc_plea": "Please help me!"}
        return {"item": "item-001"}  # slot-fill call — valid fill, no retries

    mock_llm = MagicMock()
    mock_llm.generate_structured = _generate_structured
    return mock_llm


def _make_need_trigger_repo(n: int) -> Any:
    """Mock NeedTriggerGraphPort returning n needs with distinct character IDs."""
    needs = [
        {"character_id": f"npc-{i:03d}", "kind": "food", "level": 10}
        for i in range(n)
    ]
    repo = MagicMock()
    repo.get_all_needs_below_threshold = AsyncMock(return_value=needs)
    repo.has_draft_quest = AsyncMock(return_value=False)
    return repo


@pytest.mark.asyncio
async def test_per_tick_llm_cap_is_per_call_not_per_invocation() -> None:
    """Seven triggers making 2 LLM calls each (14 total) must not exceed the cap of 10.

    Before T29.2a the budget was checked once per trigger invocation, so 7 invocations
    consumed 7 of the 10 invocation slots and each made 2 backend calls → 14 total.
    After T29.2a the budget is checked per backend call so only 10 calls go through.

    RED: 14 <= 10 is False — fails with the per-invocation implementation.
    GREEN: 10 <= 10 is True — passes with the per-call implementation.
    """
    call_counter: list[int] = [0]
    mock_llm = _make_llm_mock(call_counter)
    repo = _make_quest_gen_repo()

    budget = TickLLMBudget(max_invocations=QUEST_TRIGGER_MAX_LLM_INVOCATIONS_PER_TICK)

    gen_engine = QuestGenerationEngine(
        llm_client=mock_llm,
        templates=[_make_template()],
        prompts_dir=_PROMPTS_DIR,
        quest_gen_repo=repo,
        slot_validation_repo=repo,
        llm_budget=budget,
    )

    trigger = NeedQuestTrigger(
        generation_engine=gen_engine,
        need_trigger_repo=_make_need_trigger_repo(_N_NEEDS),
        llm_budget=budget,
    )

    await trigger.run_tick(tick_id=_TICK_ID)

    total = call_counter[0]
    assert total <= QUEST_TRIGGER_MAX_LLM_INVOCATIONS_PER_TICK, (
        f"Backend LLM calls this tick: {total}; cap: {QUEST_TRIGGER_MAX_LLM_INVOCATIONS_PER_TICK}. "
        f"With {_N_NEEDS} triggers × {_CALLS_PER_INVOCATION} calls each = "
        f"{_N_NEEDS * _CALLS_PER_INVOCATION} desired calls, the per-call budget must enforce "
        f"the ceiling at {QUEST_TRIGGER_MAX_LLM_INVOCATIONS_PER_TICK} actual backend calls "
        "(T29.2a). Currently the budget is checked per invocation, not per backend call."
    )
