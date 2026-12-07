"""
test_interaction_phase1.py - Unit tests for the action_resolver: proposal types
pass through; unknown types coerce to none.

Does NOT: write to graph, call the engine API, or touch Pygame.
"""

from __future__ import annotations

import pytest

from npc_engine.engines.dialogue.action_resolver import resolve_action, ALLOWED_ACTIONS
from npc_engine.engines.dialogue.dialogue_models import ActionModel


# ---------------------------------------------------------------------------
# action_resolver: new proposal types allowed
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("action_type", ["propose_trade", "propose_quest", "claim_completion"])
def test_resolve_action_allows_proposal_kinds(action_type: str) -> None:
    action = ActionModel(type=action_type, target_id="node_123", parameters={"x": 1})
    resolved = resolve_action(action)
    assert resolved.type == action_type
    assert resolved.target_id == "node_123"


def test_resolve_action_coerces_unknown_to_none() -> None:
    # ActionModel enforces a Literal type at construction; we bypass validation
    # here to test the coercion branch in resolve_action directly.
    action = ActionModel.model_construct(type="explode", target_id=None, parameters={})
    resolved = resolve_action(action)
    assert resolved.type == "none"


def test_allowed_actions_contains_new_types() -> None:
    assert "propose_trade" in ALLOWED_ACTIONS
    assert "propose_quest" in ALLOWED_ACTIONS
    assert "claim_completion" in ALLOWED_ACTIONS

