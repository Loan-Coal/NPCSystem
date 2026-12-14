# Demo Script — NPCSystem Hackathon Demo
## June 6, 2026 · Target runtime: 5:00 ± 30 seconds
## Phase 6 complete — all engine beats covered

---

## Characters

| NPC ID | Display name | Location | Role in demo | Voice / personality |
|--------|-------------|----------|--------------|---------------------|
| `captain_sorn` | Captain Sorn | Guard Barracks | **Source** — direct witness; streamed dialogue, Act 1 | Clipped military diction. Direct. Names the enemy without emotion. No hedging. |
| `mira_innkeeper` | Mira | The Tavern | **First relay** — second-hand gossip; memory consolidation, Act 4 | Warm and observant. Cautious about politics. Frames hard news as rumour. |
| `old_henryk` | Old Henryk | Market Square | **Terminal node** — garbled third-hand account | Rambling. Mixes rumour with memory. Wrong details delivered with full confidence. |
| `aldric_merchant` | Aldric | Market Square | Quest + emotion change, Act 2 | Calculating but rattled. Fear and commercial instinct compete after the fire. |
| `lira_fence` | Lira | The Tavern | Bribe target + post-bribe response, Act 3 | Cool, opportunistic. The fire is an opportunity, not a disaster. |

---

## Locations

| ID | Display name | Who is here |
|----|-------------|-------------|
| `loc_guard_barracks` | Guard Barracks | Captain Sorn; Iron Legion + City Guard armies |
| `loc_tavern` | The Tavern | Mira, Lira |
| `loc_market_square` | Market Square | Old Henryk, Aldric |

---

## Act Structure

Source of truth: `SCENES` in `demo_game/runners/run.py` (12 acts).

| Act | What it shows | Scenes |
|-----|---------------|--------|
| 1 — Gossip chain | Gossip distortion across Sorn → Mira → Henryk, streaming dialogue | war event, 3 clock ticks, 3 streaming beats |
| 2 — Quest + market fire + emotion | Quest node, second world event, emotion shift | quest display, market fire, Aldric beat, emotion display |
| 3 — Bribe + politics | Faction standing change after a bribe | bribe Lira, standing display, Lira beat |
| 4 — Memory recall | Memory consolidation of Mira's session turns | consolidate memory |
| 5 — Events engine | Forced military event, WORLD feed | `evt_21_iron_legion_advance` tick, world feed |
| 6 — Networked reputation | Reputation carried by gossip to the Tavern | notable act, standing display, 3 ticks, Mira beat |
| 7 — Rumor warfare | Plant, propagate, correct, verify a rumor | spread rumor, gossip tick, trace, correction, 3 beats |
| 8 — Determinism proof | Same `tick_override` gives identical gossip seeds | two gossip ticks compared |
| 9 — Anti-hallucination | Aldric has no `KNOWS_ABOUT` edge, so he deflects | edge check, dialogue |
| 10 — Cross-session memory | Mira recalls the player's history | relationship read, dialogue |
| 11 — Proactive dialogue | An NPC opens the conversation | clock tick, pending intents |
| 12 — Intrigue | Deception tell, player model, branch choice | beliefs read, tick, player-model read, Garrick branch |

---

## Inciting Events

### Event 1: Northern War Begins

| Field | Value |
|-------|-------|
| Event ID | `northern_war_begins` |
| Engine call | `PATCH /v1/graph/nodes/world_state/{node_id}` → `epoch=war, active_conditions=["northern_war_active"]` |
| Who knows immediately | `captain_sorn` (seeded via `KNOWS_ABOUT` at seed time) |
| Gossip path | `captain_sorn` → `mira_innkeeper` → `old_henryk` |
| Distortion introduced | Mira: faction name garbled (Legion → Guard). Henryk: location wrong, casualties ×5. |
| Demo timing | T+0:30 |

### Event 2: Market Fire

| Field | Value |
|-------|-------|
| Event ID | `market_fire` |
| Engine call | `PATCH /v1/graph/nodes/world_state/{node_id}` → adds `market_fire_active` |
| Emotional effect | Aldric's fear spikes (warehouse-fire memory surfaces). Lira sees opportunity. |
| Demo timing | T+2:45 |

### Event 3: Battle Report at the Barracks (events engine)

| Field | Value |
|-------|-------|
| Trigger | `POST /v1/admin/batch/event_tick` with `template_id` (events engine, named template) |
| Template | `evt_21_iron_legion_advance` — `event_type: military`, `faction_id: iron_legion`, `location_tag: barracks` |
| Outcome | Iron Legion advance Event node emitted; WORLD feed updated |
| Demo timing | T+4:20 |

---

## Gossip Chain Detail

```
captain_sorn
  KNOWS_ABOUT northern_war_begins
  └─ ground truth: { faction: "iron_legion", location: "northern_border", casualties: 200 }

  → gossip tick 1 → mira_innkeeper
  KNOWS_ABOUT northern_war_begins (distorted hop 1)
  └─ mira's version: { faction: "iron_guard", location: "northern_border", casualties: 200 }

  → gossip tick 2 → old_henryk
  KNOWS_ABOUT northern_war_begins (distorted hop 2)
  └─ henryk's version: { faction: "the northmen", location: "king's pass", casualties: 1000 }
```

Open the KNOWLEDGE sidebar after Beat 3. Amber fields: `faction` (all hops), `location` (hop 2),
`casualties` (hop 2).

---

## Dialogue Beats (Acts 1–3)

> All five dialogue beats use WebSocket streaming (S6.4). Tokens appear word-by-word.

### Beat 1 — Captain Sorn @ Guard Barracks (T+1:05)

- **Player says:** `"Captain, what's happening in the north?"`
- **Expected:** Confirms war directly. Names the Iron Legion. References duty. No hedging.
- **Narration:** "Sorn has first-hand KNOWS_ABOUT. Watch streaming — tokens arrive in real time."

### Beat 2 — Mira @ The Tavern (T+1:35)

- **Player says:** `"Mira, have you heard any news from the north?"`
- **Expected:** Cautious second-hand account. Wrong faction name ("Iron Guard").
- **Narration:** "One hop later. Faction name already garbled — the distortion engine ran."

### Beat 3 — Old Henryk @ Market Square (T+2:05)

- **Player says:** `"Henryk, I heard there was trouble up north?"`
- **Expected:** Complete confidence, totally wrong. Thousands dead at king's pass.
- **Narration:** "Open the sidebar. Left: Henryk's version. Right: ground truth."

### Beat 4 — Aldric @ Market Square (T+3:05)

- **Player says:** `"Aldric, are you alright? Was that fire near your stall?"`
- **Expected:** Rattled. References warehouse fire memory. Fear + commercial calculation.
- **Narration:** "After the fire event, emotion panel shows Aldric's shift."

### Beat 5 — Lira @ The Tavern after bribe (T+3:55)

- **Player says:** `"Lira, did you hear about the fire? Seems like your kind of chaos."`
- **Expected:** Cool and opportunistic — but warmer since player's standing improved.
- **Narration:** "Same NPC, same event. Standing changed after the bribe. Tone follows."

---

## Narration Script

```
[0:00]
"Most game NPCs forget you the moment you leave the room. NPCSystem gives them
persistent memory, relationships, and the ability to gossip — and lie."
"The global NPC AI market hits $2 billion by 2028. No one has cracked persistent
knowledge propagation at the middleware level. We have."

[0:30]
"This is a live backend — Neo4j knowledge graph, five domain engines, streaming
dialogue. Five NPCs across three locations. Watch what happens when I trigger a war."
[Event fires on screen]

[1:00]
"Clock advances. The gossip engine walks the social graph. Sorn tells Mira, Mira
tells Henryk. Each hop introduces deterministic distortion."
[Clock ticks]

[1:05] — Beat 1 streaming
"Ask Captain Sorn. Watch the response stream token by token — WebSocket, no polling."
[Tokens appear]

[1:35] — Beat 2 streaming
"Mira heard it second-hand. The faction name is already wrong."
[Tokens appear]

[2:05] — Beat 3 streaming
"Old Henryk. Third hand. Open the knowledge sidebar."
[Sidebar opens — amber fields visible]
"Left: what Henryk thinks. Right: ground truth. The engine tracked every distortion hop."

[2:35] — Quest display
"Quest engine: Aldric has an active mission he generated from world context."

[2:50] — Market fire + Beat 4
"Second event — fire in the market. Aldric's emotion changes. His warehouse-fire memory
surfaces. Watch the emotion panel update."

[3:40] — Bribe
"Bribe the fence. Twenty gold. Player standing with the Thieves' Guild improves."
[Standing display]
"Political consequence: Lira's dialogue tone shifts on the very next exchange."
[Beat 5]

[4:00] — Memory consolidation
"Memory engine: Mira's session dialogue gets consolidated into a permanent Memory node.
Next session, she'll remember this conversation."

[4:20] — Events engine (military beat)
"Events engine. The same templates that fire on their own every few ticks can be
triggered on cue — here, the Iron Legion advance at the barracks."
[Event tick: evt_21_iron_legion_advance]
"WORLD feed: Iron Legion forces sighted advancing on the guard barracks. The war has reached the city gates."

[4:45]
"This is middleware. Studio integration is a single API call. The knowledge
graph, five engines, and streaming dialogue license as a bundle."

[5:00]
[Slides begin]
```

---

## Engine API calls fired by `demo_game/runners/run.py`

Paths use the `docs/API.md` placeholders. In scene order:

```python
# Seed check, Act 9 edge check
GET /v1/graph/edges/{edge_type}/{src_id}/{dst_id}
GET /v1/graph/edges/{edge_type}

# Acts 1, 2, 12 (world events, branch effect)
PATCH /v1/graph/nodes/world_state/{node_id}

# Clock ticks (Acts 1, 6, 7, 11, 12)
POST /v1/clock/advance
GET  /v1/clock/state

# Dialogue (streaming beats; plain POST for Acts 9 and 10)
WS   /v1/ws/dialogue
POST /v1/dialogue

# Act 2
GET /v1/admin/quests/{quest_id}
GET /v1/npc/{npc_id}/emotion

# Acts 3, 6, 12 (bribe, notable act, branch effect)
GET   /v1/graph/nodes/{node_type}/{node_id}
PATCH /v1/graph/nodes/{node_type}/{node_id}
GET   /v1/graph/characters/{character_id}/reputation
POST  /v1/admin/characters/{character_id}/reputation/{faction_id}/adjust

# Act 4
POST /v1/admin/memories/consolidate/{npc_id}

# Act 5 and Act 8
POST /v1/admin/batch/event_tick
POST /v1/admin/batch/gossip_tick
GET  /v1/admin/system/events

# Act 7
POST /v1/admin/gossip/spread
GET  /v1/admin/gossip/trace/{event_id}
POST /v1/admin/gossip/correct

# Acts 10, 11, 12
GET /v1/npc/{npc_id}/relationship/{other_id}
GET /v1/dialogue/pending
GET /v1/admin/beliefs/{character_id}
GET /v1/npc/{npc_id}/player-model/{player_id}
```

---

## Sign-off checklist (complete before recording)

- [ ] `make demo-run ARGS=--dry-run` prints all scene names without error
- [ ] `make demo-run ARGS=--cached` plays back end-to-end without error (after live warm)
- [ ] Streaming beats: tokens visible in terminal in real time
- [ ] Gossip sidebar: amber fields visible after Beat 3
- [ ] Emotion panel: Aldric shows fear/negative after market fire
- [ ] Bribe: standing with thieves_guild increases, gold decreases
- [ ] Memory: Mira memory_id returned (or turn-threshold message)
- [ ] WORLD feed: at least one `military` event visible after events engine tick (evt_21_iron_legion_advance)
- [ ] Narration script read aloud at pace — total under 5:15
