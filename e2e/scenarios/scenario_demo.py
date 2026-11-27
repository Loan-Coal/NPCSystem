"""
scenario_demo.py - Full Phase 3 story arc showcasing World Depth features.

Requires: running NPC Engine API server with seed data loaded (run `make seed-api` first).

Story arc:
  ACT 1 — Morning
    Aldric recalls his memory of the guild fire. His belief about the guild
    shapes his perspective.

  ACT 2 — Midday
    Sera's secret about the tunnel weighs on her. Her goal — gathering enough
    coin to leave — drives her.

  ACT 3 — Afternoon
    Mira's urgent goal (find the missing shipment, urgency=85) leads her to
    seek Garr.

NOTE: debt, items, and goal-status routes are marked DELETE in the T30.4 census;
ACT 4 assertions have been removed pending T30.4c route deletion.

Marks:
  @pytest.mark.demo    — run alone with `make scenario-demo`
"""

from __future__ import annotations

import os

import httpx
import pytest

_ADMIN: str = os.getenv("NPC_ADMIN_URL", "http://localhost:8081") + "/v1/admin"
_GRAPH = "/v1/graph"

_SEED_CHARS = {
    "npc_1": "Aldric",
    "npc_2": "Sera",
    "npc_3": "Mira",
    "npc_4": "Garr",
}

_WIDTH = 64


def _banner(title: str) -> None:
    print(f"\n{'═' * _WIDTH}")
    print(f"  {title}")
    print(f"{'═' * _WIDTH}\n")


def _narrate(text: str) -> None:
    print(f"  > {text}")


def _step(label: str, ok: bool, detail: str = "") -> None:
    sym = "✓" if ok else "✗"
    pad = max(1, 50 - len(label))
    suffix = f"  {detail}" if detail else ""
    print(f"  {sym} {label} {'.' * pad}{suffix}")


@pytest.mark.demo
def test_demo_phase3_story(http_client: httpx.Client) -> None:
    """Demonstrate Phase 3 World Depth features across a story arc."""
    # ── Verify seed data is present ────────────────────────────────────
    _banner("Demo: Phase 3 Story — World Depth")
    _narrate("Verifying seed characters are present…")
    for char_id, name in _SEED_CHARS.items():
        resp = http_client.get(f"{_ADMIN}/beliefs/{char_id}", params={"k": 1})
        assert resp.status_code == 200, (
            f"Seed character {name!r} ({char_id}) not reachable. "
            "Run `make seed-api` before the demo."
        )
        _step(f"seed char {name}", True, f"id={char_id}")

    # ══════════════════════════════════════════════════════════════════
    # ACT 1 — MORNING: Memory creation + belief context
    # ══════════════════════════════════════════════════════════════════
    _banner("ACT 1 — Morning")
    _narrate(
        "Aldric wakes at the Iron Lantern. A memory of the guild fire "
        "surfaces, reinforced by his long-held belief about the guild."
    )

    # Create a fresh demo memory for Aldric (direct POST — KEEP route)
    resp = http_client.post(
        f"{_ADMIN}/memories/npc_1",
        json={
            "content": (
                "Smoke rises from the south warehouse. Guild enforcers "
                "stand watch while it burns — nobody calls the guard."
            ),
            "vividness": 80,
            "emotional_charge": 88,
        },
    )
    assert resp.status_code == 200, resp.text
    demo_memory_id = resp.json()["data"]["memory_id"]
    assert demo_memory_id is not None
    _step("Aldric: memory formed", True, f"id={demo_memory_id}")

    # Fetch seeded belief about the guild (or create a demo belief)
    resp = http_client.get(f"{_ADMIN}/beliefs/npc_1", params={"k": 5})
    assert resp.status_code == 200
    beliefs = resp.json()["data"]["beliefs"]
    guild_belief = next(
        (b for b in beliefs if "guild" in b["content"].lower()), None
    )
    if guild_belief:
        _step(
            "Aldric: guild belief in context",
            True,
            f"confidence={guild_belief['confidence']}",
        )
        _narrate(f'  Belief: "{guild_belief["content"]}"')
    else:
        resp = http_client.post(
            f"{_ADMIN}/beliefs/npc_1",
            json={
                "content": "The guild will betray the city if it profits them.",
                "confidence": 80,
            },
        )
        assert resp.status_code == 200, resp.text
        _step("Aldric: demo belief created", True)

    # ══════════════════════════════════════════════════════════════════
    # ACT 2 — MIDDAY: Sera's secret + goal
    # ══════════════════════════════════════════════════════════════════
    _banner("ACT 2 — Midday")
    _narrate(
        "Sera patrols the market. The secret about the tunnel presses on "
        "her conscience. Her plan to save enough to leave grows sharper."
    )

    # Create Sera's tunnel secret (GET secrets is a DELETE route — always create)
    resp = http_client.post(
        f"{_ADMIN}/secrets/npc_2",
        json={
            "content": "There is a secret tunnel from the tavern to the docks.",
            "severity": 60,
        },
    )
    assert resp.status_code == 200, resp.text
    _step("Sera: tunnel secret created", True)

    # Create a fresh goal for Sera
    resp = http_client.post(
        f"{_ADMIN}/goals/npc_2",
        json={
            "description": "Save 100 gold by end of season to fund departure.",
            "urgency": 65,
        },
    )
    assert resp.status_code == 200, resp.text
    _step("Sera: savings goal created", True)

    # ══════════════════════════════════════════════════════════════════
    # ACT 3 — AFTERNOON: Mira's goal
    # ══════════════════════════════════════════════════════════════════
    _banner("ACT 3 — Afternoon")
    _narrate(
        "Mira's missing shipment presses urgency=85. She finds Garr at the docks."
    )

    # Create Mira's goal (GET goals is a DELETE route — always create)
    resp = http_client.post(
        f"{_ADMIN}/goals/npc_3",
        json={
            "description": "Find out what happened to the missing shipment.",
            "urgency": 85,
        },
    )
    assert resp.status_code == 200, resp.text
    _step("Mira: shipment goal created (urgency=85)", True)

    _narrate(
        "Memory, secrets and goals created. "
        "Phase 3 World Depth write paths are fully operational."
    )
    print(f"\n{'═' * _WIDTH}")
    print("  [PASS] scenario_demo completed successfully.")
    print(f"{'═' * _WIDTH}\n")
