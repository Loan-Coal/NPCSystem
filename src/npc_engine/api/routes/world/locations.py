"""
Module: locations
Layer: api
Purpose: HTTP routes for Location node hierarchy — PART_OF containment edge admin writes.
Does NOT: perform authentication or validate auth scopes directly.
Dependencies: graph.location_writer, api.dependencies.get_db_session
Dependencies injected: AsyncSession (via FastAPI Depends).
Used by: npc_engine.main (registered at admin_prefix)
"""

from __future__ import annotations

from typing import Any

from neo4j import AsyncSession
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from npc_engine.api.dependencies import get_db_session
from npc_engine.api.helpers import OkEnvelope, ok_response
from npc_engine.graph.location.location_writer import write_part_of
from npc_engine.utils.logging import get_logger

logger = get_logger(__name__)

# Redacted, stable client detail (L8-02): never echo str(exc), which carries the
# caller-supplied ids/internal context. The real message is logged server-side.
_INVALID_PART_OF_DETAIL = "A location cannot be PART_OF itself"

# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------


class CreatePartOfRequest(BaseModel):
    """Request body for creating a PART_OF containment edge."""

    parent_id: str = Field(..., min_length=1, description="ID of the parent Location node.")
    hierarchy_level: int = Field(
        ...,
        ge=0,
        le=4,
        description="Depth level: 0=venue, 1=district, 2=city, 3=region, 4=world.",
    )

    model_config = ConfigDict(frozen=True)


# ---------------------------------------------------------------------------
# Router — admin writes registered at admin_prefix in main.py
# ---------------------------------------------------------------------------

admin_router = APIRouter(prefix="/locations", tags=["location-hierarchy-admin"])


# ---------------------------------------------------------------------------
# Admin write routes
# ---------------------------------------------------------------------------


@admin_router.post("/{child_id}/part_of", response_model=OkEnvelope[dict[str, Any]])
async def create_part_of(
    child_id: str,
    body: CreatePartOfRequest,
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Create or update a PART_OF containment edge from child to parent.

    Uses MERGE — calling this endpoint multiple times with the same
    (child_id, parent_id) pair is idempotent.

    Args:
        child_id: ID of the child Location node (the contained location).
        body: parent_id and hierarchy_level.

    Returns:
        Envelope confirming the edge was written.

    Raises:
        HTTPException 400: If child_id equals parent_id.
    """
    try:
        await write_part_of(
            session,
            child_id=child_id,
            parent_id=body.parent_id,
            hierarchy_level=body.hierarchy_level,
        )
    except ValueError as exc:
        logger.info("location_part_of_invalid", extra={"error": str(exc)})
        raise HTTPException(status_code=400, detail=_INVALID_PART_OF_DETAIL) from exc
    return ok_response({"child_id": child_id, "parent_id": body.parent_id})


