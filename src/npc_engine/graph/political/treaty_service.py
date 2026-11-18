"""
Module: treaty_service
Layer: graph
Purpose: Create, read, expire, and break Treaty nodes with mechanical condition checking.
Does NOT: call LLMs directly (LLM eval is delegated to the caller engine).
Dependencies injected: AsyncSession.
Dependencies: graph.treaty_queries
Used by: npc_engine.api.routes.treaties (read path only; writer engine removed T3.2)
"""

from __future__ import annotations

import json
import uuid
from typing import Any, Literal

from neo4j import AsyncSession
from pydantic import BaseModel

from npc_engine.graph.political.treaty_queries import (
    CYPHER_CREATE_BOUND_BY,
    CYPHER_CREATE_TREATY,
    CYPHER_SET_TREATY_STATUS,
    get_active_treaties,
)


# ---------------------------------------------------------------------------
# Treaty condition model
# ---------------------------------------------------------------------------


class TreatyCondition(BaseModel):
    """A single mechanical condition within a treaty."""

    type: Literal["no_attack", "tribute", "military_support", "non_interference"]
    target_faction_id: str | None = None
    amount: int | None = None
    interval_ticks: int | None = None


# ---------------------------------------------------------------------------
# Service functions
# ---------------------------------------------------------------------------


async def create_treaty(
    session: AsyncSession,
    *,
    parties: list[str],
    terms_narrative: str,
    terms_conditions: list[TreatyCondition],
    signed_at_tick: int,
    expires_at_tick: int | None = None,
    binding_event_id: str | None = None,
) -> str:
    """Create a Treaty node and BOUND_BY edges for each party.

    Args:
        session: Active Neo4j async session.
        parties: List of faction IDs that sign the treaty.
        terms_narrative: Free-text description of treaty terms.
        terms_conditions: Structured list of mechanical conditions.
        signed_at_tick: Game tick when the treaty was signed.
        expires_at_tick: Optional expiry tick.
        binding_event_id: Optional event node that triggered the treaty.

    Returns:
        ID of the newly created Treaty node.
    """
    treaty_id = str(uuid.uuid4())
    conditions_json = json.dumps([c.model_dump() for c in terms_conditions])
    await session.run(
        CYPHER_CREATE_TREATY,
        id=treaty_id,
        terms_narrative=terms_narrative,
        terms_conditions=conditions_json,
        signed_at_tick=signed_at_tick,
        expires_at_tick=expires_at_tick,
        binding_event_id=binding_event_id,
    )
    for faction_id in parties:
        await session.run(
            CYPHER_CREATE_BOUND_BY,
            faction_id=faction_id,
            treaty_id=treaty_id,
            role="signatory",
        )
    return treaty_id


async def get_active_treaties_svc(
    session: AsyncSession,
    faction_id: str,
) -> list[dict[str, Any]]:
    """Return active treaties for a faction.

    Args:
        session: Active Neo4j async session.
        faction_id: ID of the Faction node.

    Returns:
        List of treaty dicts.
    """
    return await get_active_treaties(session, faction_id=faction_id)


async def expire_treaty(
    session: AsyncSession,
    treaty_id: str,
    tick: int,
) -> None:
    """Set a treaty's status to 'expired'.

    Args:
        session: Active Neo4j async session.
        treaty_id: ID of the Treaty node.
        tick: Current game tick (unused in write but kept for auditability).
    """
    await session.run(CYPHER_SET_TREATY_STATUS, treaty_id=treaty_id, status="expired")


async def break_treaty(
    session: AsyncSession,
    *,
    treaty_id: str,
    breaking_faction_id: str,
    tick: int,
) -> None:
    """Set a treaty's status to 'broken'.

    Args:
        session: Active Neo4j async session.
        treaty_id: ID of the Treaty node.
        breaking_faction_id: ID of the faction that broke the treaty.
        tick: Current game tick.
    """
    await session.run(CYPHER_SET_TREATY_STATUS, treaty_id=treaty_id, status="broken")


