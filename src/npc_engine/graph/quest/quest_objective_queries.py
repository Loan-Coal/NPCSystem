"""
Layer: graph
Purpose: One Cypher query that says whether a quest objective is met (DEC-384).
Does NOT: call LLMs or decide quest status.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

from neo4j import AsyncTransaction
from pydantic import BaseModel, ConfigDict

_CYPHER_OBJECTIVE_MET = """
MATCH (s:QuestState {id: $state_id})
RETURN coalesce(CASE $objective_type
  WHEN 'deliver' THEN EXISTS { (:Character {id: $player_id})-[:OWNS]->(:Item {id: $target_id}) }
  WHEN 'visit' THEN EXISTS { (:Character {id: $player_id})-[:LOCATED_AT]->(:Location {id: $target_id}) }
    OR EXISTS { MATCH (:Character {id: $player_id})-[w:WAS_AT]->(:Location {id: $target_id})
                WHERE w.departed_at_tick >= s.accepted_at_tick }
  WHEN 'talk' THEN EXISTS { MATCH (:Character {id: $target_id})-[r:RELATES_TO]->(:Character {id: $player_id})
                            WHERE r.last_updated_at >= s.accepted_at }
  WHEN 'kill' THEN EXISTS { (:Character {id: $target_id, is_active: false}) }
END, false) AS met
"""


class ObjectiveCheck(BaseModel):
    """One objective to test: its id, type and target node id."""

    model_config = ConfigDict(frozen=True)

    objective_id: str
    objective_type: Literal["deliver", "visit", "talk", "kill"]
    target_id: str


async def find_unmet_objectives(
    tx: AsyncTransaction, *, quest_id: str, player_id: str, objectives: Sequence[ObjectiveCheck]
) -> list[str]:
    """Return the ids of unmet objectives, in order."""
    state_id = f"{quest_id}:{player_id}"
    unmet: list[str] = []
    for obj in objectives:
        result = await tx.run(
            _CYPHER_OBJECTIVE_MET,
            state_id=state_id,
            player_id=player_id,
            objective_type=obj.objective_type,
            target_id=obj.target_id,
        )
        row = await result.single()
        if row is None or not row["met"]:
            unmet.append(obj.objective_id)
    return unmet
