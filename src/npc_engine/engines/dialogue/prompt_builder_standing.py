"""
Module: prompt_builder_standing
Layer: engines
Purpose: Derive the unified STANDING tone line for the dialogue prompt by combining
         the personal relation edge with a faction reputation nudge (DEC-358).
Does NOT: call the LLM, perform I/O, or mutate state — a pure string transform.
Dependencies injected: None (pure function over json + derive_standing + nudge_standing).
Used by: npc_engine.engines.dialogue.prompt_builder.build_dialogue_prompt
"""

from __future__ import annotations

import json

from npc_engine.engines.relationship.standing import (
    Standing,
    derive_standing,
    nudge_standing,
)


def build_standing_line(serialized_context: str) -> str:
    """Derive the ``STANDING=<band>`` prompt line from relation scalars and faction reputation.

    Computes a base Standing from ``player_relation.trust/fear/affection`` (NEUTRAL when
    the edge or any scalar is absent), then nudges it one step based on the strongest
    faction reputation entry in ``player_reputation`` (DEC-358).

    Args:
        serialized_context: Compact JSON context string from the context builder.
    Returns:
        ``"STANDING=<band>\\n"`` always — NEUTRAL is the default when no data is present.
    """
    try:
        ctx = json.loads(serialized_context)
    except (json.JSONDecodeError, ValueError):
        return f"STANDING={Standing.NEUTRAL.value}\n"

    base = _base_standing(ctx)
    faction_standing = _dominant_faction_standing(ctx)
    final = nudge_standing(base=base, faction_standing=faction_standing)
    return f"STANDING={final.value}\n"


def _base_standing(ctx: dict) -> Standing:
    relation = ctx.get("player_relation")
    if not isinstance(relation, dict):
        return Standing.NEUTRAL
    trust = relation.get("trust")
    fear = relation.get("fear")
    affection = relation.get("affection")
    if trust is None or fear is None or affection is None:
        return Standing.NEUTRAL
    return derive_standing(trust=int(trust), fear=int(fear), affection=int(affection))


def _dominant_faction_standing(ctx: dict) -> int | None:
    reputation = ctx.get("player_reputation")
    if not isinstance(reputation, list) or not reputation:
        return None
    best = max(
        (r for r in reputation if isinstance(r, dict)),
        key=lambda r: abs(int(r.get("standing", 0))),
        default=None,
    )
    if best is None:
        return None
    standing = best.get("standing")
    return int(standing) if standing is not None else None
