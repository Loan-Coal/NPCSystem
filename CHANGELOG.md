# Changelog

All notable changes to NPC Engine will be documented here.

Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

> **Pre-history:** Phase 0 refactor history (27 services, issues 001–003, phases 0.1–0.5)
> is recorded in
> [planning/archive/STATUS_history_through_2026-05-28.md](planning/archive/STATUS_history_through_2026-05-28.md).
>
> Entries below dated before 2026-06 refer to a `project/` directory that is now
> `planning/`. They are left as written — a changelog records what happened,
> not where the files sit today.

---

## [Unreleased]

## [0.2.0] - 2026-12-14

Adds `POST /v1/action`, quests with machine-checked goals, and removes the old quest routes.

**What it does.** NPCs remember a player, change how they feel about them, and pass on news, which can get distorted on the way.
The engine keeps this in a Neo4j graph and writes dialogue with a local LLM (`qwen2.5:7b` through Ollama).

**Routes a game uses** (exact fields: `contracts/openapi.json`)
- `POST /v1/dialogue` and `WS /v1/ws/dialogue`: talk to an NPC. `GET /v1/dialogue/pending`: NPCs that want to talk to the player.
- `POST /v1/action`: the one way a game changes the world. Nine types: `move`, `buy`, `sell`, `give_item`, `change_relationship`,
  `change_reputation`, `report_event`, `accept_quest`, `complete_quest`. `GET /v1/player/{player_id}/quests`: the player's quests.
- `GET /v1/npc/{npc_id}/emotion`, `.../relationship/{other_id}` and `.../trade/{player_id}`: mood, standing and what it sells.
- `POST /v1/clock/advance` and `GET /v1/clock/state`: move and read game time. Gossip and routines run when time advances.
- `GET /v1/graph/nodes/{node_type}`: read the world. `GET /health` and `GET /readiness`: no key needed.

**Responses.** Every successful `/v1` response is `{"success": true, "data": ...}`.

**When the LLM fails.** HTTP 503, or a WS `error` frame, with the code `llm_unavailable`, `llm_timeout`, `llm_invalid_output` or
`llm_output_blocked`. The turn is not saved, so the game can send it again.

**Retrying an action.** Send a client-made UUID as `action_id`. The same id and body returns the stored result; the same id with a
different body is 409. A 5xx is not stored, so retry with the same id.

**Changed since 0.1.0**
- `POST /v1/action` works. A quest carries its own completion checks, and `complete_quest` pays the reward once.
- The amulet quest forks between Aldric and Lira, and the choice is final.
- An NPC keeps its own account of an event plus each version it was told; gossip no longer overwrites what a witness saw.
- The dialogue context cache is gone, and graph reads are warmed at startup.
- Removed: `POST /v1/quest/offer` and `POST /v1/quest/{quest_id}/choose`. Use `accept_quest` and `complete_quest`.

**Known limits**
- If Neo4j fails just after a reply, part of that turn can be saved.
- If the engine dies between the graph commit and storing an action result, retrying `change_relationship` or `change_reputation`
  applies it twice.
- If Neo4j restarts while the engine runs, the next reply is about 7 seconds slower.
- 12 seeded side quests have no checks and cannot be accepted through `/v1/action`. Existing worlds need a reset to get the amulet fork.
- An NPC can tell a stranger a memory that its secret should hide (ISSUE-510).

## [0.1.0] - 2026-12-08

The first tagged release (`engine-v0.1.0`), made so that the Unity game can start on its engine work.

**What it does.** NPCs remember a player, change how they feel about them, and pass on news, which can get distorted on the way.
The engine keeps this in a Neo4j graph and writes dialogue with a local LLM (`qwen2.5:7b` through Ollama).

**Routes a game uses** (exact fields: `contracts/openapi.json`)
- `POST /v1/dialogue` and `WS /v1/ws/dialogue`: talk to an NPC. `GET /v1/dialogue/pending`: NPCs that want to talk to the player.
- `GET /v1/npc/{npc_id}/emotion` and `GET /v1/npc/{npc_id}/relationship/{other_id}`: mood and standing.
- `POST /v1/clock/advance` and `GET /v1/clock/state`: move and read game time. Gossip and routines run when time advances.
- `GET /v1/graph/nodes/{node_type}`: read the world, for example its characters.
- `GET /health` and `GET /readiness`: no key needed. Readiness is `degraded` when the model is not installed.

**Responses.** Every successful `/v1` response, dialogue included, is `{"success": true, "data": ...}`.

**When the LLM fails.** The answer is HTTP 503, or a WS `error` frame, with the code `llm_unavailable`, `llm_timeout`,
`llm_invalid_output` or `llm_output_blocked`. The turn is not saved, so the game can send it again.

**Known limits**
- `POST /v1/action` is in the contract but does nothing yet: every action type returns an error. It is planned for 0.2.0.
- `POST /v1/quest/offer` and `POST /v1/quest/{quest_id}/choose` are deprecated. 0.2.0 replaces them with `/v1/action`, so do not
  build on them.
- `docs/API.md` still lists routes that no longer exist. Use `contracts/openapi.json`.
- An NPC can tell a stranger a memory that its secret should hide (ISSUE-510).
- If Neo4j fails just after a reply, part of that turn can be saved. If Neo4j restarts while the engine runs, the next reply is
  several seconds slower.

### Before 0.1.0

> **This section is not a complete log.** It was last touched 2026-08-14 and the repo has
> moved 161 commits since. Rather than reconstruct them and schedule the next drift, the
> authoritative records are named here (R4.6):
> [planning/ROADMAP.md](planning/ROADMAP.md) for what shipped and what is
> next, [planning/DECISIONS.md](planning/DECISIONS.md) for why, and
> `git log` for the rest. A release entry is written when a release is cut.

### Added
- **2026-08 remediation programme** (branch `remediation-2026-08`, phases R0–R4): gate
  integrity, eval measurement, product correctness and subtraction. Highlights —
  `/setup/*` no longer serves a plaintext API key unauthenticated (R0.1, DEC-231); Neo4j
  bolt is reachable from the host so `tests/integration` runs at all (R0.2, DEC-232); the
  gates that could not fail were deleted or made to (R1); the anti-hallucination *claim*
  was retired while its apparatus was kept as a regression test (DEC-250); Neo4j
  unavailability maps to HTTP 503 instead of a canned reply (R3.2); and `BaseEngine`'s
  signature-free `run_tick` became three real protocols checked at the wiring site (R3.5).
  Full sequence and per-task evidence in `planning/ROADMAP.md`.
- `make openapi` — prints the live OpenAPI schema; replaces the tracked `live_openapi.json`,
  deleted in R4.7 after it was measured four routes stale.
- `make harness-status` — prints what `make check` runs and every baseline's live value,
  so no document has to keep a copy of a number (R4.6).
- Optional `seed` on `LLMGenerateProtocol.generate()`, `generate_structured()` and `stream()`,
  honoured by all three adapters (`ollama` → `options.seed`, `openai` → `body["seed"]`, `mock`
  records it). Carried from `engines/dialogue/llm_config.yaml` through `EngineModelParams` and
  `DialogueLLMClient`; recorded in `RunConfig.seed` (EVAL-P20.0 / DEC-176)
- `scripts/probes/seed_reproduction_probe.py` + `make seed-probe` — measures byte-identical `npc_response`
  reproduction between two same-seed generation runs; exits non-zero below the gate
- `docs/overview.md` — entry-point TOC for game developers and contributors

### Fixed
- **Wall-clock values no longer leak into LLM prompts.** `context_builder._build_tier0_items`
  serialized the whole world state with no field stripping, putting `world.last_updated_at` into
  every prompt; `NON_PROMPT_NODE_FIELDS` also omitted `emotion_updated_at_tick` and
  `expires_at_tick`. All Tier-0 items now strip through that set. Measured effect: between-run
  `retrieved_context` drift fell from 145/145 records to 0/145, and eval reproduction rose from
  25.0% to 62.5%. Restores CLAUDE.md's "Idempotent assembly" rule (DEC-176)
- `CONTRIBUTING.md` — setup, test commands, and pre-merge checklist
- `CHANGELOG.md` — this file
- `project/proposals/archive/` — completed proposals archived here

### Changed
- `project/STATUS.md` — added project health snapshot header with badge placeholders
- `project/PATTERNS.md` — added Common Anti-Patterns section (migrated from `docs/LLM_GENERATION_GUIDE.md`)
- `README.md` — fixed broken link (`project_md_files/ARCHITECTURE.md` → `docs/ARCHITECTURE.md`)

### Removed
- `docs/LLM_GENERATION_GUIDE.md` — outdated code-generation meta-doc; unique content preserved in `project/PATTERNS.md`
- `project/proposals/WRITE_PATH_CONVERGENCE_P0.md` — implemented in Phase 0; moved to `archive/`
- `project/proposals/refactor.md` — implemented in Phase 0.2; moved to `archive/`
