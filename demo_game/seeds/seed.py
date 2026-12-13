"""
Module: seed
Layer: demo_game (external client)
Purpose: Orchestrate seeding of the full demo world via the NPC Engine HTTP API.
         Imports from domain sub-modules; exposes seed_all() as the entry point.
         Re-exports all public and private symbols so callers can continue to
         import from this module without change (Pre-approved: public-interface).
Dependencies: demo_game.seeds.seed_builders, demo_game.seeds.seed_io,
              demo_game.seeds.seed_world_data, demo_game.seeds.seed_domain,
              demo_game.seeds.seed_npc_data, demo_game.client (TYPE_CHECKING only)
Used by: make demo-seed, demo_game/tests/test_seed.py

See planning/DECISIONS.md DEC-020, DEC-021, DEC-022 for seeder conventions.
"""

from __future__ import annotations

import logging
import sys
from typing import TYPE_CHECKING

# ---------------------------------------------------------------------------
# Re-exports from sub-modules (callers may still import from this module)
# ---------------------------------------------------------------------------

from demo_game.seeds.seed_builders import (  # noqa: F401
    WorldStatePayload,
    _GAME_TIME,
    _HISTORICAL_GAME_TIME,
    _PLAYER_STARTING_GOLD,
    _WORLD_STATE_ID,
    _belief_id,
    _goal_id,
    _memory_id,
    _now,
    _secret_id,
    build_event_payload,
    build_faction_payload,
    build_location_payload,
    build_npc_payload,
    build_world_state_payload,
)
from demo_game.seeds.seed_domain import (  # noqa: F401
    _seed_aldric_currency,
    _seed_aldric_inventory,
    _seed_chain_quests,
    _seed_deception_belief,
    _seed_h2_factions,
    _seed_h2_npcs,
    _seed_h2_quests,
    _seed_location_hierarchy,
    _seed_needs,
    _seed_player_and_items,
    _seed_quest_unlocks_chains,
    _seed_quests,
    _seed_schedules,
    _seed_source_chain_quests,
)
from demo_game.seeds.seed_io import (  # noqa: F401
    _force_patch_world_state,
    _seed_edge,
    _seed_item_edge_if_unowned,
    _seed_player_start_if_unplaced,
    _seed_memories,
    _seed_npc_inner_life,
    _seed_node,
)
from demo_game.seeds.seed_npc_data import (  # noqa: F401
    FACTION_ID_CROWN_LOYALISTS,
    FACTION_ID_DOCKSIDE_SMUGGLERS,
    H2_CHAIN_QUESTS,
    H2_DISTRICTS,
    H2_FACTION_STANDS_WITH,
    H2_FACTIONS,
    H2_LOCATIONS,
    H2_NPC_INNER_LIFE,
    H2_NPC_LOCATED_AT,
    H2_NPC_MEMBER_OF,
    H2_NPC_NEEDS,
    H2_NPCS,
    H2_PART_OF_EDGES,
    H2_QUEST_UNLOCKS_CHAINS,
    H2_SOURCE_CHAIN_QUESTS,
)
from demo_game.seeds.seed_world_data import (  # noqa: F401
    _ALDRIC_QUEST_ID,
    _ALDRIC_REWARD_AMOUNT,
    _AMULET_ID,
    _ARMIES,
    _ARMY_OCCUPIES,
    _CHAIN_QUESTS,
    _DECEPTION_BELIEF_CONTENT,
    _DECEPTION_BELIEF_ID,
    _DECEPTION_BELIEF_NPC,
    _DECEPTION_GOAL_ID,
    _FACTIONS,
    _FACTION_STANDS_WITH,
    _HAS_LEVERAGE_EDGES,
    _LEVERAGE_NODES,
    _LOCATIONS,
    _MILITARY_FACTIONS,
    _NPC_INNER_LIFE,
    _NPC_LOCATED_AT,
    _NPC_MEMBER_OF,
    _NPC_NEEDS,
    _NPC_NPC_EDGES,
    _NPCS,
    _PLAYER_ID,
    _PLAYER_KNOWS_ABOUT,
    _PLAYER_START_LOCATION_ID,
    _PLEDGE_SEED,
    _QUEST_UNLOCKS_CHAINS,
    _SCHEDULES,
    _SOURCE_CHAIN_QUESTS,
    _SPICE_ID,
    _SPICE_VALUE,
)

if TYPE_CHECKING:
    from demo_game.client import EngineClient

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Private section helpers — one per numbered dependency section in seed_all
# ---------------------------------------------------------------------------


def _seed_locations(client: EngineClient) -> tuple[int, int]:
    """Step 1: Seed all location nodes (original + H2.3 venues)."""
    logger.info("[seed] Locations")
    results = [
        _seed_node(client, "Location", build_location_payload(lid, nm, tg, dc))
        for lid, nm, tg, dc in [*_LOCATIONS, *H2_LOCATIONS]
    ]
    c = results.count("created")
    return c, len(results) - c


def _seed_factions(client: EngineClient) -> tuple[int, int]:
    """Step 2: Seed faction nodes (original + military + H2.4) and H2 STANDS_WITH edges."""
    logger.info("[seed] Factions")
    results = [
        _seed_node(client, "Faction", build_faction_payload(fid, nm, ar, dc))
        for fid, nm, ar, dc in [*_FACTIONS, *_MILITARY_FACTIONS]
    ]
    c = results.count("created")
    h2_c = _seed_h2_factions(client)
    return c + h2_c, len(results) - c


def _seed_characters(client: EngineClient) -> tuple[int, int]:
    """Step 3: Seed original and H2 character nodes."""
    logger.info("[seed] Characters")
    created = 0
    skipped = 0
    for npc_id, name, archetype, fid, lid, bio, gossipy, cred, honesty, vd in _NPCS:
        payload = build_npc_payload(npc_id, name, archetype, fid, lid, bio, gossipy, cred, honesty, vd)
        if npc_id == "aldric_merchant":
            payload["currency_balance"] = 200
        if _seed_node(client, "Character", payload) == "created":
            created += 1
        else:
            skipped += 1
    logger.info("[seed] H2 Characters + inner life + MEMBER_OF + LOCATED_AT + Needs")
    created += _seed_h2_npcs(client)
    return created, skipped


def _seed_member_of_edges(client: EngineClient) -> tuple[int, int]:
    """Step 4: Seed NPC MEMBER_OF faction edges."""
    logger.info("[seed] MEMBER_OF edges")
    results = [
        _seed_edge(client, "MEMBER_OF", npc_id, fid, {"role": role, "status": "active", "joined_at": _now()})
        for npc_id, fid, role in _NPC_MEMBER_OF
    ]
    c = results.count("created")
    return c, len(results) - c


def _seed_faction_stands_with(client: EngineClient) -> tuple[int, int]:
    """Step 5: Seed faction STANDS_WITH edges."""
    logger.info("[seed] Faction STANDS_WITH edges")
    results = [
        _seed_edge(client, "STANDS_WITH", src, dst, {"standing": standing, "last_changed_at": "tick_0"})
        for src, dst, standing in _FACTION_STANDS_WITH
    ]
    c = results.count("created")
    return c, len(results) - c


def _seed_inner_life(client: EngineClient) -> tuple[int, int]:
    """Step 6: Seed NPC inner life (beliefs, goals, memories, secrets)."""
    logger.info("[seed] NPC inner life")
    created = 0
    skipped = 0
    for npc_id, life in _NPC_INNER_LIFE.items():
        n = _seed_npc_inner_life(
            client, npc_id,
            beliefs=life["beliefs"],
            goals=life["goals"],
            memories=life["memories"],
            secret=life["secret"],
        )
        created += n
        if n == 0:
            skipped += len(life["beliefs"]) + len(life["goals"]) + len(life["memories"]) + 1
    return created, skipped


def _seed_events(client: EngineClient) -> tuple[int, int]:
    """Step 7: Seed event nodes."""
    logger.info("[seed] Events")
    results = [
        _seed_node(client, "Event", build_event_payload(
            id="northern_war_begins",
            summary="The northern armies have crossed the border",
            event_type="conflict",
            location_id="loc_guard_barracks",
            severity=90,
            is_public=False,
        )),
        _seed_node(client, "Event", build_event_payload(
            id="market_fire",
            summary="Fire breaks out in Market Square",
            event_type="disaster",
            location_id="loc_market_square",
            severity=60,
            is_public=True,
        )),
    ]
    c = results.count("created")
    return c, len(results) - c


def _seed_world_state(client: EngineClient) -> tuple[int, int]:
    """Step 8: Seed world_state node and force-patch epoch."""
    logger.info("[seed] world_state")
    _seed_node(client, "world_state", build_world_state_payload("war", ["northern_war"]).model_dump())
    _force_patch_world_state(client)
    return 1, 0


def _seed_npc_npc_edges(client: EngineClient) -> tuple[int, int]:
    """Step 9: Seed NPC-NPC structural edges (RELATES_TO, OPPOSES, KNOWS_ABOUT)."""
    logger.info("[seed] NPC-NPC edges")
    results = [
        _seed_edge(client, edge_type, src_id, dst_id, props)
        for edge_type, src_id, dst_id, props in _NPC_NPC_EDGES
    ]
    c = results.count("created")
    return c, len(results) - c


def _seed_located_at(client: EngineClient) -> tuple[int, int]:
    """Step 10: Seed NPC LOCATED_AT edges."""
    logger.info("[seed] LOCATED_AT edges")
    results = [
        _seed_edge(client, "LOCATED_AT", npc_id, loc_id, {"is_permanent_resident": True, "arrived_at": _now()})
        for npc_id, loc_id in _NPC_LOCATED_AT
    ]
    c = results.count("created")
    return c, len(results) - c


def _seed_player_phase(client: EngineClient) -> tuple[int, int]:
    """Steps 11-11c: Seed player character, items, KNOWS_ABOUT edges, and deception belief."""
    logger.info("[seed] Player + items")
    created = _seed_player_and_items(client)
    placed = _seed_player_start_if_unplaced(client, _PLAYER_ID, _PLAYER_START_LOCATION_ID)
    created += placed == "created"
    logger.info("[seed] Player KNOWS_ABOUT edges")
    ka_results = [
        _seed_edge(client, "KNOWS_ABOUT", _PLAYER_ID, event_id, props)
        for event_id, props in _PLAYER_KNOWS_ABOUT
    ]
    ka_c = ka_results.count("created")
    created += ka_c
    skipped = len(ka_results) - ka_c + (placed == "skipped")
    logger.info("[seed] Deception belief")
    created += _seed_deception_belief(client)
    return created, skipped


def _seed_aldric_phase(client: EngineClient) -> tuple[int, int]:
    """Steps 12-13: Seed Aldric inventory and currency balance."""
    logger.info("[seed] Aldric inventory")
    created = _seed_aldric_inventory(client)
    logger.info("[seed] Aldric currency")
    _seed_aldric_currency(client)
    return created, 0


def _seed_quests_phase(client: EngineClient) -> tuple[int, int]:
    """Steps 14-14c: Seed Aldric quest, source chain quests, and chain-target quests."""
    logger.info("[seed] Quests")
    _seed_quests(client)
    logger.info("[seed] Source chain quests")
    created = _seed_source_chain_quests(client)
    logger.info("[seed] Chain quests")
    created += _seed_chain_quests(client)
    return created, 0


def _seed_needs_phase(client: EngineClient) -> tuple[int, int]:
    """Step 15: Seed NPC Need nodes and HAS_NEED / SATISFIES_NEED edges."""
    logger.info("[seed] NPC Needs")
    return _seed_needs(client), 0


def _seed_leverage_pledges(client: EngineClient) -> tuple[int, int]:
    """Step 16: Seed Leverage nodes, HAS_LEVERAGE edges, and Pledges."""
    logger.info("[seed] Leverage nodes")
    created = 0
    skipped = 0
    for lv_id, demand, status, created_at_tick in _LEVERAGE_NODES:
        r = _seed_node(client, "Leverage", {"id": lv_id, "demand": demand, "status": status, "created_at_tick": created_at_tick})
        if r == "created":
            created += 1
        else:
            skipped += 1
    logger.info("[seed] HAS_LEVERAGE edges")
    for holder_id, lv_id in _HAS_LEVERAGE_EDGES:
        _seed_edge(client, "HAS_LEVERAGE", holder_id, lv_id, {})
        created += 1
    logger.info("[seed] Pledges")
    for pledger_id, pledgee_id, pledge_type, tick in _PLEDGE_SEED:
        try:
            existing = client.get_pledges_for_npc(pledger_id)
            already_exists = any(
                p.get("pledgee_id") == pledgee_id and p.get("pledge_type") == pledge_type
                for p in existing
            )
            if already_exists:
                skipped += 1
                continue
            client.post_pledge(pledger_id, pledgee_id, pledge_type, tick)
            created += 1
        except Exception as exc:
            logger.warning("[seed] Pledge %s→%s skipped: %s", pledger_id, pledgee_id, exc)
            skipped += 1
    return created, skipped


def _seed_armies(client: EngineClient) -> tuple[int, int]:
    """Step 17: Seed Army nodes and OCCUPIES edges."""
    logger.info("[seed] Armies")
    army_results = [
        _seed_node(client, "Army", {"id": aid, "faction_id": fid, "strength": strength, "current_location_id": lid, "composition": comp})
        for aid, fid, strength, lid, comp in _ARMIES
    ]
    logger.info("[seed] OCCUPIES edges")
    occ_results = [
        _seed_edge(client, "OCCUPIES", aid, lid, {"since_tick": since_tick})
        for aid, lid, since_tick in _ARMY_OCCUPIES
    ]
    all_results = army_results + occ_results
    c = all_results.count("created")
    return c, len(all_results) - c


def _seed_completion_phase(client: EngineClient) -> tuple[int, int]:
    """Steps 19-21: Seed location hierarchy, quest UNLOCKS chains, H2 quests, and schedules."""
    logger.info("[seed] Location hierarchy")
    created = _seed_location_hierarchy(client)
    logger.info("[seed] Quest UNLOCKS chains")
    created += _seed_quest_unlocks_chains(client)
    logger.info("[seed] H2 quests + chains")
    created += _seed_h2_quests(client)
    logger.info("[seed] Schedules + FOLLOWS_SCHEDULE edges")
    created += _seed_schedules(client)
    return created, 0


# ---------------------------------------------------------------------------
# seed_all
# ---------------------------------------------------------------------------


def seed_all(client: EngineClient) -> dict:
    """Seed the full demo world via the NPC Engine HTTP API.

    Dependency order:
    1.   Locations (original + H2.3 venues)
    2.   Factions (original + iron_legion + H2.4); H2 STANDS_WITH edges
    3.   Characters (original + H2.2 NPCs with MEMBER_OF/LOCATED_AT/inner-life/Needs)
    4.   Orig NPC MEMBER_OF edges
    5.   Orig faction STANDS_WITH edges
    6.   Orig NPC inner life
    7.   Events
    8.   world_state
    9.   NPC-NPC structural edges (RELATES_TO, OPPOSES, KNOWS_ABOUT)
    10.  Orig NPC LOCATED_AT edges
    11.  Player + items + OWNS edge
    11b. Player KNOWS_ABOUT edges
    11c. Deception belief
    12.  Aldric inventory
    13.  Aldric currency check
    14.  Aldric quest (non-fatal)
    14b. Source chain quests
    14c. Chain-target quests
    15.  NPC Needs (original NPCs)
    16.  Leverage nodes + HAS_LEVERAGE edges + Pledges
    17.  Armies + OCCUPIES edges
    19.  Location hierarchy + PART_OF edges (EXP-87)
    20.  Quest UNLOCKS chains (original 2 chains)
    18.  H2.5 quests + UNLOCKS chains

    Idempotency:
    - Explicit-ID nodes: GET before POST; skip if exists.
    - Explicit-ID edges: always upsert (Neo4j MERGE).
    - Typed nodes (beliefs etc.): check BELIEVES edge count; skip NPC if any exist.

    Args:
        client: Authenticated EngineClient.

    Returns:
        Summary dict with "created" and "skipped" integer counts.
    """
    created = skipped = 0
    for c, s in [
        _seed_locations(client),
        _seed_factions(client),
        _seed_characters(client),
        _seed_member_of_edges(client),
        _seed_faction_stands_with(client),
        _seed_inner_life(client),
        _seed_events(client),
        _seed_world_state(client),
        _seed_npc_npc_edges(client),
        _seed_located_at(client),
        _seed_player_phase(client),
        _seed_aldric_phase(client),
        _seed_quests_phase(client),
        _seed_needs_phase(client),
        _seed_leverage_pledges(client),
        _seed_armies(client),
        _seed_completion_phase(client),
    ]:
        created += c
        skipped += s
    logger.info("[seed] Done — created=%d skipped=%d", created, skipped)
    return {"created": created, "skipped": skipped}


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


if __name__ == "__main__":
    import os

    logging.basicConfig(level=logging.INFO, format="%(message)s")

    from demo_game.client import EngineClient
    from demo_game.config import get_demo_config

    base_url = os.environ.get("NPC_BASE_URL", get_demo_config().NPC_BASE_URL)
    api_key = os.environ.get("NPC_API_KEY", get_demo_config().NPC_API_KEY)
    admin_url = os.environ.get("NPC_ADMIN_URL", get_demo_config().NPC_ADMIN_URL)

    client = EngineClient(base_url, api_key, admin_url=admin_url)
    try:
        result = seed_all(client)
        print(f"Seed complete — created={result['created']} skipped={result['skipped']}")
        sys.exit(0)
    except Exception as exc:  # noqa: BLE001
        print(f"Seed failed: {exc}", file=sys.stderr)
        sys.exit(1)
