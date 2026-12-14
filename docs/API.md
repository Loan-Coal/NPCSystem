# NPC Engine — HTTP & WebSocket API Reference

This page is the guide to the API a game talks to. `contracts/openapi.json` (served live at `/openapi.json`, printed offline by
`make openapi`) holds every request and response field; this page holds what the schema cannot say: how to authenticate, what each
error means and whether to retry it, and how the quest and action flows fit together. The route tables are generated from the
running apps by `make generate-api-doc`, and `make check-api-doc` fails when they drift.

## Base URL

The engine runs two apps in one process:

| App | Port | Serves | Setting |
|---|---|---|---|
| Public | `8000` | everything a game calls, plus `GET /health` and `GET /readiness` | fixed |
| Admin | `8081` | the designer routes and the dashboard | `ADMIN_PORT` |

```
http://127.0.0.1:8000      # public, REST
ws://127.0.0.1:8000        # public, WebSocket
http://127.0.0.1:8081      # admin, loopback only
```

On Windows use `127.0.0.1`, not `localhost`: new connections to `localhost` took about 2 s longer when measured on 2026-12-07.

A request to an admin route on port 8000 is a `404`. Docker publishes the admin port on the loopback interface only; never put it
behind a public proxy.

## Authentication, scopes, CORS, rate limiting and idempotency

Every route except `GET /health` and `GET /readiness` needs a bearer token:

```
Authorization: Bearer <API_KEY_SECRET>
```

The token is a shared secret per deployment, not per player. A wrong or missing token is `401 http_401`; a token without the
scope the route needs is `403 http_403`.

| Key | Scope | Reaches |
|---|---|---|
| `API_KEY_SECRET` | none | the game routes: dialogue, action, quest log, NPC state, trade, clock |
| `API_KEY_GRAPH_WRITE` | `graph_write` | the above, plus the generic graph routes under `/v1/graph` |
| `API_KEY_GRAPH_ADMIN` | `graph_admin` | the above, plus every admin route (on port 8081) |

`graph_admin` includes `graph_write`. The two optional keys are unset by default, and an unset key grants nothing.

**CORS** is off (`CORS_ENABLED=false`). The API is for a game server or client process, not a browser page. Turn it on only in
local development.

**Rate limiting** is a token bucket per API key: 50 requests per second sustained, bursts up to 100 (`RATE_LIMIT_REQUESTS_PER_SECOND`,
`RATE_LIMIT_BURST_SIZE`). `GET /health` is exempt. An empty bucket is `429` with the body
`{"success": false, "error": "RATE_LIMIT_EXCEEDED", "message": "..."}`, which is not the error envelope below. Wait a moment and
resend. A request body over 64 KiB (`MAX_REQUEST_BODY_BYTES`) is `413 REQUEST_ENTITY_TOO_LARGE`.

**Idempotency.** With `IDEMPOTENCY_ENFORCE_HEADER=true` (required in staging and prod, off by default in dev) every `POST`, `PATCH`,
`PUT` and `DELETE` under `/v1` must carry

```
X-Idempotency-Key: <UUIDv4>
```

A missing key is `400 IDEMPOTENCY_KEY_REQUIRED`; a key that is not a UUIDv4 is `422 IDEMPOTENCY_KEY_INVALID`. Sending the same key
and body again returns the stored response. The same key with another body is `409 IDEMPOTENCY_KEY_CONFLICT`, and the same key while
the first request still runs is `409 IDEMPOTENCY_IN_FLIGHT`. A `5xx` is never stored: the key is released, so the retry runs again.
**`POST /v1/action` is exempt from the header.** It is idempotent on its own `action_id`.

## Routes

The tables list every route the two apps serve. Do not edit them by hand.

### Public API

<!-- routes:public start -->
| Method | Path | Summary |
|---|---|---|
| GET | `/health` | Return process liveness and the running build identifier. |
| GET | `/readiness` | Return readiness including LLM backend reachability. |
| GET | `/setup/config` | Return the persisted wizard config, or 404 if not yet written. |
| POST | `/setup/config` | Persist the wizard config and echo it back. |
| POST | `/setup/validate` | Validate LLM inference path A or B and return a typed result. |
| POST | `/v1/action` | Dispatch a player action through the idempotent ActionService. |
| POST | `/v1/clock/advance` | Advance clock and trigger due engine ticks. |
| GET | `/v1/clock/state` | Return current clock snapshot with per-engine status. |
| POST | `/v1/dialogue` | Run one dialogue turn and return final structured response. |
| GET | `/v1/dialogue/pending` | Fetch and consume pending NPC-initiated dialogue intents for a player. |
| GET | `/v1/graph/characters/{character_id}/reputation` | List all faction reputation edges for a character. |
| GET | `/v1/graph/edges/{edge_type}` | Return a paginated list of edges for a given type with optional src/dst filters. |
| POST | `/v1/graph/edges/{edge_type}` | Upsert an edge between two existing nodes using the registry-driven schema. |
| GET | `/v1/graph/edges/{edge_type}/{src_id}/{dst_id}` | Return one edge by type, source, and destination ids. |
| PATCH | `/v1/graph/nodes/world_state/{node_id}` | Patch world-state fields and shock NPCs at any newly-active severe event location. |
| GET | `/v1/graph/nodes/{node_type}` | Return a paginated list of nodes for a given type with extension warnings. |
| POST | `/v1/graph/nodes/{node_type}` | Upsert a node by type using the registry-driven schema. |
| GET | `/v1/graph/nodes/{node_type}/{node_id}` | Return one node by type and id with extension warnings. |
| PATCH | `/v1/graph/nodes/{node_type}/{node_id}` | Patch specific fields on an existing node by type and id. |
| GET | `/v1/npc/{npc_id}/emotion` | Return current in-memory emotion snapshot for NPC. |
| GET | `/v1/npc/{npc_id}/player-model/{player_id}` | Return the NPC's model of the player (perceived trust + intent). |
| GET | `/v1/npc/{npc_id}/relationship/{other_id}` | Return the derived standing and raw scalars for the directed relation npc_id → other_id. |
| GET | `/v1/npc/{npc_id}/trade/{player_id}` | List what the NPC sells to the player and would buy from them, at the price buy and sell accept now. |
| GET | `/v1/player/{player_id}/quests` | Return every quest state of the player as QuestViews, newest first. |
| WS | `/v1/ws/dialogue` | Stream token chunks for a dialogue request payload. |
<!-- routes:public end -->

### Admin API

<!-- routes:admin start -->
| Method | Path | Summary |
|---|---|---|
| POST | `/v1/admin/batch/event_tick` | Execute one explicit event tick, optionally forcing a named pool template. |
| POST | `/v1/admin/batch/gossip_tick` | Execute one explicit gossip tick. |
| GET | `/v1/admin/beliefs/{character_id}` | List beliefs for a character ordered by confidence descending. |
| POST | `/v1/admin/beliefs/{character_id}` | Seed a new belief on a character. |
| POST | `/v1/admin/characters/{character_id}/reputation/{faction_id}/adjust` | Apply a delta to a character's reputation with a faction (clamped to [-100, 100]). |
| POST | `/v1/admin/goals/{character_id}` | Seed a new goal on a character. |
| POST | `/v1/admin/gossip/correct` | Mark one NPC's belief in a fabricated event as corrected. |
| POST | `/v1/admin/gossip/spread` | Inject a player-planted lie into a target NPC's KNOWS_ABOUT graph. |
| GET | `/v1/admin/gossip/trace/{event_id}` | Return the ordered NPC chain that holds a KNOWS_ABOUT edge to event_id. |
| POST | `/v1/admin/locations/{child_id}/part_of` | Create or update a PART_OF containment edge from child to parent. |
| POST | `/v1/admin/memories/consolidate/{npc_id}` | Consolidate recent dialogue turns into a memory via the MemoryConsolidationEngine. |
| POST | `/v1/admin/memories/{character_id}` | Create a Memory node and link it to a character. |
| GET | `/v1/admin/pledges/characters/{character_id}` | List pledges where character is the pledger. |
| POST | `/v1/admin/pledges/characters/{character_id}` | Create a new PLEDGE edge from a character to another. |
| GET | `/v1/admin/quests/drafts` | List all quest nodes with status='draft'. |
| POST | `/v1/admin/quests/generate` | Generate a quest for a given NPC quest giver. |
| GET | `/v1/admin/quests/{quest_id}` | Retrieve a quest node by ID. |
| POST | `/v1/admin/quests/{quest_id}/offer` | Transition a draft quest to offered status. |
| POST | `/v1/admin/secrets/{character_id}` | Create a secret and link it to a character. |
| GET | `/v1/admin/system/config` | Return a curated, read-only view of cadence and cost settings. |
| GET | `/v1/admin/system/engines` | Return per-engine last-run tick, last error, and error count. |
| GET | `/v1/admin/system/events` | Return the most recent Event nodes ordered by tick descending. |
| GET | `/v1/admin/system/metrics` | Return an immutable snapshot of in-process request and engine metrics. |
| GET | `/v1/graph/edges/{edge_type}` | Return a paginated list of edges for a given type with optional src/dst filters. |
| POST | `/v1/graph/edges/{edge_type}` | Upsert an edge between two existing nodes using the registry-driven schema. |
| GET | `/v1/graph/edges/{edge_type}/{src_id}/{dst_id}` | Return one edge by type, source, and destination ids. |
| PATCH | `/v1/graph/nodes/world_state/{node_id}` | Patch world-state fields and shock NPCs at any newly-active severe event location. |
| GET | `/v1/graph/nodes/{node_type}` | Return a paginated list of nodes for a given type with extension warnings. |
| POST | `/v1/graph/nodes/{node_type}` | Upsert a node by type using the registry-driven schema. |
| GET | `/v1/graph/nodes/{node_type}/{node_id}` | Return one node by type and id with extension warnings. |
| PATCH | `/v1/graph/nodes/{node_type}/{node_id}` | Patch specific fields on an existing node by type and id. |
<!-- routes:admin end -->

## The success envelope and the error envelope

Every success is

```json
{"success": true, "data": {}, "meta": null}
```

`data` holds the route's payload; `meta` is `null` unless the route paginates or warns. Every response carries an
`X-Contract-Version` header, and `GET /health` returns the same number as `contract_version`. Additive changes (a new field or
route) do not change it; removing or retyping one does.

Every error is

```json
{"error": {"code": "llm_timeout", "message": "the language model timed out", "details": []}}
```

Branch on `error.code`, never on `message`. `details` lists per-field reasons for a `422`, and the unmet objective ids for
`QUEST_OBJECTIVES_UNMET`. The `429` above is the one exception to this shape.

| Code | HTTP | Retry? | Meaning |
|---|---|---|---|
| `http_401` | 401 | no | missing or wrong bearer token |
| `http_403` | 403 | no | the key's scope does not cover the route |
| `http_404` | 404 | no | no such route |
| `validation_error` | 422 | no | the body or query failed validation; `details` names the fields |
| `CHARACTER_NOT_FOUND` | 422 | no | the `npc_id` or `player_id` of a dialogue turn is not in the graph |
| `RETRIEVAL_PROFILE_NOT_FOUND` | 400 | no | `retrieval_profile` names a profile the deployment does not declare |
| `content_rating_violation` | 422 | no | the request was refused by the content rating |
| `REQUEST_ENTITY_TOO_LARGE` | 413 | no | the body is over `MAX_REQUEST_BODY_BYTES` |
| `RATE_LIMIT_EXCEEDED` | 429 | yes, after a short wait | the API key's bucket is empty (different body shape) |
| `IDEMPOTENCY_KEY_REQUIRED` | 400 | no | a mutating call without the header, where it is enforced |
| `IDEMPOTENCY_KEY_INVALID` | 422 | no | the header is not a UUIDv4 |
| `IDEMPOTENCY_KEY_CONFLICT` | 409 | no | the key was used with another body; use a new key |
| `IDEMPOTENCY_IN_FLIGHT` | 409 | yes | the first request with this key is still running |
| `llm_unavailable` | 503 | yes | the language model could not be reached |
| `llm_timeout` | 503 | yes | the language model took too long |
| `llm_invalid_output` | 503 | yes | the model's reply could not be used |
| `llm_output_blocked` | 503 | yes | the reply was blocked by the content rating |
| `graph_unavailable` | 503 | yes | the graph database is down; nothing was changed |
| `internal_error` | 500 | once, then report it | an unhandled server error |
| `CLOCK_MODE_INVALID` | 400 | no | the clock can only be advanced when `CLOCK_MODE=game_driven` |
| `CLOCK_DELTA_OUT_OF_BOUNDS`, `INVALID_TIME_FIELD` | 400 | no | `delta_ticks` or `advance_time_field` is out of range |
| `ACTION_ID_REUSED` | 409 | no | the `action_id` was used with another action; use a new id |
| `ACTION_IN_PROGRESS` | 409 | yes | the first request with this `action_id` is still running |
| `NOT_FOUND`, `QUEST_NOT_FOUND` | 404 | no | the player, NPC, item, faction, location or quest does not exist |
| `INSUFFICIENT_FUNDS`, `ITEM_NOT_OWNED`, `RELATION_LIMIT_REACHED` | 409 | no | the action breaks a rule (see the action section) |
| `QUEST_*` | 409 | no | the quest is in the wrong state (see the quest section) |

Every `503` is safe to resend: the engine saved nothing on the failed call.

## Dialogue over REST and WebSocket

One dialogue turn sends the player's line to an NPC and gets the NPC's reply, with the changes it caused.

```bash
curl -X POST http://127.0.0.1:8000/v1/dialogue \
  -H "Authorization: Bearer $API_KEY_SECRET" -H "Content-Type: application/json" \
  -d '{"player_id": "player", "npc_id": "aldric_merchant", "player_message": "Any news from the north?"}'
```

Request fields:

| Field | Type | Notes |
|---|---|---|
| `player_id`, `npc_id` | string | required; both must exist in the graph |
| `player_message` | string | required; at most `MAX_PLAYER_MESSAGE_CHARS` (1000) characters |
| `location_id` | string | optional |
| `session_id` | string | optional; the engine keeps one chat per player and NPC and ignores it |
| `explicit_node_ids` | list of string | optional, at most 50; graph nodes to force into the NPC's context |
| `retrieval_profile` | string | optional; a named context configuration, default from the deployment |
| `include_context_receipt` | bool | default `false`; adds `context_receipt` to the reply |

Response `200`:

```json
{
  "success": true,
  "data": {
    "npc_response": "Wartime prices, friend. The north sends nothing but rumours.",
    "relation_deltas": {"trust": 1, "fear": 0, "affection": 0},
    "mood_update": "guarded",
    "emotion": "guarded",
    "action": {"type": "speak", "target_id": null, "parameters": {}},
    "facial_expression": {"type": "neutral", "intensity": 20},
    "learned_facts": [],
    "memories_recalled": [],
    "session_id": null,
    "cached": false,
    "audio_bytes": null,
    "context_receipt": null
  },
  "meta": null
}
```

`relation_deltas` are what the turn already applied, each clamped to -15..15. `action.type` is one of `speak`, `gesture`, `move`,
`attack`, `give_item`, `buy_item`, `sell_item`, `none`, `propose_trade`, `propose_quest`, `claim_completion`; an NPC action is a
suggestion for the game to act on, not a change the engine made. `facial_expression.type` is `neutral`, `smile`, `frown`, `angry`,
`surprised` or `sad`, with an `intensity` of 0 to 100.

**WebSocket.** Connect to the `WS` row of the public table at `ws://127.0.0.1:8000`, sending the same `Authorization` header on
the handshake. The socket carries one turn:

1. Send the request above as one JSON text message.
2. Receive `token` frames, then one `done` frame.
3. Keep the socket open to receive `proactive_line` frames until you close it.

| Frame | Shape | When |
|---|---|---|
| `"token"` | `{"type": "token", "data": "Wartime "}` | one word of `npc_response`, in order; they are cut from the finished reply, not streamed live from the model |
| `"done"` | `{"type": "done", "data": {...}}` | the full response of the REST call, plus `audio_bytes_b64` (string or `null`) |
| `"error"` | `{"type": "error", "data": "llm_timeout"}` | the turn failed; `data` is a code from the list below, and the server then closes the socket with code 1011 |
| `"proactive_line"` | `{"type": "proactive_line", "npc_id": "...", "content": "...", "reason": "...", "tick": 12}` | an NPC wants to speak first; polled every 0.5 s after the turn |

The `error` frame's `data` is one of `llm_unavailable`, `llm_timeout`, `llm_invalid_output`, `llm_output_blocked`,
`graph_unavailable` or `internal_error`. The first four and `graph_unavailable` are the same codes as the REST `503`s, and the
same advice holds: nothing was saved, so open a new socket and send the turn again.

The handshake is closed with code 1008 for a bad token, for more than one turn per second per key (burst 10,
`WS_DIALOGUE_RATE_LIMIT_TURNS_PER_SECOND`), and for more than 5 open sockets per key.

Two more reads: `GET /v1/dialogue/pending?player_id=` returns the NPC-initiated conversation intents waiting for a player.
It **consumes** them: every intent it returns is marked delivered, so call it once per poll from one process.
`GET /v1/npc/{npc_id}/trade/{player_id}` is described at the end of the quest section.

## `POST /v1/action`

The one route a game uses to change the world (DEC-383). The body is `{action_id, player_id, action}`; `action` has a `type` and
the fields of that type. Each action does one thing and the game composes them.

- `action_id` is a UUID the client makes. It is the idempotency key.
- The reply is `{"success": true, "data": <result>}`. Every result holds `action_id` and `type`, and carries `null` or an empty list
  in the fields its type does not use: `event_id`, `balances`, `relationship`, `standing`, `quest`, `next_quest_ids`.

```json
{"action_id": "6f1d6a1e-6d58-4f55-9c3b-2f6a1b9a4c11", "player_id": "player",
 "action": {"type": "move", "location_id": "market_square"}}
```

Result: `{"action_id": "...", "type": "move"}` and the other fields empty.

```json
{"action": {"type": "buy", "npc_id": "aldric_merchant", "item_id": "northern_spice_bundle", "price": 20}}
```

Result: `"balances": {"player": 80, "npc": 220}`. `price` is what the player pays, 1 to 5000, and must be at least the price
`GET /v1/npc/{npc_id}/trade/{player_id}` lists for the item now. The engine prices from the item's value in the graph and never
trusts the game's number as a price.

```json
{"action": {"type": "sell", "npc_id": "aldric_merchant", "item_id": "old_dagger", "price": 8}}
```

Result: `"balances"` as above. `price` is 1 to 1000 and must be at most what the NPC offers.

```json
{"action": {"type": "give_item", "npc_id": "aldric_merchant", "item_id": "ancient_amulet"}}
```

Result: `"balances": null`; the item changes hands for free.

```json
{"action": {"type": "change_relationship", "npc_id": "aldric_merchant", "trust": 5, "fear": 0, "affection": -2}}
```

Result: `"relationship": {"trust": 45, "fear": 3, "affection": 18}`, the NPC's feelings towards the player after the change. Each delta
is -15 to 15 and at least one must be non-zero.

```json
{"action": {"type": "change_reputation", "faction_id": "city_guard", "delta": 10}}
```

Result: `"standing": 35`, the player's reputation with the faction. `delta` is -100 to 100 and not zero.

```json
{"action": {"type": "report_event", "location_id": "market_square", "summary": "A stall burned down.",
            "event_type": "fire", "severity": 40, "witness_ids": ["lira_fence"]}}
```

Result: `"event_id": "<id>"`. `event_type` matches `^[a-z][a-z0-9_]{0,39}$`, `severity` is 0 to 100, `summary` up to 500 characters,
`witness_ids` is optional with at most 20 ids.

```json
{"action": {"type": "accept_quest", "quest_id": "aldric_deliver_quest"}}
```

Result: `"quest"` holds the quest view with `"status": "accepted"` (see the quest section).

```json
{"action": {"type": "complete_quest", "quest_id": "aldric_deliver_quest", "choice_id": "aldric"}}
```

Result: `"quest"` with `"status": "completed"`, and `"next_quest_ids": ["demo_patrol_duty"]`, the quests this completion offered.

Errors, all in the error envelope:

| Code | HTTP | Cause |
|---|---|---|
| `validation_error` | 422 | the body does not match the type; unknown fields are rejected |
| `NOT_FOUND` | 404 | the player, NPC, item, faction or location is not in the graph |
| `INSUFFICIENT_FUNDS` | 409 | the buyer cannot pay (`buy`, `sell`) |
| `ITEM_NOT_OWNED` | 409 | the item is not where the action needs it. A `buy` under the least price, or of an item with no price, is also reported with this code today |
| `RELATION_LIMIT_REACHED` | 409 | a relationship change went past the allowed bounds |
| `QUEST_NOT_FOUND` | 404 | no such quest or quest state |
| `QUEST_LOCKED`, `QUEST_TRANSITION_INVALID`, `QUEST_HAS_NO_DEFINITION`, `QUEST_DEFINITION_INVALID` | 409 | accept or complete from the wrong state, or the quest has no usable definition |
| `QUEST_OBJECTIVES_UNMET` | 409 | `details` lists the objective ids still open |
| `QUEST_CHOICE_REQUIRED`, `QUEST_CHOICE_UNKNOWN`, `QUEST_CHOICE_FINAL` | 409 | see the quest section |
| `ACTION_ID_REUSED`, `ACTION_IN_PROGRESS` | 409 | see below |

**Retry with the same `action_id`.** If a call times out, the connection drops or the answer is a `5xx`, send the same
`action_id` with the same body. If the first call finished, you get the stored result and nothing is applied twice. If it failed,
the id is released and the action runs again. Do not reuse an `action_id` for a different action: that is `409 ACTION_ID_REUSED`.
`409 ACTION_IN_PROGRESS` means the first call is still running; wait and resend. A rejected action (`4xx`) is released too, so
fix it and resend under the same or a new id.

**The gap DEC-383 accepts.** If the engine dies between committing to the graph and storing the result, a retry of
`change_relationship` or `change_reputation` applies the change a second time. The other types are safe to retry.

## Quests

A quest carries its own definition and its own completion checks (DEC-384); the game never reports progress. The game offers
the player a quest, sends `accept_quest`, and later sends `complete_quest`; the engine looks at the graph and decides.

**The definition** is stored as JSON on the quest in the graph:

| Field | Meaning |
|---|---|
| `title` | shown to the player |
| `objectives` | 1 to 10 of `{objective_id, objective_type, target_id, target_count}` |
| `item_rewards` | list of `{item_id, quantity}` |
| `currency_reward` | coins, 1 to 1000 |
| `reward_source_id` | who pays the coins; `"system"` mints them |
| `deliver_to_id` | the character a `deliver` objective hands the item to |
| `choices` | up to 4 branches, see below |

**The four checks.** Completing a quest tests each objective against the graph in one transaction:

| `objective_type` | Met when |
|---|---|
| `deliver` | the player owns the item `target_id` |
| `visit` | the player is at the location `target_id`, or left it after accepting the quest |
| `talk` | the NPC `target_id` has dealt with the player since the quest was accepted |
| `kill` | the character `target_id` is no longer active |

If any is unmet, `complete_quest` is `409 QUEST_OBJECTIVES_UNMET`, `details` names them, and nothing changes.

**Accept.** `accept_quest` works on a quest offered to the player and returns the quest view with status `accepted`; sending it
again returns the same state. A quest that was never offered, or whose predecessor is not finished, is `QUEST_LOCKED`.

**Complete and choices.** `complete_quest` checks the objectives, hands over the item, pays the reward, applies the choice's
reputation change and offers the next quests, all in one transaction. A quest with `choices` needs a `choice_id`: none is
`QUEST_CHOICE_REQUIRED`, one the quest does not list is `QUEST_CHOICE_UNKNOWN`. Each choice may override `deliver_to_id`,
`reward_source_id` and `currency_reward`, and adds a `faction_id` with a `reputation_delta`. The first completion fixes the choice:
repeating it with the same choice returns the same result, and another choice is `QUEST_CHOICE_FINAL`.

**The quest view** every quest result and the quest log hold:

```json
{"quest_id": "aldric_deliver_quest", "title": "Return the Ancient Amulet", "status": "accepted",
 "objectives": [{"objective_id": "deliver_amulet", "target_count": 1, "objective_type": "deliver", "target_id": "ancient_amulet"}],
 "choice_ids": ["aldric", "lira"], "chosen_choice_id": null, "currency_reward": null}
```

`status` is `offered`, `accepted`, `in_progress`, `completed`, `failed` or `expired`. `choice_ids` is empty for a quest without
branches, and `chosen_choice_id` is set once it is completed.

**The quest log** is `GET /v1/player/{player_id}/quests`: every quest state of the player as a list of quest views, newest
first, at most 100.

**The amulet fork** is the demo's example. The player owns `ancient_amulet`, and Aldric's quest `aldric_deliver_quest` asks for
it back, with two choices:

| `choice_id` | The amulet goes to | Pays | Reputation | Then offers |
|---|---|---|---|---|
| `aldric` | `aldric_merchant` | Aldric's own coins | `city_guard` +10 | `demo_patrol_duty` |
| `lira` | `lira_fence` | 80 coins from the system | `thieves_guild` +10 | `demo_missing_goods` |

```text
accept_quest   {quest_id: aldric_deliver_quest}                       -> status accepted, choice_ids [aldric, lira]
complete_quest {quest_id: aldric_deliver_quest, choice_id: lira}      -> status completed, chosen_choice_id lira,
                                                                         next_quest_ids [demo_missing_goods]
complete_quest {quest_id: aldric_deliver_quest, choice_id: aldric}    -> 409 QUEST_CHOICE_FINAL
```

**Trade.** `GET /v1/npc/{npc_id}/trade/{player_id}` returns `for_sale` and `would_buy`; each entry has `item_id`, `name`, `type`,
`opening_price`, `price` and `bargaining`. `price` is the least a `buy` accepts and the most a `sell` accepts right now, an open
bargain included. The NPC's bargaining limit is never returned. It is `404` for an unknown NPC or player.

## Health, readiness and the clock

`GET /health` needs no token. It reports liveness only and never touches the graph or the model:

```json
{"success": true, "data": {"status": "ok", "version": "<build sha>", "contract_version": 1}, "meta": null}
```

`version` is the build the container runs; if it is not the one you expect, the container is stale.

`GET /readiness` needs no token either, and also checks that the language model answers:

```json
{"success": true, "data": {"status": "ready", "llm": "ok"}, "meta": null}
```

`"status": "degraded"` with `"llm": "unreachable"` means dialogue will fail with `llm_unavailable`; the rest of the API still works.

**The clock.** `GET /v1/clock/state` returns `tick_id`, `game_time_seconds`, `mode`, `next_gossip_tick`, `next_event_tick` and
`engine_status` (each engine's last tick and last error). With `CLOCK_MODE=realtime`, the default, the engine ticks on its own.
With `CLOCK_MODE=game_driven` the game moves time:

```bash
curl -X POST http://127.0.0.1:8000/v1/clock/advance \
  -H "Authorization: Bearer $API_KEY_SECRET" -H "Content-Type: application/json" \
  -d '{"delta_ticks": 1, "game_time_seconds": 60}'
```

`delta_ticks` is 1 to 10 (default 1), `game_time_seconds` is 0 or more, and the optional `advance_time_field` names a calendar field
of the world to step. The reply lists what each engine did on the ticks that came due. In realtime mode this route is
`400 CLOCK_MODE_INVALID`.

## Admin

The admin routes are for designers and operators, not the game: seeding beliefs, goals and memories, forcing a gossip or event
tick, drafting and offering quests, reading engine status and metrics, and the generic graph reads and writes. They are served on
port 8081 only and need the `graph_admin` key. Every admin route is in the Admin API table above; the schema for each is in the
admin app's own `/openapi.json`. The designer dashboard is at `/server_ui` on the same port.
