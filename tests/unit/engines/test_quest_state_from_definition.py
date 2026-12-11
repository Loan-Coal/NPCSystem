"""
Unit tests for engines.quest.quest_definition.state_from_definition.

Does NOT: touch Neo4j.
"""

from __future__ import annotations

from npc_engine.engines.quest.models import QuestStatus
from npc_engine.engines.quest.quest_definition import QuestDefinition, state_from_definition


def _definition(**overrides: object) -> QuestDefinition:
    data: dict = {
        "title": "Deliver the seal",
        "objectives": [
            {"objective_id": "o1", "target_count": 3, "objective_type": "talk", "target_id": "npc-a"},
            {"objective_id": "o2", "target_count": 1, "objective_type": "visit", "target_id": "loc-b"},
        ],
        "item_rewards": [{"item_id": "sword", "quantity": 2}],
        "currency_reward": 40,
        "reward_source_id": "system",
        "deliver_to_id": "npc-c",
        "choices": [{"choice_id": "keep"}, {"choice_id": "sell"}],
    }
    return QuestDefinition.model_validate({**data, **overrides})


def test_state_from_definition_copies_every_definition_field() -> None:
    """Title, objectives, rewards, source, choices and delivery target come from the definition."""
    state = state_from_definition(
        quest_id="q1", player_id="p1", definition=_definition(), status=QuestStatus.ACCEPTED
    )

    assert (state.quest_id, state.player_id, state.status) == ("q1", "p1", QuestStatus.ACCEPTED)
    assert state.title == "Deliver the seal"
    assert [o.objective_id for o in state.objectives] == ["o1", "o2"]
    assert [(r.item_id, r.quantity) for r in state.item_rewards] == [("sword", 2)]
    assert state.currency_reward is not None and state.currency_reward.amount == 40
    assert state.reward_source_id == "system"
    assert state.deliver_to_id == "npc-c"
    assert [c.choice_id for c in state.choices] == ["keep", "sell"]
    assert state.rewards_applied is False


def test_state_from_definition_starts_every_objective_at_zero() -> None:
    """objective_progress has one zero entry per objective, whatever its target_count."""
    state = state_from_definition(
        quest_id="q1", player_id="p1", definition=_definition(), status=QuestStatus.OFFERED
    )
    assert state.objective_progress == {"o1": 0, "o2": 0}
    assert state.status == QuestStatus.OFFERED


def test_state_from_definition_without_currency_reward_has_none() -> None:
    """A definition with no currency reward yields currency_reward=None."""
    state = state_from_definition(
        quest_id="q1",
        player_id="p1",
        definition=_definition(currency_reward=None),
        status=QuestStatus.ACCEPTED,
    )
    assert state.currency_reward is None
