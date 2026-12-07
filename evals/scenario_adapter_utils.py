"""
Layer: evals (eval harness — not part of src/)
Purpose: Tiny shared helpers for the scenario_adapters* modules — a timestamp
         helper and a 2xx status check, kept out of both adapter modules so
         neither imports from the other.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone

import httpx

GRAPH_PREFIX: str = "/v1/graph"
ADMIN_PREFIX: str = "/v1/admin"
ADMIN_BASE_URL: str = os.getenv("NPC_ADMIN_URL", "http://localhost:8081")


def now_iso() -> str:
    """Return the current UTC timestamp in ISO-8601 form."""
    return datetime.now(timezone.utc).isoformat()


def is_ok(resp: httpx.Response) -> bool:
    """Return True for any 2xx HTTP status."""
    return 200 <= resp.status_code < 300
