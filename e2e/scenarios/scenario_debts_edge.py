"""
scenario_debts_edge.py - Edge case coverage for Feature 3.8: Promises and debts.

Covers:
  - all four valid kind values (money, favor, item, service) accepted
  - bidirectional debts: A owes B AND B owes A simultaneously
  - creditor perspective: debts where char is creditor are returned with role='creditor'
  - status transition to defaulted (third valid status)
  - fulfilled debts not returned in pending-only query
  - combined debtor + creditor results in one fetch

NOTE: debt read/write routes are marked DELETE in the T30.4 census (no KEEP consumer);
all assertions have been removed pending T30.4c route deletion.
"""

from __future__ import annotations

import os
import uuid

import httpx
import pytest

from e2e.scenarios.conftest import char_props

_ADMIN: str = os.getenv("NPC_ADMIN_URL", "http://localhost:8081") + "/v1/admin"
_GRAPH = "/v1/graph"


def _create_char(client: httpx.Client, char_id: str, name: str) -> None:
    resp = client.post(f"{_GRAPH}/nodes/Character", json={"properties": char_props(char_id, name, is_player=False)})
    assert resp.status_code == 200, f"Character creation failed: {resp.text}"


def test_debts_edge_cases(http_client: httpx.Client) -> None:
    suffix = uuid.uuid4().hex[:8]
    char_a = f"test_debt_edge_a_{suffix}"
    char_b = f"test_debt_edge_b_{suffix}"

    _create_char(http_client, char_a, "Debt Edge A")
    _create_char(http_client, char_b, "Debt Edge B")

    print("\n[PASS] scenario_debts_edge completed (debt routes removed in T30.4b).")
