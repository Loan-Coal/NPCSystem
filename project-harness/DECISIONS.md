# Decisions Log

Non-obvious architectural choices. Each entry explains what was decided and why,
so future maintainers can judge edge cases without re-deriving the rationale.

## DEC-146: Transcript schema v2 — hard break, no v1 compatibility
**Date:** 2026-07-31 · **Status:** ✅ ACCEPTED (approved 2026-07-31) · **Gates:** `EVAL-P1.3` (and therefore
every later EVAL-P phase) · **Drives:** `evals/eval_records.py`, `evals/run_config.py`, `evals/retrieved_item.py`
**Context:** `TranscriptFile` (DEC-144) is `frozen=True` at `version: 1` and carries only `generated_at` +
`records`. It cannot answer "what produced this run?" — there is no config block, no `k`, no `gen_id`, no
`git_sha`, no golden-set version, no per-turn timing, and no retrieved context. Every downstream capability
in the EVAL-P program (statistics over repeats, retrieval decomposition, calibration keyed to a record,
A/B comparison) needs at least one of those. Because the model is frozen, these are not additive fields —
adding them is a schema migration with a compatibility decision.
**Decision:** Bump `_TRANSCRIPT_VERSION` to **2** as a **hard break**. `read_transcript` raises a new
`TranscriptVersionError` naming both the expected and found version when `version != 2`. No v1 reader, no
migration shim, no `Optional`-with-default softening.
- `TranscriptFile` gains: `gen_id: str`, `k: int`, `config: RunConfig`.
- `GenerationRecord` gains: `repetition: int`, `duration_ms: int`, `retrieved_context: tuple[RetrievedItem, ...]`.
- `RunConfig` (new, frozen): `prompt_version`, `generation_model`, `temperature`, `top_p`, `max_tokens`,
  `judge_model`, `retrieval_profile`, `git_sha`, `golden_set_version`. **No `seed` field** — see Trade-off.
- Generation output moves to a directory artifact `evals/generations/<gen_id>/{meta.json,outputs.jsonl}`
  (gitignored), alongside the existing single-file transcript path.
**Rationale:** A hard break costs nothing here and an optional-field migration costs permanently.
`e2e/transcripts/` is gitignored (`.gitignore:24`) and `evals/generations/` will be too — **no v1 transcript
is tracked anywhere in the repo**, so there is literally nothing to migrate. The alternative (all-new-fields-
optional, stay at v1) makes the published schema permanently ambiguous about which runs carry a config block
and which do not — which is precisely the reproducibility hole this program exists to close, re-introduced at
the schema level. A hard break also fails loud on a stale local artifact instead of silently scoring it with
a missing config.
**Trade-off:** Any transcript sitting in a developer's untracked `e2e/transcripts/` becomes unreadable and
must be regenerated (~20 min). Accepted: they are throwaway artifacts by design.
**`seed` is deliberately absent.** `LLMGenerateProtocol.generate()` (`engines/llm/protocols.py`) has no `seed`
parameter and `ollama_adapter.py` never sets `options.seed`. A `seed` field would be permanently `None` — a
reproducibility claim the engine cannot honour. Adding real seed support changes a Protocol shared by three
adapters (ask-gate) and is parked. Until then the report states `temperature=0.15`, **not** "deterministic".
**Alternatives rejected:** (a) additive optional fields at v1 — permanent schema ambiguity, above;
(b) a sibling `meta.json` with the transcript untouched — splits one logical artifact across two files that
drift apart, and the record-level fields (`repetition`, `duration_ms`, `retrieved_context`) cannot live there anyway.

---

## DEC-147: The `evals/` boundary contract — one sanctioned adapter, everything else src-free
**Date:** 2026-07-31 · **Status:** ✅ ACCEPTED (approved 2026-07-31) · **Gates:** `EVAL-P0.2`, `EVAL-P0.3`
· **Drives:** `evals/engine_adapter.py`, `evals/__init__.py`, `evals/retrieval_runner.py`, `Makefile`
**Context:** The stated intent is that `evals/` be publishable standalone — harness, schemas and a synthetic
fixture set — while the engine stays private. DEC-143 and the EVAL-B block already assert "`evals/` stays
src-free", and `judge_config.py` / `preconditions.py` / `matchers.py` honour it with local exception classes.
**That claim is currently false.** `evals/retrieval_runner.py` imports five `npc_engine` modules:
`npc_engine.graph.graph_reader` (`:104`), and `npc_engine.config`, `npc_engine.graph.infra.db`,
`npc_engine.retrieval.embedding_index`, `npc_engine.retrieval.vector_store_factory` (`:238-241`). It genuinely
needs in-process access to the embedding index and the Neo4j driver — this is not gratuitous.
Two further inconsistencies block any consolidation: `evals/` has **no `__init__.py`**, and it runs two
incompatible entry conventions — flat imports (`import preconditions`; `python evals/runner.py`; works only
because `pyproject.toml` sets `pythonpath = [..., "evals"]`) versus package imports
(`from evals.retrieval_matchers import …`; `python -m evals.retrieval_runner`).
Separately, **no gate covers `evals/` at all**: `lint` is `ruff check src/`, `type` is `mypy src/`,
`scripts/check_rules.py:108` iterates `src/npc_engine`, `docstring_audit.py` scans `src/`, and
`rules_baseline.txt` holds zero `evals/` entries. The one directory intended for publication is the one
directory with no enforcement.
**Decision:** Define the boundary explicitly rather than aspirationally.
1. **Exactly one module — `evals/engine_adapter.py` — may import `npc_engine`.** It exposes a narrow surface
   (`build_retrieval_stack()`, `known_event_ids(session, npc_id)`) and nothing else. Every other `evals/`
   module is src-free, enforced by an AST-scanning guard test, not by convention.
2. **Prefer HTTP over the adapter.** Where the engine already exposes a route, `evals/` uses it and does not
   touch the adapter: entity vocabulary via `GET /v1/graph/nodes/{node_type}?limit&offset`, knowledge via
   `GET /v1/graph/edges/KNOWS_ABOUT/{src}/{dst}`, retrieved context via `GET /v1/admin/debug/retrieval`.
   The adapter exists only for what has no route (in-process vector search).
3. **Reading a `src/` YAML file is not a src import.** `judge_config.py:87` already globs
   `src/npc_engine/engines/*/llm_config.yaml`; `RunConfig` resolution does the same. Files are data.
4. **`evals/` joins the lint gate** (`make lint` covers `src/ evals/`). mypy and docstring coverage are
   deferred until the ruff pass reveals the real violation count.
5. **The eval dashboard lives inside `evals/`**, as its own small FastAPI app (`python -m evals dashboard`)
   importing the evals package directly. It is *not* added to `src/npc_engine/api/`, and it is distinct from
   the game-designer dashboard already served at `/dashboard`.
**Rationale:** "Src-free" as an unenforced convention lasted exactly as long as it took one runner to need a
vector store. A single named exception plus a mechanical guard is honest and survives; a blanket rule that is
already violated is not. Keeping the dashboard inside `evals/` is what makes "copy the directory plus one
stub" a real extraction path rather than an aspiration — if the UI imported `npc_engine`, publication would
require a rewrite.
**Trade-off:** The published `evals/` directory ships one module that will not import on a machine without the
engine. Accepted: that module is the documented seam, its absence degrades exactly one runner
(`eval-retrieval`), and the synthetic fixture set exercises every other path.
**Alternatives rejected:** (a) port `retrieval_runner` to pure HTTP — `/v1/admin/debug/retrieval` returns an
already-assembled context with tier/priority flattened, so raw vector-search ranking is not recoverable and
retrieval metrics would silently change meaning; (b) accept the violation and drop the src-free claim — gives
up the publication story, which is the program's main deliverable.

---

## DEC-148: Legacy eval targets consolidate into one CLI via aliases, deleted last
**Date:** 2026-07-31 · **Status:** ✅ ACCEPTED (approved 2026-07-31) · **Gates:** `EVAL-P6.3`, `EVAL-P7`
· **Drives:** `evals/__main__.py`, `Makefile`, `evals/dashboard/`
**Context:** Seven eval entry points have accreted: `make eval`, `eval-report` (a bare alias for `eval`),
`eval-anti-hallucination`, `eval-llm`, `eval-llm-demo`, `eval-retrieval`, `eval-combined` — plus the two-phase
`eval-generate` / `eval-judge` added by DEC-144, which were explicitly "purely additive". The end state must be
one coherent pipeline, not old and new runners living side by side. But a naive cutover is blocked:
`generate_runner._build_yaml_records_for_case` records only `tone_judge`/`affirms_judge`
(`_LLM_JUDGE_KINDS`, `:36`), leaving `min_length`, `keyword_none`, `schema`, `in_set`, `range` and
`keyword_any` in `runner.py`'s inline pass and returning `None` for grounded anti-hallucination cases
(`_build_ah_record:129`). **The transcript path therefore scores a strict subset of `make eval` and cannot
replace it today.**
**Decision:** Consolidate in three ordered moves, each independently green:
1. **Close the coverage gap first.** Every deterministic expectation becomes a transcript record, so scoring
   a transcript reproduces `make eval`'s per-case verdict exactly — asserted case-by-case against a recorded
   fixture, not assumed.
2. **Introduce `python -m evals <verb>`** (`generate`, `score`, `judge`, `calibrate`, `report`, `retrieval`)
   and reduce all seven legacy make targets to one-line aliases delegating to it. Muscle memory and any
   external reference keep working; the gate stays green at every commit; nothing is orphaned.
3. **Delete the aliases last**, as a separate final step, once nothing references them.
The CLI is the intermediate surface, not the destination: the eventual driver is the engine-developer-facing
dashboard (DEC-147 §5), which imports the same verbs in-process.
**Rationale:** Ordering is the whole decision. Deleting targets before step 1 would silently reduce what is
being measured — the anti-hallucination guarantee is computed from `keyword_none` and `affirms_judge`
failures inside guard cases (`summary._tally_failures`), and `keyword_none` is one of the kinds the transcript
path currently drops. A hard cutover would also be one large commit that cannot be made green incrementally,
violating the one-step-one-commit rule the roadmap is built on.
**Trade-off:** The seven targets survive one phase longer than strictly necessary, and the alias layer is
throwaway work. Accepted — it is minutes of work and it is what keeps every intermediate commit green.
**Related defect (blocking a comparable headline):** `judge_runner._to_result_dict` sets
`case_id = record_id` (e.g. `case_adv_x:tone_judge:0`), and each guard case emits two records, so
`summary` reports **74** guard turns where `make eval` reports **37**. The two headlines describe the same
run with different denominators. Logged as **ISSUE-123**, closed in `EVAL-P6.2`.
**Alternatives rejected:** (a) keep all seven targets as the public surface and unify only underneath — the
published harness still presents seven entry points, which reads as accretion; (b) hard cutover in one phase —
one un-greenable commit, and it would ship the coverage regression described above.

---

## DEC-144: EVAL-B4 — Two-phase generate→judge transcript architecture
**Date:** 2026-06-23
**Context:** The inline eval pipeline (runner.py / anti_hallucination_runner.py) mixes
generation and judging in one pass, making it impossible to re-score saved responses
with a different judge model (e.g. to compare mixtral:8x7b vs llama3) or to audit
judge decisions separately from engine behavior.
**Decision:** Split evaluation into two independent phases:
1. **Generate pass** (`evals/generate_runner.py`, `make eval-generate`): POSTs
   `/v1/dialogue` for every LLM-judge expectation in the YAML case suite and for every
   refusal case in the anti-hallucination fixture. Each response is bundled with its
   criteria string and expected polarity into a `GenerationRecord` (Pydantic v2, frozen),
   and all records are written to a `TranscriptFile` under `e2e/transcripts/`.
2. **Judge pass** (`evals/judge_runner.py`, `make eval-judge`): reads a saved transcript,
   calls `matchers._run_binary_judge(criteria, content)` per record, applies
   `expected_polarity` (pass_on_yes → score is True; pass_on_no → score is False;
   None → inconclusive/False), and feeds `JudgedRecord` objects through the existing
   `summary.summarize` / `report.write_report` pipeline via `_to_result_dict`.
Grounded anti-hallucination cases (deterministic substring check) are excluded from
the two-phase pipeline — they stay in `anti_hallucination_runner.py`.
Scenario tests accumulate `GenerationRecord`s in a session-scoped store; the autouse
`persist_scenario_records` fixture in `e2e/scenarios/conftest.py` writes a transcript
at session teardown. The existing `make eval` / `make eval-anti-hallucination` targets
are unchanged — the two-phase targets are purely additive.
**Rationale:** Generate-once / judge-many enables independent judge model comparison
without re-calling the engine. Separating generation from judging also decouples LLM
latency (engine dialogue) from judge latency (Ollama mixtral), making partial re-runs
cheap. The shared `GenerationRecord` model unifies the output of all three eval
surfaces (YAML runner, anti-hallucination fixture, scenario tests) into one schema.

## DEC-139: ISSUE-107 — memories_recalled added to DialogueResponse; port return type changed
**Date:** 2026-06-19
**Context:** Callers of `POST /dialogue` had no visibility into which Memory node IDs
the NPC's context actually retrieved. Without this, game clients cannot trigger UI
effects (glowing portrait, "memory surfaced" animation) tied to recalled memories.
**Decision:** Add `memories_recalled: tuple[str, ...]` to `DialogueResponse` (default `()`).
Change `DialogueContextPort.build_context` return type from `str` to `tuple[str, list[str]]`.
`Neo4jDialogueContextAdapter.build_context` parses the serialized context JSON and extracts
IDs from the `"memories"` and `"player_memories"` keys. The IDs are threaded from adapter →
handler via a closure (`memory_ids_captured: list[str]`) rather than changing
`execute_with_degradation`'s factory signature.
**Rationale:** Closure captures the IDs without changing the degradation helper's contract.
Parsing JSON for IDs in the adapter avoids bloating `build_serialized_context`'s return type.
`build_serialized_context` continues to return `str`; only the port-level return type changed.

## DEC-138: ISSUE-071 — SystemStateContext Tier-0 block grounding dialogue in live engine state
**Date:** 2026-06-19
**Context:** NPCs could offer trades when their inventory was empty, or re-offer quests
the player had already completed, because the context pipeline had no access to live
engine state (item counts, quest status). These are facts that the LLM must not contradict.
**Decision:** Add a new `SystemStateContext` Pydantic model (`engines/dialogue/system_state_context.py`)
with `npc_can_trade`, `npc_item_count`, and `player_quest_status`. `resolve_system_state` is
called in the route (`api/routes/dialogue.py`) and passed into `handler.handle()`.
`context_builder._build_tier0_items` receives it as an optional parameter and, when present,
appends a `ContextItem(key="system_state", tier="tier0", priority=97, pinned=True)`.
A matching rule in `prompts/dialogue/system_state_v1.yaml` is appended to the system prompt.
**Rationale:** Tier-0 is pinned and never evicted, guaranteeing these constraints survive
token budget trimming. Lazy imports inside `resolve_system_state` prevent circular imports
between the `engines` and `graph` layers. Route injection (not handler injection) keeps the
session lifetime at the request boundary, consistent with the session-ownership rule.

## DEC-137: ISSUE-096 — per-NPC traits via TraitReadPort injection into EmotionUpdater
**Date:** 2026-06-19
**Context:** `EmotionUpdater` held a single shared `EmotionModelProtocol` instance. When
`trait_modulated` was selected, all NPCs used `_DEMO_DEFAULT_TRAITS` (fear=1.5, etc.)
regardless of their individual personalities.
**Decision:** Add optional `trait_reader: TraitReadPort | None = None` to
`EmotionUpdater.__init__`. When injected, each `apply_event_shock` and `apply_dialogue_mood`
call fetches the NPC's personality trait multipliers via `get_npc_traits(npc_id=npc_id)` and
instantiates a `TraitModulatedEmotionModel(traits=traits)` for that call. No shared state;
each call is independent (pure). Created `TraitReadPort` Protocol in
`engines/ports/trait_read_port.py` (one method: `get_npc_traits`). The graph-layer
`Neo4jTraitReadRepository` implementation is deferred to slice-2 wiring.
**Rationale:** Constructor injection at the boundary, per the DIP rule. The fallback
(`self._model`, default `VadEmotionModel()`) is preserved when `trait_reader=None`, so all
existing callers that don't inject a reader continue to work unchanged.

## DEC-136: ISSUE-094 — need/event trigger producers via IntentGraphPort injection
**Date:** 2026-06-19
**Context:** `ProactiveDialogueTick._collect_candidates` only collected memory candidates
via `ProactiveDialogueEngine.check_trigger`. The router's `"need"` and `"event"` source
values were declared but never produced (slice-2 placeholder).
**Decision:** Add optional `intent_repo: IntentGraphPort | None = None` constructor
parameter to `ProactiveDialogueTick`. When provided:
- `_collect_need_candidates` calls `get_unmet_needs(npc_id)` per pair and produces
  `TriggerCandidate(source="need", priority=need["intensity"])`.
- `_collect_event_candidates` calls `get_witnessed_events(npc_id, since_tick=tick_id-RECENT_EVENT_LOOKBACK_TICKS)`
  per pair and produces `TriggerCandidate(source="event", priority=event["severity"])`.
Both helpers synthesise a `ProactiveTrigger` (reusing `memory_id`/`memory_content`/`memory_vividness`
fields to carry the need/event data) so the existing `generate_line` pipeline is unchanged.
Added `"witnessed_event"` to `ProactiveReason` Literal (additive, no existing callers broken).
Default `intent_repo=None` preserves full backward compatibility for existing wired callers.
**Rationale:** Pure injection at the constructor boundary — no scheduler change, no layer
violation. The in-process router already handles multi-source priority; adding producers is
the minimal change that makes the `"need"` and `"event"` router paths live.

## DEC-135: ISSUE-097 — in-memory plateau tracker on DirectorTick (not RELATES_TO edge)
**Date:** 2026-06-19
**Context:** `DirectorTick` always passed `relationship_plateau_ticks=0` to `decide()`, so the
`relationship_catalyst` beat could never fire. Two storage options: (A) store the per-pair
Standing-band-change counter on the RELATES_TO edge (`plateau_ticks` property), (B) keep it
in-memory on the `DirectorTick` instance.
**Decision:** Option B — in-memory dict on `DirectorTick`: `_plateau_tracker` maps
`(npc_id, player_id) → (last_standing: Standing, consecutive_ticks: int)`.
Not persisted across restarts. The director recovers within one full cycle (≤ PLATEAU threshold ticks)
after restart — acceptable for a beat injector. No graph schema change, no transaction overhead.
**Why not A:** Writing to the RELATES_TO edge on every tick would add a graph write inside the
director's hot tick loop (currently read-only); the edge schema would need a new field (schema change
requiring approval). The in-memory approach is simpler, correct, and avoids write amplification.

## DEC-134: ISSUE-108 — advance_step uses emit_scheme_step_atomic; SchemeStepInput gains event fields
**Date:** 2026-06-19
**Context:** `SchemingEngine.advance_step` called `add_scheme_step` which created a SCHEME_STEP
edge pointing at an `event_id` with no guarantee the Event node exists. `SchemeAdvanceTick`
already uses `emit_scheme_step_atomic` (Event + SCHEME_STEP in one transaction). The manual
path should do the same.
**Decision:** Inject `TypeRegistry` into `SchemingEngine.__init__` (optional, raises
`RuntimeError` in `advance_step` when absent). `SchemeStepInput` gains `npc_id`, `goal`,
`location_id` (replacing `event_id`); `advance_step` generates the event_id internally, builds
a covert Event via `build_covert_event_props`, validates it, and calls `emit_scheme_step_atomic`.
Tick_id defaults to 0 (the tick is not available at the manual-advance call site).
**Why this way:** `SchemingEngine.advance_step` has no production callers — all live advancement
goes through `SchemeAdvanceTick`. Changing the interface is safe and makes both paths consistent.
No schema change (event node already supports all required fields).

## DEC-133: ISSUE-112 — activate WITNESSED edges via EventTemplate.src_character_id (optional field)
**Date:** 2026-06-19
**Context:** `_record_witnesses` in `EventHandler` was dead code — it read `src_character_id` from
`raw_props` but `_build_event` never set it, so `actor_id` was always None. The fix had two options:
(A) add `src_character_id: str | None = None` to `EventTemplate` and propagate it through `_build_event`;
(B) drop the dead block entirely.
**Decision:** Option A. `src_character_id` is already an optional field in `event.yaml` (no schema
change needed). Adding it to `EventTemplate` as optional keeps the witnessing mechanic alive for
character-centric event templates that specify an actor, while autonomous templates (no actor) continue
to skip witnessing unchanged. The actor is excluded from the `witness_ids` list to avoid self-witness.
**Why not B:** Witnessing is a designed mechanic; dropping it would require a schema or port cleanup
and would lose the capability permanently. A is non-breaking and costs one optional field.

## DEC-132: Performance strategy — measure-first, evidence-gated; no wholesale Python→compiled rewrite; Kùzu as graph direction
**Date:** 2026-06-19
**Context:** A proposed phase was a wholesale rewrite of hot/orchestration code from Python to a compiled
language (Rust/C++) for latency/RAM, motivated by "Python is slower" + felt turn latency + FPS contention
(the engine runs on the player's PC beside Unity). Code review found a dialogue turn is ONE LLM call
(`dialogue_handler.py:179-186`) dominating wall-clock; context assembly is sequential with no `asyncio.gather`
(`context_builder.py:516-534`); a cache exists but the cold path is heavy; and **no latency measurement exists
anywhere** (SHIP-10 unchecked). The CPU-bound Python glue is ~2-3% of a multi-second turn (estimate).
**Decision:** Do NOT do a wholesale rewrite. Adopt an evidence-gated order:
1. Instrument per-stage latency (interactive vs background, cold-start isolated) — Phase EVAL.
2. Take language-agnostic interactive wins: preload the model (kills first-dialogue cold-start), stream the
   first token over the existing WS `chunk` path, `asyncio.gather` + warm the graph cache.
3. **Graph direction = evaluate-and-likely-adopt Kùzu** (MIT, embedded, no JVM, no Bolt) — wins on licensing
   (vs Neo4j GPLv3), RAM/FPS, and graph latency at once; advances OD-Ship-graph (DEC-124). Time-box a porting
   spike; Cypher-dialect cost over `graph/` is the gating unknown.
4. Throttle/de-prioritize background ticks so simulation never steals CPU/VRAM from render or dialogue.
5. A selective PyO3/Rust extension of a SINGLE hot function only if step 1 proves it CPU-bound — never a
   wholesale port, never on a long-lived branch (merge-hell risk: solo dev, ~2000 tests, and no
   golden-transcript net to port against until Phase EVAL builds one).
**Why:** Felt latency is I/O-bound (LLM + un-gathered, JVM-hosted, cold-cache graph), not interpreter speed;
the live-game design means only the interactive dialogue path must be fast and it is model-bound. Every
proportionate move beats a rewrite on the stated goals. From the 2026-06-19 adversarial roadmap critique.
**Scope:** Phases EVAL + PERF (see ROADMAP "Next+1").

## DEC-131: Integration-readiness — setup routes public-on-localhost; no CORS (native Unity)
**Date:** 2026-06-19
**Context:** SHIP-05b (Unity wizard) must call setup-validate + setup-config on first launch, but every route
except `/health`,`/readiness`,`/dashboard` requires an API key (`auth/middleware.py`) — and on first run no
engine key exists yet (chicken-and-egg). The client target is native desktop Unity (DEC-125).
**Decision:**
- **Setup routes are auth-exempt and localhost-only.** Add `/setup/*` to the public-path list in
  `auth/middleware.py`; rely on the existing `127.0.0.1` bind (`stack_launcher.py`) so they are unreachable
  off-box. The localhost boundary is the trust boundary — no token bootstrap needed.
- **No CORS middleware.** A native desktop Unity client is not a browser; CORS is a browser-only concern.
  Revisit only if a WebGL/browser build is ever targeted.
- **The path-B cloud API key persists plaintext** in `~/.npc_engine/wizard_config.json` by design — it is the
  player's own key on their own machine; document the location/perms, do not build a keychain.
**Why:** Simplest correct bootstrap for a single-machine bundle; the OS process boundary + localhost bind
already provide the isolation a generated local token would. From the 2026-06-19 adversarial roadmap critique.
**Scope:** Phase INTEG (INTEG-01..05). Also harden the validate route's `api_url` probe (https + host sanity)
to close an SSRF-shaped primitive (`path_validator.py`).

## DEC-130: Resolved issues archived out of ISSUES.md into archive/ISSUES_RESOLVED.md
**Date:** 2026-06-19
**Context:** ISSUES.md had grown to 1438 lines / 137 KB, 83 of its 117 entries `[FIXED]`.
CLAUDE.md mandates reading ISSUES.md at the start of every session, so the closed
entries were taxing every session read for no live value.
**Decision:** Move all `[FIXED]` entries to `project-harness/archive/ISSUES_RESOLVED.md`
(single append-only file in the existing `archive/` folder). ISSUES.md now holds open
issues only (34 entries, 438 lines). Entries are relocated, not deleted — IDs and order
preserved; next-id lookup must consult both files. Chose the archive folder over top-level
because `archive/` already holds superseded harness records (old ROADMAPs, STATUS history)
and resolved issues are the same category.
**Workflow change:** When an issue is fixed, mark `[FIXED]` + `**Fixed:**` line, then move
it to the archive (documented in the ISSUES.md rules block). CLAUDE.md's "Issues log"
section still describes only the in-place `[FIXED]` step — update it there if this becomes
the standing convention.

## DEC-129: SHIP-05 wizard split — P0 backend layer now, P1 Unity screen later
**Date:** 2026-06-18
**Context:** SHIP-05 "first-run wizard UX" is in P0 (platform-agnostic). DEC-125 already decided the
wizard UI targets Unity/C#. These two facts conflict: a Unity screen cannot be built until the Unity
project exists (P1 work). Two pure options were: (A) block SHIP-05 entirely until P1, or (B) build
a Python TUI as a throwaway placeholder. Both are worse than a third option.
**Decision:** Split SHIP-05 into two sub-items:
- **SHIP-05a (P0):** Backend data layer only — `wizard_config.py` (LLMPath enum + WizardConfig Pydantic
  model + JSON persistence to `~/.npc_engine/wizard_config.json`) and `path_validator.py` (async
  validation for path A: Ollama running + model present; path B: HTTP probe of the API endpoint with
  the supplied key). No screen, no TUI. These are the testable, platform-agnostic primitives that the
  Unity wizard (SHIP-05b) will drive from C#.
- **SHIP-05b (P1):** Unity setup screen that presents the A/B choice, collects the API key for path B,
  calls the validator (via the engine's `/setup/validate` endpoint or by reading the config file), and
  writes `wizard_config.json`. Grouped with SHIP-06/07/08 Unity client work.
**Why not a Python TUI:** A console popup before the Unity window is non-commercial and would not be
copied by a studio — it undermines the B2B integration reference that DEC-125 prioritised.
**Why not block entirely:** The backend primitives are genuinely platform-agnostic and are testable
independently. Building them now means SHIP-05b (Unity) is pure UI wiring with no logic to implement.
**Modules (SHIP-05a):** `src/npc_engine/setup/wizard_config.py`, `src/npc_engine/setup/path_validator.py`.
**Config file location:** `~/.npc_engine/wizard_config.json` (user home dir, created on first wizard run).
**API surface for SHIP-05b:** `load_wizard_config()` / `save_wizard_config()` from `wizard_config.py`;
`validate_path_a()` / `validate_path_b()` from `path_validator.py` (both async, return a typed result).

## DEC-128: SHIP-04 Neo4j launch strategy — detect-and-launch with PATH-based install check
**Date:** 2026-06-18
**Context:** SHIP-04 requires a Neo4j launch strategy for end-user machines (Docker is excluded — the
goal is "no Docker"). Neo4j Community GPLv3 bundling question is deferred to OD-Ship-graph (DEC-124).
**Options considered:**
- A. Detect-and-launch: check if Neo4j is already running (HTTP health on :7474); if not, check if
  `neo4j` binary is on PATH and launch `neo4j console` as a child process. Raise
  `Neo4jNotInstalledError` if not found — surface install instructions.
- B. Bundled tarball: download and extract Neo4j Community alongside the game binary on first run.
  Fully automated but adds ~250 MB download + JRE bundling complexity.
- C. Require Neo4j Desktop as a prerequisite: narrower install path, no PATH guarantee.
**Decision:** Option A for SHIP-04. Mirrors the Ollama pattern from SHIP-03
(`neo4j_manager.py` → `is_running/is_installed/launch`). Option B deferred to SHIP-09 (full
distribution); the `Neo4jManager` design is open/closed so a "download and unpack" code path
can be added as a new method without editing existing callers.
**Modules:** `neo4j_manager.py` (is_running/is_installed/launch/get_bolt_url),
`stack_launcher.py` (Neo4j → Ollama → uvicorn orchestration), `scripts/launcher.py`
(PyInstaller entry point), `packaging/npc_engine.spec` (PyInstaller build recipe).
**Exit codes for launcher.py:** 0=clean, 1=unknown, 2=Neo4j not installed, 3=Neo4j startup failed,
4=Ollama not installed.

## DEC-127: `src/npc_engine/setup/` added as a rank-1 package for SHIP-03 first-run bootstrap
**Date:** 2026-06-18
**Context:** SHIP-03 requires VRAM detection, Ollama process management, and model-tier selection logic
that runs before the engine starts. These don't belong to any existing layer (api/engines/graph/config);
they are pre-runtime utilities with no engine deps.
**Decision:** Add `src/npc_engine/setup/` as a rank-1 package (peer to `config`/`utils`/`common`).
It imports only stdlib and `httpx`; it never imports from `engines`, `services`, `graph`, `retrieval`,
or `api`. `check_layers.py::LAYER_RANK["setup"] = 1` enforces this.
**Modules:** `model_tiers.py` (tier constants + selector), `vram_detector.py` (nvidia-smi detection),
`ollama_manager.py` (process + API lifecycle), `first_run_flow.py` (async orchestrator).
**CLI entry point:** `scripts/setup_local.py` — called by the game launcher (SHIP-04) on first run.
**Why not `scripts/`:** The modules have unit tests (import them as `npc_engine.setup.*`) and are
structured enough to warrant a package. A standalone `scripts/` dir cannot be easily unit-tested
under the existing pytest layout.

## DEC-126: SHIP-02 BYO-API path is one OpenAI-compatible adapter (not provider-specific)
**Date:** 2026-06-18
**Context:** SHIP-02 (DEC-124 path B — bring-your-own API key) needs a hosted-API LLM backend
behind `LLMClientProtocol`. The roadmap left the provider open ("an Anthropic / OpenAI-compatible backend").
**Decision:** Ship a single `OpenAICompatibleAdapter` registered as backend `"openai"`, talking the
OpenAI `/chat/completions` wire format against a **configurable `base_url`** (`OPENAI_API_URL`). One file
covers OpenAI, OpenRouter, Groq, Together, DeepSeek, and local OpenAI-compatible servers (LM Studio,
llama.cpp `--api`), so "provider choice" reduces to base-url + model selection with no engine edits — the
broadest coverage per the OCP add-by-new-file seam (`engines/llm/factory.py:register_backend`).
**Structured output:** first slice uses `response_format={"type":"json_object"}` (widely supported) and
parses the message content as JSON, mirroring the Ollama adapter; strict `json_schema` response_format is
a deferred enhancement (logged as an issue). A provider-native Anthropic adapter remains a future
additive backend if a buyer requires the Messages API specifically.

## DEC-125: SHIP-01 — demo-game client platform is Unity (resolves OD-Ship-platform)
**Date:** 2026-06-18
**Context:** SHIP-01 / OD-Ship-platform gates all of P1/P2 of the Shippable-demo-game program and shapes
the SHIP-05 first-run wizard. Options were Unity, a web/browser client, or Ren'Py.
**Decision:** **Unity.** It doubles as the studio integration reference — a studio can copy the C# REST/WS
client directly — and ties into the deferred `Phase X — Unity SDK` (SX.2). Web would reach "players react"
faster but does not serve as the B2B integration proof; Ren'Py is the weakest integration reference.
**Consequence:** P1 client work (SHIP-06/07/08) and the SHIP-05 wizard UI target Unity/C#. The engine stays
a pure REST/WS server (DEC-124); no engine code is Unity-aware. OD-Ship-graph (Neo4j copyleft) remains
deferred until a demo actually runs.

## DEC-123: R006 baseline — five dialogue-cluster functions accepted over 40 lines
**Date:** 2026-06-17
**Context:** SEV-24 dialogue cluster migration introduced or touched five functions that
exceed the 40-line R006 limit. All five cases are driven by mandatory multi-line docstrings
(Args/Returns/Raises sections required per CLAUDE.md) rather than logic complexity.
Splitting any of them would produce artificial helper functions with no independent utility.
**Functions accepted:**
- `DialogueHandler.__init__` (44 lines) — pure attribute assignment; no extractable logic.
- `DialogueHandler.handle` (41 lines) — single-concern orchestrator; was pre-existing.
- `apply_dialogue_relation_deltas` (42 lines) — 14-line Args section; body is 19 lines.
- `Neo4jDialogueRepository.apply_relation_deltas` (52 lines) — 22-line docstring; retry already extracted to `_apply_first_contact_retry`.
- `Neo4jDialogueContextAdapter.build_context` (47 lines) — 16-line docstring; body is a single session-scoped call.
**Decision:** Re-baseline with `make check-rules-update`. Do not split.

## DEC-076: `dependencies_engines.py` accepted at 333 lines (300-line exception)
**Date:** 2026-06-09
**Context:** EXP-10 s2 and EXP-52 s2 added `get_proactive_dialogue_engine()`, `get_reputation_engine()`,
`_CharacterReaderWrapper`, and corresponding wiring in `get_tick_scheduler()`. The file was 243 lines
before; it is now 333.
**Options considered:**
  1. Split into `dependencies_engines_advanced.py` — would create two composition roots with unclear
     ownership boundary; `get_tick_scheduler()` must import from both, defeating the split.
  2. Accept with this entry.
**Decision:** Option 2. This is the sole composition root for engine singletons (DEC-042 rationale).
Every new engine that wires into the scheduler must touch this file. Splitting it creates indirection
without real encapsulation. Do not grow past 400 lines without creating a per-engine submodule pattern.

## DEC-077: `config.py` accepted at 309 lines (300-line exception)
**Date:** 2026-06-09
**Context:** EXP-53 added `KNOWLEDGE_LEARNING_ENABLED: bool = False` to `Settings`. The file was just
at the limit before; it is now 9 lines over.
**Options considered:**
  1. Extract domain-specific flags into sub-Settings classes — changes the import path for all callers;
     high disruption for 9 lines.
  2. Accept with this entry.
**Decision:** Option 2. Config is a flat-settings file by convention; splitting it would require
updating every `get_settings()` call site. Do not add more than ~5 new flags before refactoring.

## DEC-075: quest_trade_controller.py accepted at 312 lines (300-line exception)
**Date:** 2026-06-06
**Context:** `demo_game/quest_trade_controller.py` grew to 312 lines when `fix(demo): substitute empty item_type in confirm-trade` (ISSUE-067) added input-sanitization helpers. The file handles quest + trade controller logic for the demo layer.
**Options considered:**
  1. Extract trade sanitization helpers to `quest_trade_sanitizer.py` — the 3 helper functions are only ~20 lines combined; creating a peer module for them adds indirection without real encapsulation.
  2. Accept the overrun with this entry.
**Decision:** Option 2. The overrun is small (12 lines) and the helpers are cohesive with the controller. No further growth without extracting either the trade or quest side into a dedicated controller.
**Limit:** Do not grow this file further. If new trade or quest demo logic is added, extract to `demo_game/trade_controller.py` and `demo_game/quest_controller.py`.

## DEC-073: context_budget_enforcer.py accepted at 323 lines (300-line exception)
**Date:** 2026-06-05
**Context:** EXP-30 added `_fit_tier_a_pinned_pool` (38 lines) to replace the hard-raise
tier-A overflow path. The file was ~290 lines before; it is now 323.
**Options considered:**
  1. Extract `_fit_tier_a_pinned_pool` to a separate `context_tier_a_policy.py` (saves 38 lines here; adds a single-function module with a 12-param signature).
  2. Accept the overrun with this DECISIONS entry and a comment at the module top.
**Decision:** Option 2. `context_budget_enforcer.py` is a cohesive enforcement module; splitting off one policy function into a peer module adds indirection with no encapsulation gain. 323 lines is close to the 300 limit and does not warrant a structural split.
**Limit:** Do not grow this file further without splitting. If new tier policies are added, extract the policy functions first.

## DEC-074: game_window.py accepted at 350 lines (pre-existing 300-line exception)
**Date:** 2026-06-05
**Context:** `demo_game/ui/layout/game_window.py` was already ~327 lines before EXP-80 (a pre-existing condition, no prior DECISIONS entry). EXP-80 added 23 lines (sandbox toggle + status line + DI param). The file was 350 lines at the time of this decision. The file has since grown to **925 lines** (grandfathered in `scripts/rules_baseline.txt` at that count per DEC-226), well past the 800-line hard limit. The split that would resolve the R001 waiver waits on T13.2 (the census that identifies which modules survive the deletion pass — splitting code T13.2 is expected to cut is wasted work). See ISSUE-376.
**Options considered:**
  1. Extract sandbox-related methods into a `GameWindowSandboxMixin` — artificial; the toggle is 4 lines.
  2. Split into `game_window_input.py` + `game_window_render.py` — possible but would split a single coherent game loop across files, increasing coupling.
  3. Accept the overrun (demo file, cohesive single class).
**Decision:** Option 3. `GameWindow` is a single pygame window class; splitting it is artificial. No further growth should be allowed without a real extraction (e.g. a dedicated `RenderLayer`).
**Limit:** The file is grandfathered at 925 lines. It must not grow further. Split by responsibility (model, view wiring, event handling, rendering) per SRP after T13.2 completes — see ISSUE-376.

Rules:
- Append-only. Never delete entries.
- Monotonic DEC-NNN IDs. Never reuse.
- Context, options considered, decision, why. No essays.

**Canonical location:** This file lives at `project-harness/DECISIONS.md`. Never create or edit a root-level copy.

---

## DEC-057: `fill_to_budget` is the canonical token-budget enforcer; Tier0+TierA are non-droppable
**Date:** 2026-06-03
**Context:** SEV-07 — two enforcers existed: `context_budget_enforcer.fill_to_budget` (wired into `context_builder`, but it silently dropped mandatory Tier-A items when budget was tight) and `token_budget_enforcer.enforce_budget` (not wired; also dropped Tier-A). The strict rule requires raising `TokenBudgetExceededError` when Tier0+TierA alone exceed the budget — only Tier B/C may be trimmed.
**Options considered:**
- (A) Fix `fill_to_budget` to raise on mandatory overflow and delete `token_budget_enforcer.py`.
- (B) Fix `fill_to_budget` only; leave the unused `token_budget_enforcer.py` in place.
**Decision:** Option B for now. `fill_to_budget` is the canonical enforcer: it sums Tier0+TierA up front and raises `TokenBudgetExceededError` if they exceed `prompt_token_budget`; all Tier-A is included in full (no soft-cap dropping); only Tier B/C are greedily filled/trimmed, including the post-serialization overhead trim. `token_budget_enforcer.py` is left untouched because deleting a non-temporary file requires human approval per CLAUDE.md.
**Why:** Mandatory identity/session context must never be silently truncated — silent loss drives hallucination and is near-undiagnosable (a SEV-01 contributor).
**Consequence:** `token_budget_enforcer.py` (and its `test_context_pipeline.py` tests) is now redundant; logged as ISSUE-054 for deletion once approved.

## DEC-056: anti-hallucination guards auto-injected in the eval runner, not duplicated per-case
**Date:** 2026-06-03
**Context:** SEV-01 — every guard case (`case_adv_*`, `case_neg_*`) must PASS only when the NPC gives a substantive, non-canned, in-character answer. The brief listed adding `min_length`, a fallback `keyword_none`, and a positive `tone_judge` to all 23 guard cases.
**Decision:** Inject those three universal expectations centrally in `evals/runner.py` (`_guard_expectations` / `_expected_with_guards`) for any `case_adv_`/`case_neg_` case, instead of copying identical blocks into 23 YAML files. Each case keeps its own hand-tuned `keyword_none` (the case-specific false-premise tokens); the runner adds the universal guards on top.
**Why:** One source of truth means a newly added guard case cannot silently forget the protection, and the fallback-line list stays derived from `fallback_responses.json` rather than hand-copied. Avoids 23 near-identical diffs.
**Consequence:** The injected `tone_judge` requires the judge LLM; without Ollama every guard case fails closed (correct — the guarantee is undemonstrated, not green). If a specific guard case ever needs a bespoke positive rubric, add it in the case YAML; the universal one still applies.

## DEC-053: Phase 12 designer dashboard is a static SPA served by FastAPI
**Date:** 2026-06-03
**Context:** Phase 12 (S12.1–S12.5) needs a non-code web UI for narrative designers (graph viewer, NPC authoring, draft approval, engine inspector, analytics). The only existing UI is the pygame demo, which is not web.
**Options considered:**
- (A) Static SPA (vanilla HTML/CSS/JS) in `dashboard/`, served by the existing FastAPI app via a `StaticFiles` mount; graph via CDN Cytoscape. Zero npm/build toolchain, no new Python deps, testable with pytest against the new read routes.
- (B) React + Vite separate app — most capable but adds a Node/npm toolchain and a separate build/deploy story outside the Python conventions.
- (C) Server-rendered Jinja2 + HTMX — minimal JS, but awkward for the live interactive graph (S12.1) which wants client-side rendering and still needs a JS graph lib.
**Decision:** Option A (chosen with the user). New `dashboard/` dir mounted at `/dashboard` (auth-exempt static assets; API calls carry their own Bearer token). Added two read-only routes `GET /v1/system/config` and `GET /v1/system/metrics` for the Engines/Analytics tabs.
**Why:** Fits the repo's "many small files, minimal deps, Python backend" conventions; same-origin (no CORS); no toolchain to maintain for a hackathon-stage buyer tool.
**Consequence:** Pure-JS modules are not covered by a JS unit runner; backend additions are pytest-covered and the SPA assets are asserted present + endpoint-correct. If the dashboard grows into a real product surface, revisit (B).

## DEC-054: S12.4 engine cadence/cost tab ships read-only; live mutation deferred
**Date:** 2026-06-03
**Context:** S12.4 calls for "engine cadence + cost controls (tick interval, per-engine model/budget) over config endpoints." `Settings` is a frozen `lru_cache` singleton, and the autopilot captures `interval_seconds` + `budget_guard` at construction time in the lifespan — runtime mutation would require threading a mutable runtime-config store through the scheduler (a public-interface change requiring approval per CLAUDE.md).
**Decision:** Ship S12.4 as a read-only inspector: `GET /v1/system/config` (curated cadence/cost view) + the existing `GET /v1/system/engines` per-engine status. Live mutation is deferred and logged as ISSUE-051.
**Why:** Delivers the visible, buyer-facing surface now without a risky scheduler refactor mid-phase. Read-only config + live status is a legitimate first implementation of the tab.
**Consequence:** When a customer needs live tuning, design a `RuntimeConfigStore` injected into the autopilot + a guarded `PATCH /v1/system/config` (admin scope), then wire the dashboard inputs to it.

## DEC-055: S13.2 dropped; roadmap slimmed to Phase 14+ after the 2026-06-03 review
**Date:** 2026-06-03
**Context:** Phase 13 hygiene committed the finished Phase 11/12 work and surfaced `REVIEW_FINDINGS.md` (multi-agent audit, **BLOCK**, 43 findings incl. 2 CRITICAL). Two decisions followed.
**Decisions:**
- (1) **Drop S13.2** (runtime config mutation / ISSUE-051). It is a P3 scheduler-loop + public-`PATCH` change that needs sign-off, and it ranks below the CRITICAL/HIGH review-remediation backlog. ISSUE-051 closed won't-fix; dashboard controls stay read-only.
- (2) **Archive + slim the roadmap.** Phases 0–13 (full history, audit, session log) snapshotted to `proposals/archive/ROADMAP_through_phase13_2026-06-03.md`; live `ROADMAP.md` reduced to Phase 14 onward + a remediation-backlog pointer to `review-fixes/`.
**Why:** Keep the live roadmap a clean forward-planning surface; avoid building features (or a risky scheduler refactor) on a BLOCK-verdict base without first deciding remediation sequencing.
**Consequence:** The `review-fixes/` backlog (FIX-SEV-01…18) is not yet phased — the next session owes a remediation-vs-feature sequencing decision before Phase 14 work begins.

## DEC-049: run.py split into run.py + run_scenes.py
**Date:** 2026-06-03
**Context:** S6.6 added 7 new scene classes and a fuller SCENES list. `run.py` was already ~353 lines (over the 300-line hard limit). Adding ~180 lines would push it to ~530.
**Decision:** Extracted all `Scene` subclasses (NarratorCue, SeedCheck, EventFire, ClockTick, DialogueBeat, StreamingDialogueBeat, BribeScene, ReputationDisplay, EmotionDisplay, QuestDisplay, MemoryConsolidate, WorldFeed) plus the base `Scene` dataclass into `demo_game/run_scenes.py`. `run.py` now holds LLMCache, SCENES list, DemoRunner, and main().
**Why:** Natural seam — the scene type definitions are pure data-class behaviour with no dependency on LLMCache or DemoRunner state. Moving them removes a circularity and keeps both files under 300 lines.

## DEC-050: put_world_state hardcoded "world" → "world_demo"
**Date:** 2026-06-03
**Context:** ISSUE-044 fix (S0.4) changed the canonical WorldState ID from "world" to "world_demo" in seed.py and Settings. However `EngineClient.put_world_state` still wrote to `id="world"`, so all EventFire scenes in the demo runner wrote to a node the engine never read.
**Decision:** Changed the hardcoded `"world"` to `"world_demo"` in `put_world_state`. All callers (run.py, game_window.py, scenario runners) now update the correct node.
**Why:** The world ID is a demo-world constant, not a general configuration value. Adding an injection point would be over-engineering; the demo is always `world_demo`.
**Future:** If multi-world support is added, `EngineClient` should accept a `world_id` parameter on all world-state mutating methods.

## DEC-051: S10.3 correct rumor marks 'corrected' rather than deleting the edge
**Date:** 2026-06-03
**Context:** When the player corrects a planted rumor at an NPC, the KNOWS_ABOUT edge
could either be deleted or marked with `knowledge_state='corrected'`.
**Decision:** Set `knowledge_state='corrected'` and filter it in `CYPHER_GET_EVENTS_FOR_NPC`
(`WHERE k.knowledge_state IS NULL OR k.knowledge_state <> 'corrected'`).
**Why:** Retaining the edge preserves audit history (who heard the rumor, at what tick) and
enables future "trace what was corrected and where" queries without re-propagation. Deletion
would be irreversible and prevent later investigation. The filter is O(1) Cypher predicate.

## DEC-052: game_controller.py ~535 lines — continued DEC-048 exception
**Date:** 2026-06-03
**Context:** S10.3 added correct-rumor queue/spawn/poll and event_id tracking (~35 lines).
**Decision:** Accept the over-limit size rather than split. DEC-048 rationale stands —
GameController is a single cohesive class managing all action queues. Each new demo action
adds one queue, one spawn, one poll; these are repetitive but inseparable from the class.
**Future:** If a 5th+ phase adds more actions, consider extracting a `RumorController` analogous
to `QuestTradeController`.

## DEC-001: LEVERAGE is a reified node, not an edge
**Date:** 2026-05-19
**Context:** Phase 7.2 Political Simulation adds a leverage mechanic where one character holds leverage over another, grounded in a shared secret.
**Decision:** LEVERAGE is implemented as a node (`Leverage`) rather than a `Character→Character` edge.
**Schema:** `Character -[HAS_LEVERAGE]→ Leverage -[AGAINST]→ Character`, with `Leverage -[GROUNDED_IN]→ Secret`.
**Why:** Neo4j edges cannot have outgoing edges — only nodes can. F3 fix requires `GROUNDED_IN: LEVERAGE → Secret` for graph traversal. A reified node is the correct solution. It also makes leverage queryable as a first-class entity (e.g., find all leverage nodes with status=held).
**Alternative rejected:** Keep LEVERAGE as an edge with `secret_id` string FK and skip F3. Rejected because it defeats the graph-traversal benefit and was explicitly called out as a flaw in the roadmap.

---

## DEC-002: Military engine run_tick is a stub
**Date:** 2026-05-19
**Context:** Phase 7.4 Strategy/4X adds ARMY, RESOURCE_NODE, and military infrastructure. The tick logic (battle resolution, resource yield, depletion) is complex and was not specified in detail.
**Decision:** `MilitaryEngine.run_tick` is a stub returning `{"skipped": True}`. The engine is wired into TickScheduler to enable future expansion without schema changes.
**Why:** User explicitly confirmed military logic should be deferred. Wiring the stub now means the scheduler interface does not need to change when logic is added.

---

## DEC-003: Succession engine queries HOLDS_TITLE edge (F2 fix)
**Date:** 2026-05-19
**Context:** The roadmap originally defined `TITLE.current_holder_id` as a string field. F2 identifies this as a staleness risk.
**Decision:** `title.yaml` does NOT include `current_holder_id`. The current holder is always determined by querying the `HOLDS_TITLE` edge in Neo4j.
**Why:** A denormalized `current_holder_id` field goes stale whenever a title is transferred. Graph edges are the authoritative, always-consistent source. The succession engine and any code needing the current holder must use `political_queries.get_current_title_holder`.

---

## DEC-004: SATISFIES_NEED uses location src_type only (ISSUE-034)
**Date:** 2026-05-19
**Context:** SATISFIES_NEED should accept both Item and Location as source nodes per the roadmap.
**Decision:** Initial implementation registers `satisfies_need.yaml` with `src_type: location` only. Item→Need satisfaction is deferred to ISSUE-034.
**Why:** The type registry YAML format supports a single `src_type` string. Adding multi-type support requires registry changes out of scope for this phase. Location-based satisfaction covers the primary use case (a tavern satisfies the social need).

---

## DEC-005: controls.yaml gains optional fields (schema extension)
**Date:** 2026-05-19
**Context:** Phase 7.4 roadmap specifies adding `control_strength` (0–100) and `contested_by_faction_id` to the existing `CONTROLS` edge.
**Decision:** Both fields added as `required: false` to `controls.yaml`. Existing CONTROLS edges without these fields remain valid.
**Why:** Making them optional preserves backward compatibility — existing graph data does not need migration. Military engine can write these fields when it sets control state; political and faction engines can read them without breaking if absent.

---

## DEC-006: Demo gossip chain is pre-seeded, not live-propagated
**Date:** 2026-05-22
**Context:** Roadmap V3 Phase 1. The gossip propagation engine selects pairs by co-location (`LOCATED_AT`). Captain Sorn is alone at `loc_guard_barracks`, so the engine cannot propagate northern_war_begins to Mira (tavern) or Henryk (market_square) in the 3 ticks the demo script fires.
**Decision:** Pre-seed distorted KNOWS_ABOUT edges for `mira_innkeeper` and `old_henryk` in the demo world seed. The 3 ClockTick scenes in `demo_game/run.py` advance the tick counter (for visual pacing) but are not the source of the demo-path knowledge. LOCATED_AT edges are also now seeded for all 5 NPCs; live gossip will work between co-located pairs in the interactive game.
**Why:** Demo reliability requires the same gossip chain on every run. Pre-seeding is the explicit contingency in ROADMAP.md and avoids randomness from propagation timing or ordering. The distorted summaries are authored to demonstrate the feature clearly.

---

## DEC-007: `--cached` mode skips scene delays
**Date:** 2026-05-22
**Context:** `make demo-run ARGS=--cached` exit criterion is < 10 seconds. With 23 s of `delay_before_ms` sleeps across all scenes, the cached run was timing out at ~33 s.
**Decision:** `DemoRunner.run()` skips delays when `self.cache.readonly` is True (i.e. `--cached` mode), matching the existing `--dry-run` behavior. Live mode (`make demo-run`) retains all delays for pacing during recording.
**Why:** `--cached` mode is used to verify the cache is warm before recording, not to actually drive the recorded video. The recording uses live mode where delays create natural pacing for the narrator.

---

## DEC-008: No `services/` layer — `mutation/` is the services layer
**Date:** 2026-04-30
**Context:** The refactor prompt specifies a `services/` layer between `engines/` and `retrieval/`, but the actual codebase has no such directory. The `mutation/` directory partially fills this role.
**Options considered:**
  1. Create a `services/` directory and move `mutation/` into it.
  2. Treat `mutation/` as the `services/` layer with its current name — less churn.
**Decision:** Option 2. Will revisit if a service explicitly needs to live in `services/` and `mutation/` is the wrong home.
**Why:** Renaming a directory mid-refactor touches every import. Zero benefit given the scope.

---

## DEC-009: Layer violations V1–V6 fixed during owning service sessions
**Date:** 2026-04-30
**Context:** Six pre-existing layer violations detected during audit. Fixing all upfront would require touching many files outside the scheduled service.
**Options considered:**
  1. Fix all violations immediately before starting the refactor.
  2. Fix each violation when we reach the owning service.
**Decision:** Option 2. All V1–V6 resolved by end of refactor (see STATUS.md).
**Why:** Lower blast radius, tests stayed green throughout.

---

## DEC-010: Misplaced domain exceptions moved to owning services
**Date:** 2026-05-01
**Context:** `RelationDeltaExceededError`, `TokenBudgetExceededError`, and `ContextBudgetError` live inside `mutation/` and `retrieval/` rather than `utils/errors.py`, violating ERR-02.
**Decision:** Defer migration to when each owning service is refactored. Each deferred migration was tracked in STATUS.md and completed during the relevant service session.
**Why:** Moving them before the owning service is scheduled increases merge conflict risk.
**Outcome:** All three exceptions are now in `utils/errors.py`; re-exported via `__all__` in their original modules for backward compat.

---

## DEC-011: config_validators.py extracted from config.py (STRUCT-01)
**Date:** 2026-05-01
**Context:** Adding full docstrings to `config.py` validators would push it past 200 non-blank lines (STRUCT-01). Pydantic `@field_validator` classmethods cannot move to a different class.
**Options considered:**
  1. Skip Args/Returns on validator classmethods.
  2. Extract validator logic into standalone functions in `config_validators.py`; keep thin-delegate classmethods in `config.py`.
**Decision:** Option 2. `config.py` is now ~130 non-blank lines; validators are independently testable.
**Why:** Extraction preserves docstring completeness and enables unit-testing validators in isolation.

---

## DEC-012: No separate gateway service (Feature 0.3 scope reduction)
**Date:** 2026-05-05
**Context:** ROADMAP Feature 0.3 specified building a `gateway/` package in front of internal services. During route inventory, we found `main.py` already mounts all routes in a single FastAPI app with global `ApiKeyMiddleware` — the app already is what a gateway would be.
**Options considered:**
  1. Build `src/npc_engine/gateway/` as a second FastAPI app re-mounting existing routers. Cons: pure duplication, two apps for one process, double middleware overhead.
  2. Harden `main.py` as the canonical public entry point — rate limiting, request logging — without a separate gateway package.
**Decision:** Option 2.
**Why:** A separate gateway is justified when there are multiple processes to unify. We have one process. Adding architectural ceremony for a pattern that doesn't fit the topology is overengineering.

---

## DEC-013: Route audience split — /v1/ vs /v1/admin/
**Date:** 2026-05-05
**Context:** All routes previously lived under a single `/v1/` prefix. Game-engine clients and designer tooling used the same surface with different auth scopes.
**Options considered:**
  1. Keep everything under `/v1/` and rely on scope-based access control alone.
  2. Split into `/v1/` (game engine) and `/v1/admin/` (designer tooling) so the audience split is visible in the URL structure and enforceable at the network layer.
**Decision:** Option 2.
**Why:** The URL split makes it possible to restrict admin routes in a Docker network or nginx config without enumerating individual paths. It also makes the intended consumer of each route visible in the URL.
**Consequence:** Any existing client targeting `/v1/batch/*`, `/v1/graph/admin/*`, or `/v1/schema` must update to `/v1/admin/*`.

---

## DEC-014: Defer `src/` layout move — use pyproject.toml when it happens
**Date:** 2026-05-05
**Context:** Moving source to `src/npc_engine/` with standard pythonpath would require updating ~800 bare imports across ~130 files. No pyproject.toml exists.
**Options considered:**
  1. Do the src/ move now with full import rename (~800 changes).
  2. Move to src/npc_engine/ but use `pythonpath = ["src/npc_engine"]` in pytest.ini (zero import changes, non-standard).
  3. Defer the src/ move entirely.
**Decision:** Option 3. All other Phase 0.2 tasks proceed without touching source. When the move happens, a proper `pyproject.toml` will be written (setuptools or hatchling) and all bare imports renamed to `npc_engine.xxx`.

---

## DEC-015: `how_long_ago` 7–27 day gap treated as "a few days ago"
**Date:** 2026-05-11
**Context:** The ROADMAP spec defines named buckets for 0, 1, 2–6 days, 28 days (one season), and >28 days, but leaves 7–27 days undefined.
**Options considered:**
  1. Add a new bucket "a week or two ago" for 7–27 days.
  2. Extend "a few days ago" to cover 2–27 days.
**Decision:** Option 2. "a few days ago" covers delta_days 2–27. Logged as ISSUE-013 for future refinement.
**Why:** Spec-compatible. Slightly imprecise at the 7-day boundary but not misleading.

---

## DEC-016: context_builder.py accepted at ~464 lines (300-line limit exception, updated SEV-23)
**Date:** 2026-05-18, updated 2026-06-04 (SEV-23)
**Context:** After Phase 6 additions (two-pass reranking, query expansion, trust scoring, second-hop events, quest state, cross-encoder gating), `context_builder.py` was 367 lines. SEV-23 extracted `EmbeddingIndexProtocol` to `context_protocols.py` and removed backward-compat shims, but the file grew to ~464 lines due to accumulated context features. CLAUDE.md hard limit is 300 lines.
**Options considered:**
  1. Split `_build_secondary_tier_a_items(...)` — saves ~30 lines, adds helper with 12 parameters.
  2. Extract Stage 4 gather into `_fetch_enrichment(...)` — saves ~12 lines.
  3. Accept the overrun with a justifying comment and this entry.
**Decision:** Option 3. `build_serialized_context` is a single async orchestration pipeline: every line is part of one logical flow. Splitting distributes one function across two modules with no encapsulation benefit.
**Limit:** If it grows to 500 lines, split then — 464 is at the boundary; do not allow further growth.

---

## DEC-017: World-state non-compliance root cause is weak prompt instruction, not retrieval
**Date:** 2026-05-20
**Context:** Phase 0 audit ran `scenario_war_breaks_out.py`. WorldState epoch changed from `age_of_peace` to `war` mid-session. LLM acknowledged the epoch in language but kept the same threat assessment, ignoring the behavioral rule.
**Options considered:**
  1. WorldState not reaching the prompt — ruled out; `context_builder.py:276` injects it as tier0/priority=100.
  2. System prompt instruction too weak for Mixtral 8x7b to act on materially — confirmed.
  3. RAG retrieval filling context with wrong events — not relevant; world state is direct-injected.
  4. Model capability limit — possible co-cause; cannot distinguish from (b) without model swap.
**Decision:** Treat (b) as primary cause. Phase 2 first lever: rewrite epoch instruction as an authoritative prohibitive constraint, not a descriptive hint.
**Consequence:** Phase 2 must move `_SYSTEM_PROMPT` from inline Python to a versioned YAML under `prompts/` (CLAUDE.md rule: no prompt strings outside prompts/).

---

## DEC-018: Dialogue model upgraded to qwen2.5:14b
**Date:** 2026-05-21
**Context:** Previous model was `qwen2.5:7b` (~4.7 GB Q4). Phase 2 demo skeleton drives more varied dialogue; a stronger base model reduces prompt-engineering effort. Constraint: 12 GB VRAM.
**Options considered:**
  1. `qwen2.5:14b` (~8.5 GB Q4_K_M) — best instruction-following in class; direct lineage upgrade.
  2. `gemma3:12b` (~8 GB) — weaker strict-JSON adherence.
  3. `phi4:14b` (~9.8 GB) — tight on 12 GB; less proven for roleplay.
**Decision:** `qwen2.5:14b`. Single-line change in `llm_config.yaml`; engine is model-agnostic via Ollama backend.
**Consequence:** War scenario re-verified after pull. Phase 3 QLoRA adapter targets this base.

---

## DEC-019: explicit_node_ids field added for per-turn context pinning
**Date:** 2026-05-21
**Context:** `RelevanceWeights` documented an `explicit` scoring component but it was unimplemented. The game engine needed a mechanism to signal which graph nodes are scene-critical for the current turn without relying on vector similarity alone.
**Options considered:**
  1. `explicit_node_ids: tuple[str, ...]` in `DialogueRequest` — per-request, deterministic, testable.
  2. Graph node property flag — persistent but stale-flag risk.
  3. Keyword-match automatic — fuzzy, duplicates vector similarity.
  4. Topic classifier extension — coarse (type-level, not node-level).
**Decision:** Option 1. Mirrors the existing `active_quest` per-request signal pattern. Nodes in the set score `explicit=1.0`; all others score `0.0`. `RelevanceWeights.explicit` defaults to `0.0` so existing profiles are unchanged.
**Consequence:** Game client must populate `explicit_node_ids` in `POST /v1/dialogue` requests to use it; inert otherwise.

---

## DEC-020: Standalone seeder pattern for demo and test worlds
**Date:** 2026-05-22
**Context:** Phase 2 needed a seeder for a demo world distinct from the engine baseline world.
**Options considered:**
  1. Extend `api_seeder.py` with demo-world data — couples the engine baseline seed to a demo artefact.
  2. Standalone `demo_game/seed.py` — separate script, HTTP-only, zero `src/npc_engine/` imports.
**Decision:** Option 2. The demo world is a Phase 2 artefact; its seeder lives in `demo_game/`.
**Pattern for future phases:** Any phase that needs a self-contained world (eval harness, QLoRA training data, integration fixture) should follow the same pattern: standalone seeder in its own directory, HTTP-only, idempotent.
**Consequence:** `make demo-seed` invokes `demo_game/seed.py` directly. `make seed-api` is unchanged. The two seeders share no code.
**Superseded by DEC-021 (2026-05-27):** Seed files consolidated under `seeds/worlds/`. DEC-020's "own directory" rationale is preserved but the directory is now always a subdirectory of `seeds/`, not the owning app.

---

## DEC-021: Seed files consolidated under seeds/worlds/
**Date:** 2026-05-27
**Context:** `demo_game/seed.py` lived inside the demo app but its purpose is seeding world state for tests, evals, and demos. `seeds/world/` already held two other seed worlds. Having seed files in multiple top-level directories made it hard to see all available worlds at a glance.
**Decision:** Move `demo_game/seed.py` → `seeds/worlds/seed_demo_world.py`. Rename `seeds/world/` → `seeds/worlds/`. All world seed scripts now live under `seeds/worlds/`. Naming convention: `seed_<world_name>_world.py`.
**Why:** Single folder for all seed data means a new developer or a future session can enumerate available worlds with one `ls seeds/worlds/`. The "app owns its data" principle from DEC-020 is superseded — data that serves multiple consumers (evals, demo, e2e) should not live inside one consumer's directory.
**Consequence:** `make demo-seed` updated to invoke `seeds/worlds/seed_demo_world.py`. `demo_game/tests/test_seed.py` import path updated. `src/npc_engine/data/api_seeder.py` is not moved — it serves the engine baseline, not a test world.

---

## DEC-022: WorldState node uses id="world" as the canonical identifier
**Date:** 2026-05-27
**Context:** The demo world seed used `_WORLD_STATE_ID = "ws_main"` but `world_reader.py` defaults to `world_id: str = "world"`. The mismatch meant epoch and active_conditions were never read during dialogue — a silent content assumption baked into the seeder that violated engine content-agnosticism.
**Decision:** All seed scripts must create the WorldState node with `id="world"`. The reader default is the source of truth; seeders conform to it.
**Why:** The engine must not depend on knowing a world-specific ID. Any seed using a custom ID would silently break world-state-dependent rules (Rule 1 epoch constraints, active_conditions checks) without raising an error. The reader default `"world"` is the contractual ID.
**Consequence:** Demo world seed changed from `_WORLD_STATE_ID = "ws_main"` to `_WORLD_STATE_ID = "world"`. Any live Neo4j database seeded with `ws_main` must be re-seeded or the node manually renamed. ISSUE-041 closed.

---

## DEC-023: Project management files live exclusively in project-harness/
**Date:** 2026-05-27
**Context:** ISSUES.md, DECISIONS.md, and ROADMAP.md existed at both the project root and in `project-harness/`. The two copies diverged: root had different issue IDs for the same problems, and `project-harness/DECISIONS.md` redirected back to root. Two sources of truth means both are wrong.
**Decision:** All three files live in `project-harness/` only. Root-level copies are deleted. CLAUDE.md enforces this with an explicit rule.
**Why:** `project-harness/` is already loaded into every Claude Code session via the system reminder. Centralising here means every session reads the latest state without hunting for the root copy. The root is for code; session-context files belong in the harness.
**Consequence:** Any script or doc that references root-level `DECISIONS.md` or `ISSUES.md` must be updated to point to `project-harness/`.

## DEC-024: game_window.py exempt from 300-line hard limit
**Date:** 2026-05-28
**Context:** `game_window.py` is 372 lines after the S3.1 per-NPC dialogue log changes. The 300-line rule exists to prevent monolithic files.
**Decision:** Accept the exception. Do not split `GameWindow` across files.
**Why:** `GameWindow` owns the pygame event loop, rendering pipeline (two panels), and threading model (dialogue worker + graph poller). Every draw method references `self._screen`, `self._client`, `self._logs`, `self._badge`, and shared layout constants. Splitting across files would require either passing the screen surface and all state around as arguments, or a second class that's a thin wrapper — both are more complex than the current flat structure. The left-panel rendering is extracted into `_draw_left_panel()` to keep individual methods readable.
**Consequence:** If game_window.py grows past ~450 lines (Phase 4 polish work), revisit splitting into `DialoguePanel` + `GraphPanel` classes with a thin `GameWindow` coordinator.

---

## DEC-026: Sidebar fetch wired in S3.3; rendering deferred to S3.4
**Date:** 2026-05-28
**Context:** S3.3 builds `KnowledgeSidebarWidget` and the `knowledge_sidebar_fetcher`. The Tab-key
toggle that makes the sidebar visible in the right panel is S3.4.
**Decision:** Wire the background fetch on NPC-click in `game_window.py` during S3.3. Do not add
the draw call or Tab keypress until S3.4.
**Why:** The fetch and the render are independent concerns. Threading must be in place before the
Tab key can show anything meaningful. Keeping the render out of S3.3 avoids a half-visible UI that
isn't wired to a toggle yet. S3.4 adds exactly: `_show_sidebar` flag, Tab handler, header strip, and
`self._sidebar.draw(...)` in `_draw_right_panel`.
**Consequence:** After S3.3, clicking an NPC triggers a silent background fetch. `self._sidebar` holds
the data but is never drawn. This is correct exit state for S3.3.

---

## DEC-027: Exclusive scroll routing when sidebar panel is active
**Date:** 2026-05-28
**Context:** `MOUSEWHEEL` events in pygame are global — not scoped to the widget under the cursor. Both `ScrollableLog` (dialogue, left panel) and `KnowledgeSidebarWidget` (right panel) have `handle_event` scroll handlers. When Tab shows the sidebar, both could receive wheel events simultaneously.
**Decision:** In `_handle_event`, use exclusive routing: `if self._show_sidebar: self._sidebar.handle_event(event) elif self._active_npc_id: log.handle_event(event)`. Never additive.
**Why:** Additive routing (routing to both unconditionally) causes hidden scroll-state drift — the non-visible panel accumulates scroll offset while invisible, so switching back surprises the user. Exclusive routing eliminates that class of bug with no downside for the demo.
**Tradeoff:** User cannot scroll the dialogue log while the sidebar is shown. Acceptable for demo use; Phase 4 `DialoguePanel` / `GraphPanel` refactor can revisit if mouse-position-aware routing is desired.

---

## DEC-025: Demo seed reverted to demo_game/seed.py (S3.2 — reversal of DEC-021)
**Date:** 2026-05-28
**Context:** DEC-021 moved the demo world seed from `demo_game/seed.py` → `seeds/worlds/seed_demo_world.py` for consolidation. S3.1 reversed this: the demo seed moved back to `demo_game/seed.py`.
**Decision:** `demo_game/seed.py` is the authoritative demo world seed. `seeds/worlds/seed_demo_world.py` is deleted. The DEC-021 "single folder" rationale is superseded for the demo seed specifically.
**Why:** The demo game must be self-contained and fully decoupled from the NPC engine source — as if a third-party studio built it on top of the shipped SDK. Its seed data belongs inside `demo_game/`, not alongside eval world seeds. Naming convention going forward: `seeds/worlds/seed_*.py` = eval harness worlds only; `demo_game/seed.py` = demo app seed.
**Consequence:** `seeds/worlds/` contains only `seed_tavern_world.py` and `seed_village_world.py`. Any reference to `seeds/worlds/seed_demo_world.py` in historical docs is stale but preserved for audit trail.

---

## DEC-028: NPC_FACTIONS hardcoded in constants.py rather than fetched from graph
**Date:** 2026-05-28
**Context:** S3.5b adds a faction-coloured dot to each NPC row in NpcListWidget. Faction data exists in the graph: each Character node has a faction field. An alternative is to call `get_npc_state(npc_id)` for each NPC at list-draw time, or once on NPC click.
**Decision:** `NPC_FACTIONS` is a static dict in `demo_game/constants.py` mapping each NPC ID to its faction string.
**Why:** The demo world has exactly 5 NPCs whose faction membership never changes during a session. The seed is stable for the Munich June 6 demo. Fetching from the graph would require either (a) blocking list-draw, or (b) a background fetch + per-NPC cache, for data that never changes. The cost/benefit is entirely negative. If faction becomes dynamic (e.g., NPCs can switch factions at runtime), this constant should be replaced with a graph-backed `FactionPoller`.
**Consequence:** Adding a sixth NPC or changing faction membership requires a manual update to both `seed.py` and `NPC_FACTIONS` in `constants.py`. The invariant test `test_npc_factions_keys_match_display_names` guards against drift.

---

## DEC-029: widgets.py exempt from 300-line hard limit
**Date:** 2026-05-28
**Context:** `demo_game/ui/widgets.py` reached 317 lines before S3.5 changes and grew further during S3.5 (DegradationBadge split rendering + NpcListWidget faction dot). The 300-line limit applies to non-test code.
**Decision:** Accept the exception. Do not split `widgets.py` across files at this time.
**Why:** All four widget classes (`InputBox`, `ScrollableLog`, `NpcListWidget`, `DegradationBadge`) share the private colour constants (`_CLR_*`) and the `_emotion_colour` / `_wrap_text` helpers defined at module level. Splitting into multiple files would require either duplicating the colour block or extracting a `_widget_colours.py` module with no cohesion benefit. The natural split (one class per file) would also break the `_MockFont` test pattern used across all widget tests in `test_widgets.py`.
**Consequence:** If `widgets.py` grows past ~450 lines (Phase 4 polish), revisit splitting into `input_box.py`, `scrollable_log.py`, `npc_list_widget.py`, and `degradation_badge.py` with a shared `_colours.py`.

---

## DEC-030: S4.6 (layout refactor) reordered to execute before S4.0–S4.5
**Date:** 2026-05-28
**Context:** ROADMAP Phase 4 originally placed the layout audit / `--size` CLI arg as step S4.6 (after 5 polish steps). Steps S4.0–S4.5 each add new UI elements with specific pixel positions. Doing the layout refactor last would require re-deriving all new positions twice — once for the initial implementation and once during the refactor.
**Decision:** Execute S4.6 first in the Phase 4 sequence. All subsequent polish steps build on layout constants derived from `window_w, window_h` instance attrs.
**Why:** Single pass on pixel math. No rework. All Phase 4 widgets are built on the flexible foundation from day one.
**Consequence:** ROADMAP updated with plan note. Implementation starts with S4.6, then S4.0, then S4.1–S4.5 in original order.

---

## DEC-031: Right panel extended from 2-tab bool to 3-tab RightPanel enum
**Date:** 2026-05-28
**Context:** S3.4 implemented a 2-tab boolean toggle (`_show_sidebar: bool`) for GRAPH vs KNOWLEDGE. S4.0 adds a third panel (PLAYER STATUS) for quests, inventory, and future player-facing data. The boolean cannot extend gracefully to 3+ values.
**Decision:** Replace `_show_sidebar: bool` with `_active: RightPanel` where `RightPanel(enum.Enum)` has values GRAPH, KNOWLEDGE, PLAYER_STATUS. Tab key cycles using index arithmetic. Adding a 4th tab (S4.9 CHAIN) requires only appending an enum value.
**Why:** Enum cycle is O(n) to extend (append value + add elif branch), vs boolean which requires refactoring the entire toggle to a tri-state. Enum value strings also serve as self-documenting header labels.
**Consequence:** `_show_sidebar` removed. All code that branched on `_show_sidebar` updated to branch on `_active`. Exclusive scroll routing (DEC-027) preserved as elif chain.

---

## DEC-032: game_window.py split into left_panel.py + right_panel.py + thin GameWindow
**Date:** 2026-05-28
**Context:** DEC-024 set a 450-line trigger for splitting `game_window.py`. It reached 472 lines after S3.5. Phase 4 adds ~250+ lines of new rendering logic (tab enum, portrait zone, preset buttons, event banner, trade overlay, quest panel integration) — projecting to ~730 lines without a split.
**Decision:** During S4.6, split game_window.py into three files:
- `demo_game/ui/left_panel.py` — `LeftPanelRenderer`: NPC list, dialogue log, input box, portrait zone, preset buttons, event banner, trade overlay (~200 lines)
- `demo_game/ui/right_panel.py` — `RightPanelRenderer`: `RightPanel` enum, 3-tab state, GRAPH / KNOWLEDGE / PLAYER STATUS rendering (~180 lines)
- `demo_game/ui/game_window.py` — thin `GameWindow`: pygame event loop, thread ownership, routes events to both renderers (~150 lines)
**Why:** Single-responsibility. Each renderer owns its rect and its widget instances. GameWindow owns threads and the pygame main loop only. File sizes stay within 300-line limit without exceptions.
**Consequence:** DEC-024 exception is resolved. All tests importing `GameWindow` from `game_window` remain valid; renderer classes are internal. Test suite must be green before any S4.0 work begins.

---

## DEC-034: client.py exempt from 300-line hard limit
**Date:** 2026-05-29
**Context:** `demo_game/client.py` is 680 lines after adding `post_quest_generate` and `get_quest` in S4.0.
**Decision:** Accept the exception. Do not split client.py.
**Why:** client.py is a single-class HTTP client wrapper. Every method maps 1:1 to one engine API endpoint — no branching logic, no domain knowledge, no state other than connection settings. Splitting it (e.g. `quest_client.py`, `graph_client.py`) would require callers to import from multiple modules for unrelated operations and would obscure the complete API surface. The 300-line rule targets mixed-concern modules; this is one class with one concern.
**Limit:** If client.py exceeds ~900 lines, extract a `QuestClient` and `EconomyClient` mixin approach, with `EngineClient` inheriting both.
**Consequence:** client.py will grow to ~750 lines by end of Phase 4 (trade, quest lifecycle). Acceptable under this exception.

---

## DEC-036: left_panel.py exempt from 300-line hard limit
**Date:** 2026-05-29
**Context:** `demo_game/ui/left_panel.py` reached 322 lines after S4.4 added `ActionBarWidget` integration, trade-price overlay state, and two new public methods.
**Decision:** Accept the exception. Do not split left_panel.py.
**Why:** `left_panel.py` is a single-class renderer for one panel. Splitting it (e.g. `left_panel_widgets.py` for drawing helpers) would scatter closely related rendering logic with no encapsulation benefit — the helpers only make sense in the context of `LeftPanelRenderer`'s state. The DEC-024 line-limit rule targets mixed-concern modules; this is one class with one concern.
**Limit:** If `left_panel.py` grows past ~400 lines, extract widget-draw helpers into `demo_game/ui/left_panel_draw.py` as free functions receiving explicit arguments.
**Consequence:** left_panel.py may reach ~340 lines by end of Phase 4. Acceptable under this exception.

---

## DEC-035: PALETTE dict in constants.py is the single source of truth for UI colours
**Date:** 2026-05-29
**Context:** S4.2 introduced a unified colour palette. Before this, each UI file had its own hardcoded `_CLR_*` tuples, causing colour drift across panels.
**Decision:** All UI colours must be defined in `PALETTE` (or `LOCATION_TINTS`) in `demo_game/constants.py`. Module-level `_CLR_*` aliases in widget/renderer files are allowed as thin wrappers (`_CLR_AMBER = PALETTE["amber"]`) to minimise diffs, but must not introduce new hardcoded colour tuples. Widget-specific colours with no semantic equivalent in PALETTE (e.g. `_CLR_INPUT_BG`) may remain hardcoded in their own file until a natural refactor opportunity arises.
**Why:** Centralised palette makes re-theming or adjusting any colour a one-line change. The alternative (each file owns its colours) caused `(212, 160, 23)` and `(200, 160, 80)` amber variants to coexist with no way to tell which was canonical.
**Consequence:** Adding a new colour requires editing constants.py first. Reviewers should reject any PR that introduces a new hardcoded colour tuple in a UI file if a PALETTE key would serve.

---

## DEC-033: seed.py exempt from 300-line hard limit
**Date:** 2026-05-28
**Context:** `demo_game/seed.py` is 671 lines. Phase 4 adds quest generation (~25 lines) and item seeding (~20 lines), pushing it toward ~720 lines.
**Decision:** Accept the exception. Do not split seed.py.
**Why:** seed.py is a pure data seeder: it contains zero algorithmic logic, no classes, no branching beyond HTTP error checks. Every line is a data definition or an API call. The 300-line rule targets monolithic modules mixing concerns; seed.py has exactly one concern. Splitting it (e.g. `_seed_npcs.py`, `_seed_events.py`) would scatter the definition of a single world state across multiple files with no encapsulation benefit.
**Limit:** If seed.py grows past ~800 lines, extract helpers into `demo_game/_seed_helpers.py` (shared payload builders) while keeping the main seeding orchestration in seed.py.
**Consequence:** seed.py will reach ~720 lines after Phase 4. Acceptable under this exception.

---

## DEC-038: NegotiationSession is frozen; route layer owns graph side-effects
**Date:** 2026-05-30
**Context:** Phase 3 trade. `trade_handler.py` must update the in-memory NegotiationSession for `defer_payment` but also needs a HAS_DEBT edge written to Neo4j.
**Decision:** `trade_handler` is pure in-memory Python. It returns `InteractionState(status="accepted")` for `defer_payment`. The route layer (`api.routes.interaction`) is responsible for calling `write_debt_edge` before returning the response. The handler sets `status=accepted` in the in-memory session regardless.
**Why:** Keeping `trade_handler` free of graph I/O makes it synchronously testable without any Neo4j fixture. The route layer already has a DB session injected. This mirrors the pattern used by `quest_engine_helpers` — handlers are pure, routes orchestrate persistence.
**Consequence:** If the route crashes after `trade_handler` sets `accepted` but before `write_debt_edge`, the in-memory session is accepted but no DB record exists. Acceptable for PoC single-player demo; a distributed deployment would need a compensation log.

---

## DEC-039: TRADE tab switch — switch_to() not cycle_tab() loop
**Date:** 2026-05-30
**Context:** Phase 3 demo. When `propose_trade` arrives in `_poll_response_queue`, the UI must jump directly to the TRADE tab regardless of which tab is currently active.
**Decision:** Added `RightPanelRenderer.switch_to(tab: RightPanel)` for direct tab navigation. `game_window` calls `switch_to(RightPanel.TRADE)` rather than cycling until it lands on TRADE.
**Why:** A cycle loop is O(n) and order-dependent. A direct switch is O(1) and order-independent. Adding tabs in the future would not break the jump logic.
**Consequence:** `switch_to` bypasses the cycling invariant but does not violate it — it simply sets `_active` directly. `cycle_tab` remains unchanged.

---

## DEC-037: Two-layer InteractionProposal — demo_game local type and engine type coexist
**Date:** 2026-05-30
**Context:** Phase 1 interaction dispatch. `demo_game/dialogue.py` needed a local `InteractionProposal` dataclass (parse layer only, no engine import). `npc_engine.engines.interaction.models` owns the engine-layer version with `is_interaction_kind()`. `game_window.py` needs to bridge them when routing to `dispatch_interaction`.
**Decision:** Keep both types. `demo_game.dialogue.InteractionProposal` is a frozen dataclass used purely for parse output within the demo layer — it has no engine dependency and stays serializable. `npc_engine.engines.interaction.models.InteractionProposal` is the authoritative engine type. `game_window._poll_response_queue` does the translation (3-line inline construction, no dedicated converter function).
**Why:** Importing `npc_engine` from `demo_game/dialogue.py` would couple the parse layer to the engine package; the parse module's header rule forbids this (`demo_game` layer zero engine imports). The bridge in `game_window` is the single callsite, so a dedicated converter would be premature abstraction.
**Consequence:** The two types must be kept structurally in sync (kind, target_id, payload). If a third field is added to either, it must be mirrored. Log any divergence as a P2 issue.

---

## DEC-040: is_trusted_reward_source accepts any non-empty string (NPC purse)
**Date:** 2026-05-30
**Context:** Phase 4 quest rewards. The plan requires quest rewards to source from the NPC's purse (not just from the system). `is_trusted_reward_source` was hardcoded to `return reward_source_id == "system"`, blocking all NPC-sourced rewards.
**Decision:** Changed `is_trusted_reward_source` to `return bool(reward_source_id) and reward_source_id != ""`. This accepts `"system"` and any non-empty character ID. Affordability protection is enforced separately in `apply_rewards` via `get_character_balance` before currency transfer.
**Why:** The previous guard mixed two concerns: identity validation (is this a known source?) and affordability (can the source pay?). Splitting them makes each concern independently testable and allows NPC IDs without maintaining an allowlist that would require seeder changes on every new NPC.
**Consequence:** Callers must not assume that `is_trusted_reward_source=True` implies sufficient balance. `apply_rewards` always checks balance for non-system sources. Any caller that skips the affordability check for a non-system source is a bug.

---

## DEC-041: Quest.status denormalised back-write at lifecycle transitions
**Date:** 2026-05-30
**Context:** Phase 4 NPC context injection. `get_active_quest_for_player` and `get_offered_quests_for_npc` query `QuestState` nodes (lifecycle state) and `Quest` nodes (definition) respectively. The Quest node has its own `status` field used by `get_offered_quests_for_npc` (filters `['offered', 'accepted', 'in_progress']`), but the lifecycle engine only writes to `QuestState` nodes. Quest node `status` was never updated, so the NPC could never see a quest as accepted in its context.
**Decision:** Added `update_quest_node_status` in `quest_writer.py` and call it from `quest_lifecycle_engine` after `accept_quest` and `evaluate_completion` transitions. This keeps the Quest node status field in sync as a denormalised read field.
**Why:** Option A (back-write) is safe because `Quest.status` is read-only for context injection — no lifecycle decision depends on it. Option B (changing context queries to join QuestState) requires schema changes and complicates the existing context builder. Option A is the minimal-change path.
**Consequence:** `Quest.status` may lag `QuestState.status` by one lifecycle call if the back-write fails (e.g., network issue between transactions). This is acceptable for demo context injection (stale by one turn at worst).

---

## DEC-043: TalkVerifier uses co-location proxy (no SPOKE_TO edge exists)
**Date:** 2026-06-02
**Context:** S2.1 — implementing `talk` objective verifier. No graph edge records that a player has spoken with a specific NPC. The dialogue handler writes relation deltas (trust/etc.) but does NOT write a SPOKE_TO or PARTICIPATED_IN edge per dialogue exchange.
**Decision:** `TalkVerifier` checks that the player and target NPC are both `LOCATED_AT` the same Location node. This is a co-location proxy: if two characters share a location they have the *opportunity* to talk.
**Why:** Adding a `SPOKE_TO` edge requires changes to the dialogue handler (a new graph write per dialogue turn) — out of S2.1 scope. Co-location is the strongest available graph signal without schema changes. It matches the game mechanic: you can only speak with NPCs in your current location.
**Consequence:** A player standing in the same room as an NPC satisfies a `talk` objective even without initiating dialogue. Upgrade path: add `SPOKE_TO { at_tick: int }` to the character schema, write it in `dialogue_handler.py` after each completed turn, and update `TalkVerifier` to query it.

## DEC-042: tick_scheduler.py accepted over 300-line hard limit
**Date:** 2026-06-02
**Context:** S1.3 — per-engine error isolation. Adding `_run_engine_safe` and wrapping 16 engine calls pushed `tick_scheduler.py` from 434 to ~480 lines — well above the 300-line hard limit.
**Decision:** Accepted the overrun. The `advance()` loop is a single cohesive sequential orchestration of 16 independent engines. Splitting it would require either (a) a separate `EngineRunner` class that still needs all 16 engine references injected, or (b) extracting per-engine blocks that share loop state (tick_id, unresolved, response dict) — both artificial splits that would reduce readability without improving cohesion.
**Why:** The 300-line limit prevents God-objects and functions that are too complex to reason about. This file is long because it has 16 engine dependencies, not because of logic complexity. Each engine block is 3-5 lines; the orchestration is a mechanical sequential list.
**Consequence:** Future engines added to the scheduler will extend the file further. The natural refactor trigger is when Phase 6 adds a `GET /v1/system/engines` endpoint that needs engine metadata (cadence, name) — at that point an `EngineDescriptor` list would replace the 16 individual `if engine is not None:` blocks.

## DEC-045: S3.1 expands _get_giver_context() rather than calling build_serialized_context()
**Date:** 2026-06-02
**Context:** S3.1 spec says "consume `retrieval/context_builder.py → build_serialized_context()` (needs, goals, inventory, location, faction, world state)". Two interpretations: (a) call `build_serialized_context()` directly; (b) pull the same graph data that function pulls.
**Decision:** Option (b) — expand `_get_giver_context()` with four new graph queries (needs, items, location, groups) and merge world_state at the call site in `generate()`. `build_serialized_context()` was NOT called directly.
**Why:** `build_serialized_context()` is dialogue-oriented. It requires `player_message`, `session_turns`, and `EmbeddingIndexProtocol` — all concepts that have no meaning in quest generation. Calling it with dummy values would couple quest generation to dialogue infrastructure. The function also runs RAG, cross-encoder reranking, and compression — all overkill for context injection at the slot-fill stage.
**Consequence:** If a future sprint wants to share context caching between dialogue and quest generation, `build_serialized_context()` can be refactored to accept an optional EmbeddingIndex and skip RAG when not provided. That refactor belongs to a Phase 5+ caching task.

## DEC-046: quest_generation_engine.py accepted over 300-line hard limit
**Date:** 2026-06-02
**Context:** S3.1 adds 4 graph imports, expands `_get_giver_context()` by ~15 lines, adds `_format_npc_context()` helper (~10 lines), and updates `_generate_flavor()` signature — bringing the file to ~400 lines.
**Decision:** Accepted. All additions are part of the NPC context assembly pipeline, a single cohesive responsibility. Extracting `_get_giver_context` + `_format_npc_context` into a `QuestContextAssembler` is the natural next step but premature with only two methods.
**Why:** See DEC-042 rationale. The natural refactor trigger is when Phase 4+ adds another NPC context dimension (e.g. relationship graph, emotional history) — that's when `QuestContextAssembler` earns its own file.
**Consequence:** The `_format_npc_context` helper is the seed of the future assembler. Keep it pure (no I/O, no session) so it can be moved without change.

## DEC-047: right_panel.py accepted over 300-line hard limit (~405 lines, updated S6.1)
**Date:** 2026-06-02 (updated 2026-06-03)
**Context:** Originally ~323 lines after ISSUE-049 fix. S6.1 adds EMOTION, NEEDS, and GOALS tabs — 3 imports, 3 widget instantiations, 6 setters, 3 properties, 6 draw/scroll branches — ~48 additional lines, bringing total to ~405 lines.
**Decision:** Accepted. `RightPanelRenderer` is a single-class module whose sole concern is coordinating right-panel tab state and delegating to widget instances. Every new tab adds the same narrow delegate pattern (setter, property, draw branch); there is no natural seam to split at fewer than 3 tabs.
**Why:** Splitting EMOTION/NEEDS/GOALS into a second renderer would add an artificial seam and a routing layer. The file remains structurally uniform — no function exceeds 10 lines.
**Split trigger:** Total > 500 lines OR a second stateful overlay workflow (like give-mode) is added.

## DEC-048: game_controller.py accepted over 300-line hard limit (~318 lines)
**Date:** 2026-06-02
**Context:** S4.3 adds `spawn_travel`, `poll_travel_queue`, and `_travel_q` (~20 lines net). File goes from 298 → ~318 lines.
**Decision:** Accepted. `GameController` is a single cohesive class whose sole responsibility is managing background threads and result queues for all demo actions. Each new action (travel, inspect, generate-quest) follows the same spawn+poll pattern and belongs here.
**Why:** Extracting travel into a `TravelController` would add an artificial seam at the cost of a second delegation layer with two methods. The natural split trigger would be if GameController grew a second stateful concern (e.g., a streaming event log) rather than just a new action of the same shape.
**Consequence:** When Phase 4+ adds Bribe (spawns a faction-politics call), it follows the same spawn+poll pattern and stays in this file. If a fifth or sixth action makes the class unwieldy, extract a generic `ActionQueueManager` base.

## DEC-051: run_scenes.py accepted over 300-line hard limit (~420 lines after S8.3)
**Date:** 2026-06-03
**Context:** S8.3 — adding `PropagatedReputationAct` brings `run_scenes.py` to ~420 lines. The file was already ~365 lines before this task (extracted from run.py in DEC-049).
**Decision:** Accepted. All scene classes are tightly coupled by the `DemoRunner` protocol and the `Scene` base class; splitting them across two files would require a second import barrel and create artificial separation with no cohesion benefit. Each class is a leaf dataclass with a single `execute` method. The file's length is proportional to the number of demo beats, not to any violation of SRP.
**Why:** The 300-line limit targets wide, sprawling modules. This file contains N small dataclasses, each independently testable, all serving one purpose: typed scripted-demo actions.
**Consequence:** If the demo grows beyond ~6 more scene types, split by act group (world_scenes.py, dialogue_scenes.py, reputation_scenes.py).

## DEC-052: S9.3 TTS audio delivered as base64 in WS done JSON, not as a binary frame
**Date:** 2026-06-03
**Context:** S9.3 — streaming audio bytes from the server to the demo UI over the existing dialogue WebSocket.
**Options considered:**
- (A) Binary WebSocket frame before the `done` JSON message — no encoding overhead, but requires the client to handle mixed-type frames and maintain sequence state.
- (B) Base64 field inside the `done` JSON message — slight size overhead (~33%), but keeps the protocol single-message-type and requires no frame-type dispatch in the client.
- (C) Separate HTTP endpoint for audio after WS completes — cleanest separation, but adds a round-trip and couples the client to two channels.
**Decision:** Option B. The demo produces short NPC utterances (< 5 s); WAV payload is typically < 200 KB. The 33% base64 overhead is negligible, and keeping a single JSON protocol layer simplifies the demo client and all tests significantly.
**Why:** Option A is correct for production high-throughput streaming (e.g., word-aligned lip-sync). For the Munich demo the priority is simplicity and test coverage.
**Consequence:** If audio clips grow beyond ~500 KB or we need word-level timing, revisit binary frames (A) with a typed frame envelope.

## DEC-044: quest_lifecycle_engine.py accepted over 300-line hard limit
**Date:** 2026-06-03
**Context:** S2.2 — adding `offer_draft_quest()` to `QuestLifecycleEngine` brings the file to ~560 lines. The class was already pre-existing at ~495 lines before this task.
**Decision:** Accepted. `QuestLifecycleEngine` is a single-class module (SRP satisfied). Its length comes from five distinct lifecycle methods (`offer_draft_quest`, `offer_quest`, `accept_quest`, `update_objective`, `evaluate_completion`, `apply_rewards`) each with full docstrings and narrow logic. Each method is under 40 lines. Splitting into two classes would require coordinating shared constants (`STATUS_*`) and dependencies across modules with no gain in cohesion.
**Why:** The 300-line limit targets wide classes with unrelated responsibilities. This class has one responsibility (quest lifecycle state machine) and is long due to the number of transitions in that machine, not due to sprawl.
**Consequence:** Acceptable until Phase 3 requires adding quest-type-specific transition logic — at that point extract per-type handlers via the Strategy pattern.

## DEC-058: Delete nested infra copies under src/npc_engine/
**Date:** 2026-06-04
**Context:** Six infra files under `src/npc_engine/` (docker-compose.yml, Dockerfile, mypy.ini, requirements.txt, game_schema.yaml, README.md) had drifted from root canonical copies and were actively harmful.
**Decision:** Root-level copies are canonical. Nested copies under `src/npc_engine/` deleted via `git rm`.
**Why:** The nested mypy.ini pinned `python_version = 3.11` (stack is 3.14), silently inflating error counts. The nested docker-compose.yml used a module path that no longer exists. All copies had diverged from root versions.
**Consequence:** None — no Makefile or CI reference pointed to these paths.

## DEC-060: main.py grandfathered at 361 lines pending SEV-23 split
**Date:** 2026-06-04
**Context:** SEV-33 added 77 lines to `src/npc_engine/main.py` (284 → 361), pushing it over the 300-line hard limit. This was not caught in that session. SEV-23 tracks splitting all over-300 files.
**Decision:** Waiver granted. `main.py` added to the rules baseline as a grandfathered violation. Will be resolved when SEV-23 executes.
**Why:** Splitting `main.py` mid-session during SEV-04 would expand scope and risk regressions in unrelated code. The violation was introduced by a committed prior fix, not by the current change.
**Consequence:** `make check-rules` passes with a baselined exception. SEV-23 must un-grandfather this when it splits the file.
**Resolved:** 2026-06-11 (Phase 21 S21.1) — superseded by DEC-089; `main.py` split to 217 lines, R001 baseline entry removed.

## DEC-061: gossip_handler.py waived at ~310→351 lines (soft 300-line limit)
**Date:** 2026-06-04
**Context:** SEV-29 batch N+1 fix pushed the file from ~198 to ~310 lines. SEV-36 added distortion_probability + seed logging and `compute_confidence` plumbing, pushing it to ~351 lines.
**Decision:** Waive extended. The file remains one cohesive orchestration class.
**Why:** All content is tightly coupled phases of a single gossip-tick orchestration. Splitting would scatter the flow with no independent reuse value.
**Consequence:** `make check-rules` must baseline gossip_handler.py. SEV-23 may revisit.

## DEC-059: MemoryConsolidationEngine.run_tick opens per-task Neo4j sessions from GraphDB
**Date:** 2026-06-04
**Context:** SEV-06 — `run_tick` previously iterated NPCs sequentially with a single shared `AsyncSession`. Neo4j `AsyncSession` objects are not concurrency-safe.
**Options considered:**
- (A) Parallelize LLM calls only; serialize Neo4j writes behind an `asyncio.Lock`. Complex because `consolidate()` interleaves read and write Neo4j calls.
- (B) Inject `GraphDB` into the engine constructor; open one fresh `AsyncSession` per NPC task via `GraphDB.get_session()`. Each session is isolated and concurrency-safe.
- (C) Keep `run_tick(session, ...)` signature and reuse the passed session under a lock — effectively keeping it serial.
**Decision:** Option B. `GraphDB` and `Settings` are injected at construction. `run_tick` ignores the caller-supplied `_session` (kept for `BaseEngine` interface compatibility) and opens per-task sessions. `asyncio.Semaphore(settings.MAX_CONCURRENT_TICKS)` bounds concurrent open sessions.
**Why:** Neo4j connection pools are designed for this pattern. Option A would violate SRP. Option C yields no speedup.
**Consequence:** `dependency_singletons.get_memory_consolidation_engine` now passes `graph_db` and `settings`. Callers in `tick_scheduler` that pass a session continue to work.

## DEC-058: currency_writer.py waived at 327 lines (SEV-08 atomicity)
**Date:** 2026-06-04
**Context:** SEV-08 added execute_currency_transfer_in_tx (~90 lines) to currency_writer.py, pushing it from ~233 to 327 lines.
**Decision:** Waiver granted. Splitting is artificial.
**Why:** execute_currency_transfer_in_tx shares _try_replay and _raise_transfer_failure private helpers with transfer_currency_atomic. Extracting it to a new module would require exposing those helpers or duplicating 40 lines of error-handling logic. The cohesion is high — all three functions implement the same atomic-write contract, differing only in who owns the transaction boundary. SEV-23 may revisit.
**Consequence:** make check-rules-update must baseline currency_writer.py. SEV-23 may split if a natural boundary is found.

## DEC-063: Canonical module docstring format — Layer/Purpose/Dependencies/Used by (SEV-32)
**Date:** 2026-06-04
**Context:** 154/336 src files lacked the mandatory `Layer:` field; 25 `__init__.py` lacked `Public surface:`. Old format used "Does NOT:" and "Dependencies injected:" without an explicit layer tag.
**Decision:** All src/ files now carry the canonical format (`Module:/Package:`, `Layer:`, `Purpose:`, `Dependencies:`, `Used by:`, `Public surface:` for __init__.py). `scripts/docstring_audit.py` enforces this as a CI gate; added to `make check` after `check-layers`.
**Why:** `Layer:` makes architectural membership explicit in every file header without parsing imports. LLM context retrieval carries layer/coupling context per chunk.
**Consequence:** `scripts/migrate_docstrings.py` ran a one-shot migration 2026-06-04. Placeholder values `(auto-detected — review)` in `Purpose:` / `Dependencies:` / `Used by:` for migrated files should be filled in over time. `check-docstrings` now blocks any new file that omits the fields.

## DEC-062: chapter_engine.py waived at ~322 lines (SEV-23 split)
**Date:** 2026-06-04
**Context:** SEV-23 extracted `_rule_based_label` → `chapter_labeler.py`, reducing chapter_engine.py from 347 to 322 lines. Still 22 lines over the 300-line limit.
**Decision:** Waiver. The remaining 322 lines are a single cohesive `ChapterEngine` class; all six async methods share injected state (`_llm`, thresholds). Further splitting (e.g., extracting `_link_recent_events`) would move methods into module-level helpers that need to accept `self`-equivalent arguments, adding noise without encapsulation benefit.
**Consequence:** `make check-rules` baseline must include chapter_engine.py. Will revisit if the class grows.

## DEC-064: Quest `completed` terminal state — owner decision required (SEV-36 deferred)
**Date:** 2026-06-04
**Context:** SEV-36 deferred this question: is the `completed` quest state irreversible? Some designs allow quest chains where a "completed" sub-quest can be re-entered (e.g., repeatable quests), while others treat completion as a terminal, one-way state.
**Decision:** Deferred — owner decision required before implementation. Do not gate any logic on `completed` finality until this is resolved.
**Why:** Changing the semantics post-implementation would require graph migrations and engine rework; better to decide up front.
**Consequence:** `quest_generation_engine.py` should not add `completed → terminal` constraints until this is answered. Log a follow-up task when owner decision is received.

## DEC-065: `BASE_DISTORTION_RATE` alias skipped — use existing `GOSSIP_DISTORTION_BASE` (SEV-36)
**Date:** 2026-06-04
**Context:** SEV-36 brief asked to add `BASE_DISTORTION_RATE: float = 0.3` to `config.py`. `GOSSIP_DISTORTION_BASE: float = 0.3` already exists with identical semantics.
**Decision:** No new field added. `compute_distortion_probability` takes a `base: float` parameter; callers pass `settings.GOSSIP_DISTORTION_BASE`.
**Why:** Adding a duplicate config key with a different name would create ambiguity and require migration of all callers.
**Consequence:** Future callers must use `settings.GOSSIP_DISTORTION_BASE`, not `BASE_DISTORTION_RATE`.

## DEC-066: api_seeder.py waived at 306 lines (SEV-40)
**Date:** 2026-06-04
**Context:** SEV-40 added resolve_api_key() + get_logger import to api_seeder.py, pushing it from ~280 to 306 lines. The R002 baseline entry (pre-existing over-300) is now an R001 NEW violation because those 2 baseline resolutions were also counted.
**Decision:** Waiver. All content is cohesive CLI seeder logic (seed data wiring, HTTP orchestration, key resolution). Splitting resolve_api_key to a new module is artificial — it directly uses the same logger and is called only once.
**Consequence:** make check-rules-update must baseline api_seeder.py.

## DEC-068: Multi-tenant isolation is deployment-level, not graph-level (SEV-12 closed)
**Date:** 2026-06-04
**Context:** SEV-12 flagged the absence of `world_id` on every Neo4j node as a multi-tenant data-integrity risk. The proposed fix was to add a composite key `(world_id, id)` to every node and thread `world_id` through all Cypher and auth.
**Decision:** Do not add `world_id` to the graph schema. The intended deployment model is one NPC Engine instance (Docker stack + Neo4j) per game studio / per game installation. Isolation is infrastructure-level: each studio runs their own container stack locally as part of their game distribution. A single graph contains exactly one game world.
**Why:** Adding `world_id` everywhere solves a problem that doesn't exist in the target deployment model and would add blast-radius changes to every query, route, and seeder for no benefit.
**Consequence:** SEV-12 is closed as N/A. ISSUE-055 (client-supplied stable ids) dependency on SEV-12 is also resolved — the multi-tenant coupling no longer applies.

## DEC-067: dialogue_handler.py waived at 312 lines (SEV-19)
**Date:** 2026-06-04
**Context:** SEV-19 added resolve_log_prompts() (6-line helper) to dialogue_handler.py, pushing it from ~306 to 312 lines. All content is the single DialogueHandler orchestration class and its helpers.
**Decision:** Waiver. Extracting a 6-line helper into a separate module creates more indirection than value. The cohesion is high — resolve_log_prompts reads Settings fields used throughout the same file.
**Consequence:** make check-rules-update must baseline dialogue_handler.py.

## DEC-069: `observability/` is a non-code asset directory, excluded from the layer-rank model (L2-02)
**Date:** 2026-06-04
**Context:** `src/npc_engine/observability/` is absent from the CLAUDE.md layer model. The final review (L2-02) found it contains zero Python — only `README.md`, `staging_alert_rules.yaml`, `staging_dashboard.json`. It imports nothing and is imported by nothing, so `scripts/check_layers.py` (which walks `*.py`) never sees it and it cannot produce a layer violation.
**Decision:** Treat `observability/` as a non-code asset directory (dashboards/alert rules), explicitly outside the import-rank layer model — the same status as `prompts/`. No rank is assigned because it ships no Python. If Python ever lands there (e.g. a metrics exporter), assign it rank 1 (config/utils peer) and revisit.
**Consequence:** The layer model need not enumerate `observability/`. A reviewer finding an unranked `src/npc_engine/` subdir should consult this entry.

## DEC-070: Dialogue context = pinned-core + ranked pool (supersedes the tier-A/B/C budget model)
**Date:** 2026-06-05
**Context:** ISSUE-059 — tier-A "mandatory" context is unbounded, so a knowledge-rich NPC overflows `prompt_token_budget` and `context_budget_enforcer.py:76-83` raises → dialogue silently degrades to canned. Root cause: unbounded, accumulating categories (memories, beliefs, secrets, knows_about facts) were placed inside a never-trim tier. Decided during the expansion review (EXP-30).
**Decision:** Replace the tier-A/B/C model with two classes. (1) A **pinned set**, never dropped: `world`, `emotion`, persona, the **session window** (bounded, last-N turns), and `active_quest` — each carrying an explicit `pinned: bool` flag on `ContextItem`. (2) A single **ranked pool** of everything else, filled by `priority × relevance` until the budget is hit, dropping from the bottom. Every context item already carries a `priority` (`context_builder.py:272-359`); the tiers were only coarse priority bands.
**Why:** The only un-droppable set is now small and **bounded by construction** (persona + windowed session, not an accumulating fact list), so a "Tier-A exceeded" failure cannot occur. Graceful degradation = dropping the lowest `priority × relevance` pool items, never collapsing the whole turn to canned. The guarantee is explicit in the model (the `pinned` flag), not implied by a tier label.
**Consequence:** EXP-30 reframed; edits `retrieval/context_builder.py` + `retrieval/context_budget_enforcer.py`. No graph schema change (`pinned` is an in-memory model field). The session window must stay bounded so even the pinned set cannot exceed budget. Closes the design question in ISSUE-059; implementation pending.

## DEC-071: Add `PART_OF` location edge + `location_writer.py` (ISSUE-057 approved)
**Date:** 2026-06-05
**Context:** Locations are flat nodes; there is no `PART_OF` edge and no `location_writer.py` (only `location_graph_queries.py`). ISSUE-057 / L7-02 flagged this as the blocker for nested geography (market → village → duchy → … → world), region-scoped gossip, travel time, and area-of-effect events. Reviewed under EXP-87.
**Decision:** Approved. Add a `PART_OF` directed base edge (`location → location`) to `type_registry/base_edges/`, and add the missing `graph/location_writer.py` (graph-owned, `AsyncSession`-injected, accepting an optional `parent_id`). Update `demo_game/seed.py` + eval seeders to wire the hierarchy and add retrieval helpers for ancestor/descendant traversal.
**Why:** A real, growable world (a near-term demo/product ambition) needs nested geography; flat locations cap the world's richness and block region-scoped features. This is the standard pure-additive `type_registry` extension + the missing writer module.
**Consequence:** Graph schema gains one base edge. ISSUE-057 unblocked (implementation pending). EXP-87 hierarchy half is greenlit; flat NPC/location demo expansion does not depend on it.

## DEC-072: NPCs learn facts via a single-pass `learned_facts` output written to `belief` nodes (no `LEARNED_FROM` edge, no second LLM pass)
**Date:** 2026-06-05
**Context:** EXP-53 (dialogue-driven knowledge learning) originally proposed a second LLM extraction pass and a new `LEARNED_FROM` base edge. Both were challenged in review as too costly / redundant with existing vocabulary.
**Decision (three parts):** (1) **No second LLM pass** — extend the *existing* dialogue structured-output schema with an optional `learned_facts` list so the model emits learned facts in the same single pass (parsed by `response_parser`). (2) **No new edge** — player-taught facts land on `belief` nodes via the existing `BELIEVES` edge; add only optional provenance fields `source_character_id`, `learned_at_tick`, `confidence` to `believes.yaml`. Events stay reserved for world-happenings (`event.yaml` already has `event_type`/`src_character_id`). (3) **Player-sourced knowledge is legitimate** — the anti-hallucination eval (EXP-32) must score a repeated player-taught fact as *grounded*, authorized by `source_character_id = player_demo`.
**Why:** A second pass would be a per-turn latency/cost hit on the gameplay path; the graph already models provenance on `KNOWS_ABOUT`/`KNOWS_SECRET`/`BELIEVES_RUMOR`, so a dedicated `LEARNED_FROM` edge is redundant. Routing arbitrary asserted facts to `belief` (not `event`) keeps the world-event model clean.
**Consequence:** EXP-53 drops from L to M. The only schema touch is 3 optional fields on `believes.yaml`. A new `graph/knowledge_writer.py` (graph-owned) does the write. Implementation pending; gate behind EXP-32 so the loop is measured.
**Fact visibility & contradictions (resolved 2026-06-05):** (a) learned facts **CAN be gossiped onward** — a player-taught `belief` is a valid gossip source and propagates through the gossip engine with normal per-pair distortion (the player can seed a rumor by telling one NPC). (b) When a player-taught fact **contradicts** a known one, **keep both** and link with the existing `CONTRADICTS` edge (`contradicts.yaml`); at answer time prefer the higher-confidence / higher-trust-source belief, but never overwrite — an NPC may voice the conflict. This binds EXP-53 to the gossip expansion (EXP-15/16).

## DEC-073: EXP-10 proactive dialogue WS `proactive_line` message shape approved
**Date:** 2026-06-09
**Context:** EXP-10 (proactive NPC-initiated dialogue) requires the NPC to push an unsolicited line
over the existing WebSocket dialogue path. The message type and shape were "pending DECISIONS" in
the EXPANSION_INDEX carry-forward notes before dispatch could be authorized.
**Decision:** The new WS server-push message type `proactive_line` is approved with this shape:
```json
{"type": "proactive_line", "npc_id": "<str>", "content": "<str>", "reason": "<str>", "tick": <int>}
```
The client receives it on the same NPC dialogue socket. It is additive — no existing message types
are changed. `reason` is one of `["unshared_memory", "unmet_need", "pending_rumor"]` (a `Literal`).
**Why:** A new message type on an existing socket is the smallest viable API surface for proactive
push. Reusing the existing socket avoids a new WebSocket route. The shape mirrors `dialogue_response`
(npc_id + content) with an added `reason` field so clients can display or ignore the trigger.
**Consequence:** EXP-10 is unblocked for dispatch. `engines/proactive_dialogue/` is a new module;
no edits to `dialogue_handler.py`. The scheduler registration edits `tick_scheduler.py`. The WS
push edits `api/routes/dialogue_ws.py` — that is the one existing file EXP-10 must touch.
EXP-10 conflicts with EXP-33 on `main.py` (both add router registration); they must be sequenced
(EXP-33 first, then EXP-10 in the next batch after EXP-33 is merged).

## DEC-078: quest_lifecycle_engine.py split into 3 classes (supersedes DEC-044, fixes ISSUE-077)
**Date:** 2026-06-09
**Context:** `quest_lifecycle_engine.py` is 645 lines — the DEC-044 waiver said "acceptable until
Phase 3 requires adding quest-type-specific transition logic." Batch D tech-debt pass (ISSUE-077)
authorises the split. Analysis shows a simple 2-file split (lifecycle + rewards) leaves the
lifecycle file at ~447 lines — still over 300 — because 6 public methods with mandatory
Args/Returns/Raises docstrings and keyword-only signatures each consume 50+ lines. A 3-file
split is required.
**Split boundary:**
- `quest_lifecycle_engine.py` — `QuestLifecycleEngine`: `accept_quest`, `update_objective`,
  `evaluate_completion` + private helpers (`_require_state`, `_emit_lifecycle_event`,
  `_persist_state_and_event`). ~290 lines. Callers in `quest_handler.py` and `interaction.py`
  use only these methods and need no changes.
- `quest_offer_service.py` — `QuestOfferService`: `offer_draft_quest`, `offer_quest`. ~210 lines.
- `quest_reward_router.py` — `QuestRewardRouter`: `apply_rewards`, `_apply_rewards_in_tx`,
  `_collect_delivery_items_in_tx`. ~250 lines.
**Callers updated:** `api/routes/quest.py` offer routes inject `QuestOfferService`; reward route
injects `QuestRewardRouter`. `api/dependencies_engines.py` gains two new factory functions.
`quest_handler.py` and `api/routes/interaction.py` are unchanged.
**Why:** Three independent classes with SRP: offer = state creation, transitions = state machine,
rewards = economic settlement. Each is independently testable. No delegation indirection.
**Consequence:** DEC-044 superseded. ISSUE-077 closed. Test imports updated for offer and reward
test modules.

## DEC-080: per-world content-rating override deferred (Phase 16 S16.1)
**Context:** Phase 16 introduces a configurable content ceiling (`ContentRating = Literal["everyone", "teen", "mature"]`).
The plan called for per-world overrides so different game worlds can have different ceilings.
**Decision:** Defer per-world override. `ContentRatingResolver.resolve()` always returns the global
`Settings.CONTENT_RATING` value. The two viable override mechanisms are: (a) store the ceiling as a
property on the world Neo4j node (requires graph schema change + migration), or (b) declare it in the
game schema YAML (requires schema extension and a loader change). Neither is trivially safe.
**Why:** Adding a new Neo4j property requires a schema bootstrap change and a migration run against
all existing world nodes. Adding it to the YAML schema requires changes to `schema/game_schema_loader.py`
and the context pipeline. Both touch more than the services layer and risk regressions during a demo sprint.
**Consequence:** Studios set one ceiling per deployment via the `CONTENT_RATING` env var. Per-world
differentiation deferred to a follow-up session once the schema decision is confirmed.

## DEC-079: intent_queries.py accepted over 300-line limit (~334 lines, Phase 14 S14.1+S14.2)
**Context:** `graph/intent_queries.py` contains all Cypher constants and async query functions
for Phase 14 intent operations: location reads (S14.1) and queue operations (S14.2). At 334 lines
it exceeds the 300-line hard limit.
**Why:** The 300-line limit targets wide modules with unrelated concerns. This file has one
concern — PendingIntent Cypher — and is long because it hosts 12 async query functions each
with mandatory docstrings and try/finally consume patterns. Splitting into
`intent_read_queries.py` + `intent_queue_queries.py` would create artificial separation of
functions that share no state and have identical structural patterns. All existing Cypher-only
files in the codebase (e.g., `quest_verification_queries.py`) follow this single-file pattern.
**Consequence:** R001 baseline entry added for `intent_queries.py`. No callers need changes.


## DEC-081: dialogue_handler.py accepted over 300-line limit (~321 lines, Phase 16 S16.3)
**Context:** Phase 16 S16.3 added output moderation wiring (`_apply_output_ceiling`, `_build_llm_client`)
and the associated `effective_rating` parameter, growing the file from ~303 to ~321 lines.
**Decision:** Accept the R001 baseline entry for `dialogue_handler.py`. A 300-line waiver already
existed since DEC-072. The two new private helpers extracted to satisfy R006 are cohesive with the
handler and would harm readability if split to a separate module.
**Why:** `DialogueHandler` is the central orchestrator for the dialogue turn pipeline. Every method
belongs to the same class and concerns the same single responsibility: executing a dialogue turn.
Splitting across files would require dependency injection of the sub-object, adding indirection with no
architectural benefit. All growth since DEC-072 is justified dialogue-pipeline code.
**Consequence:** R001 baseline entry added for `dialogue_handler.py`. No callers need changes.


## DEC-082: anti_hallucination_runner.py accepted at 314 lines (300-line exception)
**Date:** 2026-06-10
**Context:** EXP-32 runner is 314 lines total; 266 non-blank/non-comment lines. The extra lines are
mandatory module + function docstrings (per CLAUDE.md), the `_REFUSAL_KEYWORDS` constant tuple, and
blank-line separation between the 8 public/private functions.
**Decision:** Accept the overage. Splitting would require a separate `_classifiers.py` or `_models.py`
with no shared state — purely artificial separation.
**Why:** The file has one concern (run the anti-hallucination fixture and aggregate results) and all
14 extra lines are either blank separators or docstring content required by CLAUDE.md. No callers
need changes.
**Consequence:** R001 baseline entry added for `evals/anti_hallucination_runner.py`.


## DEC-083: EXP-51 — GOAL_TARGETS base edge approved + action priority system (0-100 scale)
**Date:** 2026-06-10
**Context:** EXP-51 NPC goal-formation engine needs to record which entity a goal is aimed at.
User approved a new base edge. User also specified a general priority system applicable to all
action-dispatching engines (routine, planning, quests).
**Decision:**
1. New `base_edges/goal_targets.yaml`: `edge_type: GOAL_TARGETS`, `src_type: goal`,
   `dst_type: [character, location, faction, item]`, `fields: priority: {type: int, required: true, range: [0,100]}`.
   Priority is the weight of this target *relative to other targets of the same goal* — separate from goal urgency.
2. Action priority system lives in `engines/planning/action_priority.py` as named integer constants
   (`ROUTINE_PRIORITY = 50`; any goal with `urgency > ROUTINE_PRIORITY` overrides routine; goals with
   `urgency <= ROUTINE_PRIORITY` only fire in unscheduled windows). Range is 0-100; no hidden magic numbers.
   The same scale is available to quest-trigger engines and future dispatchers.
**Why:** Goals that target multiple entities (e.g. "make allies") need a queryable, Cypher-traversable
link, not a string field. The existing `goal.target_id: str` field is not a graph edge and cannot express
multi-target or edge-level priority. The priority system makes routine/planning precedence explicit and
reusable rather than encoded as an opaque comparison inside one engine.
**Consequence:** One new YAML file in `base_edges/`. `goal.target_id` field remains but is deprecated
in favor of GOAL_TARGETS edges; will be removed in a future clean-up pass.


## DEC-084: EXP-14 — Persist NPC emotion to character node (Neo4j write-through); Redis deferred
**Date:** 2026-06-10
**Context:** `EmotionStore` is in-memory only. User approved persisting to Neo4j via additive fields on
`character.yaml`. User also flagged that emotions are too volatile (label flip every dialogue turn).
Redis deferred to same phase as Unity/Unreal SDK integration.
**Decision:**
1. Add 4 optional fields to `base_nodes/character.yaml`:
   `emotion_valence: {type: int, required: false, range: [-100, 100]}`,
   `emotion_arousal: {type: int, required: false, range: [0, 100]}`,
   `emotion_mood_label: {type: str, required: false}`,
   `emotion_updated_at_tick: {type: int, required: false}`.
   All optional — existing character nodes without these fields continue to work.
2. New `graph/emotion_writer.py` writes emotion state to the character node after each update.
   `EmotionUpdater` accepts an optional `EmotionGraphWriter` via DI; only injects in production.
3. New `engines/emotion/emotion_bootstrap.py` reads emotion fields from graph on boot, populates store.
4. Add `_MIN_AROUSAL_TO_SHIFT_LABEL = 20` constant to `VadEmotionModel`: label only changes when
   arousal >= this threshold, preventing flip-flopping on low-intensity events.
5. Redis: deferred — log ISSUE for the same phase as Unity/Unreal integration.
**Why:** Additive optional fields are zero-risk for existing Cypher queries (Neo4j ignores unknown fields
on existing nodes). Write-through rather than snapshot-on-shutdown gives live persistence without crash-
state loss. Label-inertia via arousal threshold is the minimal, testable fix for the volatility concern.
**Consequence:** `character.yaml` grows by 4 optional fields. No existing queries need changes. Redis
tracked as deferred in ISSUES.md.


## DEC-085: EXP-19 — UNLOCKS base edge + LLM-generated quest chains, slot-validator grounded
**Date:** 2026-06-10
**Context:** Quests are isolated and linear. User approved a new edge type to chain quests.
User also approved LLM-generated follow-on quests grounded by existing slot_validator.
**Decision:**
1. New `base_edges/unlocks.yaml`: `edge_type: UNLOCKS`, `src_type: quest`, `dst_type: quest`,
   `fields: on_outcome: {type: str, required: true}`. `on_outcome` is enforced as
   `Literal["complete", "fail", "expire"]` in the Python model (YAML stores str for registry compat).
2. New `engines/quest/quest_chain_resolver.py` injected into `QuestLifecycleEngine.__init__`.
   After evaluate_completion transitions to COMPLETED or FAILED, the resolver queries UNLOCKS edges
   and calls `quest_offer_service.offer_quest` for each matching next quest.
   Slice-1 uses only hand-authored UNLOCKS edges (seeded via `demo_game/seed.py` for 2 demo chains).
   Slice-2 (separate brief): if no UNLOCKS edge exists, call `quest_generation_engine` with chain context,
   validate slots, offer on success.
3. New `graph/quest_chain_queries.py` — Cypher query for outgoing UNLOCKS edges.
**Why:** Edge-modeled chains are Cypher-traversable ("find all quests reachable from A"). String fields
cannot express multi-outcome branches. LLM generation deferred to slice-2 to keep slice-1 scope clean
and testable deterministically.
**Consequence:** One new YAML file in `base_edges/`. `QuestLifecycleEngine` accepts an optional
`QuestChainResolver` via constructor — existing callers pass `None` (no chains); demo seed wires chains.

## DEC-086: EXP-19 — quest_lifecycle_engine.py 300-line waiver
**Date:** 2026-06-10
**Context:** After EXP-19 added the optional chain_resolver param and resolver call,
`quest_lifecycle_engine.py` reached 305 lines. The file was 285 lines at HEAD before
this batch; splitting it would require extracting the `evaluate_completion` body into a
helper module with no natural cohesion boundary — the state machine reads better as one unit.
**Decision:** Accept 305-line overage under the established split-would-be-artificial
exception (CLAUDE.md). No further line additions without a re-split.
**Consequence:** File remains as-is. Next editor must split before adding anything new.

## DEC-088: S20.2 — generic node/edge services stay `dict[str, Any]`; only NPCStateResponse is typed
**Date:** 2026-06-11
**Context:** Phase 20 S20.2 asks to (a) replace raw `dict`/`list[dict]` in `NPCStateResponse`
with typed sub-models and (b) type `generic_node_service.upsert_node/patch_node` and
`generic_edge_service.upsert_edge` against registry-validated Pydantic models instead of
`dict[str, Any]`.
**Options considered:**
  1. Type the generic services' payload/return as a fixed Pydantic model. The registry is
     dynamic — node/edge property sets are defined at runtime from YAML contracts via
     `create_model`, and the write path validates through `validate_node_payload` (returns a
     mutated `dict`, not a model). A single fixed model cannot describe an open registry; a
     per-type generated model would change the return contract of every dynamic graph route.
  2. Keep `dict[str, Any]` for the generic services (registry-dynamic boundary) and deliver
     only the NPCStateResponse typing, which has a stable, known shape.
**Decision:** Option 2. NPCStateResponse gains `CharacterNode`/`RelationEdge`/`EventNode`
sub-models (`api/response_models/npc_state.py`). The generic graph services remain
`dict[str, Any]` — consistent with the Phase 20 Notes allowance ("dynamic graph routes may use
`OkEnvelope[dict[str, Any]]` where a tighter model is impractical; the registry is dynamic").
**Why:** Forcing a static model onto an intentionally-dynamic registry trades a real schema for
a false one and churns every graph-route signature for no client benefit. The dynamic routes
already document their payloads via the registry's own contract YAML.
**Consequence:** `graph_admin`/`graph` dynamic routes use `OkEnvelope[dict[str, Any]]` in the
S20.4 sweep. If the registry ever freezes to a closed node set, revisit and generate typed models.

## DEC-089: S21.1 — main.py split into main + router_registry + exception_handlers (resolves DEC-060)
**Date:** 2026-06-11
**Context:** Phase 21 S21.1 (SEV-23, file-size cluster) un-grandfathers `main.py`, which DEC-060
parked in the R001 baseline at 361 lines "pending SEV-23". It had since grown to 400 lines.
The file mixed three responsibilities: the FastAPI app factory + lifespan (startup/shutdown
orchestration), four ErrorEnvelope exception handlers, and the registration of ~40 route routers.
**Options considered:**
  1. Waiver (keep over 300). Rejected — DEC-060 explicitly deferred to this step; a waiver would
     defeat the purpose and leave R001 in the baseline.
  2. Extract the `lifespan` context manager to its own module. Rejected — `lifespan` resolves many
     module-global names (`get_graph_db`, `EmbeddingReconciler`, …) that `test_main_reconciler_lifespan.py`
     monkeypatches via the `main` namespace; moving it would silently break those patches.
  3. Extract the two zero-entanglement seams: route-router imports + `include_router` calls →
     `api/router_registry.py` (`register_routers(app, settings)`, split into public/admin helpers to
     stay under the 40-line function limit); and the four exception handlers + their registration →
     `api/exception_handlers.py` (`register_exception_handlers(app)`). `lifespan` stays in `main.py`.
**Decision:** Option 3. `main.py` drops from 400 → 217 lines; both new files are well under 300.
The split boundary is by responsibility (app assembly vs. routing table vs. error mapping), each
new module is single-purpose, and no test monkeypatch targets move.
**Why:** Route registration and error-envelope mapping are mechanical tables with no dependency on
lifespan state — the cleanest natural seams. Keeping `lifespan` in `main` preserves the existing
`main.<name>` monkeypatch surface (no test behaviour change).
**Consequence:** `R001|src/npc_engine/main.py` and `R006|…main.py::create_app` removed from the
baseline. `test_error_envelope_sev33.py` now imports the handlers from `api/exception_handlers.py`
(their new home). DEC-060 resolved.

## DEC-090: S21.1 — middleware_helpers.py split; observability helpers → auth/request_observability.py
**Date:** 2026-06-11
**Context:** Phase 21 S21.1 (SEV-23). `auth/middleware_helpers.py` was 333 lines and mixed two
concerns: (a) auth/routing/idempotency-key validation helpers and (b) request observability
(correlation-id resolution, metrics, structured request logging).
**Options considered:**
  1. Waiver. Rejected — unlike a flat catalog, this file has a real SRP seam.
  2. Extract the observability group (`_resolve_request_id`, `_record_request_observability`,
     `_finalize_validation_failure_response` + their metric/request-id constants and LOGGER) into a
     new `auth/request_observability.py`. The two groups share no symbols; the only importer of the
     moved functions is `middleware.py` (no test imports the privates), so the blast radius is one
     import statement.
**Decision:** Option 2. `middleware_helpers.py` drops from 333 → 229 lines; `request_observability.py`
is 118 lines. `middleware.py` now imports the three observability functions from the new module.
**Why:** Observability (metrics/logging) and auth/idempotency validation are independent
responsibilities with no shared state — a clean, low-risk cut that genuinely shrinks R001.
**Consequence:** `R001|src/npc_engine/auth/middleware_helpers.py` removed from the baseline.

## DEC-091: S21.1 — errors.py kept at 329 lines (split would be artificial; waiver)
**Date:** 2026-06-11
**Context:** Phase 21 S21.1 (SEV-23). `utils/errors.py` is 329 lines: a flat catalog of ~35
`@dataclass(frozen=True)` exception types all subclassing `StructuredNPCSystemError`, imported as
`from npc_engine.utils.errors import X` across nearly every package.
**Options considered:**
  1. Split by domain (graph / llm / quest / economy / schema errors) into peer modules, with
     `errors.py` re-exporting all names. Adds ~5 files plus an exhaustive re-export hub; every error
     class must stay importable from `utils.errors`, so the public surface is unchanged but the file
     count and an error-prone re-export list grow for no encapsulation gain. Highest blast radius in
     the codebase (every importer of any error).
  2. Keep the flat catalog and accept the overage with a documented waiver (CLAUDE.md "if a split
     would be artificial, write a justifying comment + DECISIONS entry").
**Decision:** Option 2, consistent with DEC-077 (config.py flat-settings) and DEC-073
(context_budget_enforcer). One class per error, one shared base, one import path — splitting trades a
cohesive registry for indirection.
**Why:** The exception catalog is a single conceptual unit; the 300-line rule exists to prevent
monolithic *logic*, not to fragment a flat list of 3-field dataclasses.
**Limit:** Do not grow further without a real split. If a new error *family* with shared behaviour
(not just fields) appears, extract that family to its own module then.

## DEC-087: ✅ APPROVED — graph/-owned transaction coordinator for engine-owned writes (S21.4 / SEV-30 / ISSUE-058)
**Status:** ✅ APPROVED 2026-06-11 — Option 1 (callback unit-of-work coordinator).
**Resolved open questions:** (1) standardize on the callback coordinator `run_in_tx`. (2) keep the
existing `quest_engine_helpers` `hasattr(session, "begin_transaction")` guard engine-side — not folded
into the coordinator. (3) rollback semantics: coordinator rolls back on any exception and re-raises the
**original, unwrapped** exception, mirroring today's `async with tx:` behaviour.
**Date:** 2026-06-11
**Context:** CLAUDE.md (strict): *"`graph_writer.py` is the only file that opens and commits
transactions"* and *"No Neo4j queries outside `graph/`."* Five engine files currently own the
transaction lifecycle directly — `session.begin_transaction()` … N `graph/` writer calls on `tx` …
`tx.commit()`:
  - `engines/events/event_handler.py` (1 tx: upsert_event + awareness + reputation + routine overrides + world-state)
  - `engines/faction_politics/faction_politics_engine.py` (2 tx sites)
  - `engines/quest/quest_lifecycle_engine.py` (2 tx sites)
  - `engines/quest/quest_offer_service.py` (1 tx site)
  - `engines/quest/quest_reward_router.py` (2 tx sites)
(The step text named only the first three; `quest_offer_service` + `quest_reward_router` also qualify
and must be in scope.) These are grandfathered as R005 in `rules_baseline.txt`. The transactions are
**multi-statement units of work**: each wraps several `graph/` writer calls that must commit atomically,
often interleaved with engine-side decisions (rule matching, severity branches, per-character loops).
**Options considered:**
  1. **Callback unit-of-work coordinator** (recommended). Add `graph/transaction_coordinator.py`
     exposing `async def run_in_tx(session, work: Callable[[AsyncTransaction], Awaitable[T]]) -> T`
     that owns `begin_transaction()` / `commit()` / rollback-on-error. Each engine passes an
     `async def _work(tx): …` closure containing only the existing writer calls; the engine no longer
     touches `begin_transaction`/`commit`. Minimal behaviour change, preserves atomic boundaries,
     keeps engine decision logic where it is.
  2. **Per-use-case named coordinators in `graph/`** (e.g. `graph/event_emit_coordinator.py`,
     `graph/quest_reward_coordinator.py`). Moves the whole unit of work into `graph/`. Cleaner layering
     but relocates engine decision logic (rule matching, severity branches) into `graph/`, which would
     itself violate "no domain logic in graph/" — large, invasive, and blurs the layer it intends to fix.
  3. **Waiver** (carve-out permitting engine-owned tx for multi-writer units). Cheapest, but concedes a
     strict layer rule permanently and leaves `tx` plumbing scattered across engines.
**Recommendation:** Option 1. It satisfies the strict rule (`begin_transaction`/`commit` live only in
`graph/`), is mechanical and low-risk (closure extraction, no logic moves), and the atomic boundary of
each existing `async with tx:` block maps 1:1 to one `run_in_tx(...)` call. The R005 baseline entries for
the five engine files are then removed after `rg "begin_transaction|\.commit\(" src/npc_engine/engines`
returns 0.
**Open questions for the approver:**
  - OK to standardize on the callback coordinator (Option 1), or prefer named per-use-case coordinators?
  - Is `quest_engine_helpers._require_tx_capable_session` (the `hasattr(session, "begin_transaction")`
    guard) folded into the coordinator, or kept engine-side?
  - Rollback semantics: coordinator rolls back on any exception and re-raises the original (vs. wrapping
    in a domain error)?
**Consequence if approved:** new `graph/transaction_coordinator.py`; five engine files refactored to
closures; R005 baseline shrunk by 5; ISSUE-058 item (2) closed. **Not started** — this entry is the gate.

## DEC-092: world-state DB access relocated from `world/` into `graph/` (S21.4 follow-up, ISSUE-058 item 3)
**Date:** 2026-06-11
**Context:** `world/world_reader.py` (`get_world_state`) and `world/world_writer.py`
(`upsert_world_state`, `upsert_world_state_tx`) held raw Cypher (`MATCH`/`MERGE` on `WorldState`),
the last two R005 (Cypher-outside-`graph/`) baseline entries. ISSUE-058 item (3) offered two paths:
relocate, or add a carve-out permitting each graph-peer package its own-label Cypher.
**Options considered:**
  1. Carve-out waiver: document that `world/` (a rank-2 graph-peer) may own its world-state Cypher.
     Inconsistent — every other domain's node access already lives in `graph/<x>_reader|writer.py`
     (e.g. `graph/character_reader.py`, `graph/event_writer.py`); `world/` was the lone exception.
  2. Relocate the DB access into `graph/`, leaving `world/` with only the model + time utils.
**Decision:** Option 2 (per user direction). New `graph/world_state_reader.py` (`get_world_state`) and
`graph/world_state_writer.py` (`upsert_world_state`, `upsert_world_state_tx`); moved verbatim, then the
13 call sites repointed and `world/world_reader.py` + `world/world_writer.py` deleted. `world/` now holds
only `world_state.py` (model), `time_utils.py`, `world_time_service.py`. The relocated `upsert_world_state`
(previously R006-baselined and grandfathered) was refactored under the 40-line limit by extracting shared
`_world_state_write_params` / `_world_state_from_record` helpers (also de-duplicating the two writers),
so no R006 debt was relocated.
**Why:** Node read/write is `graph/` responsibility ("Neo4j write operations, schema enforcement");
`world/` is "world-state data model + time utils". The split now matches every other domain.
**Consequence:** **R005 baseline is empty** (all Cypher-outside-`graph/` debt cleared). Imports of
`get_world_state`/`upsert_world_state*` now come from `graph.world_state_*`. ISSUE-058 fully resolved.

---

## DEC-093: S22.1 — GraphRAG seed label filter is `:Event` only (no `:Knowledge` label exists)
**Date:** 2026-06-11
**Status:** ✅ ACCEPTED (small choice, noted per CLAUDE.md token-efficiency rule)
**Context:** ISSUE-056 / roadmap S22.1 asked for a `(seed:Event|Knowledge)` label filter on
`_CYPHER_EXPAND_SEEDS` to stop the GraphRAG expansion full-node scan. Two deviations from the
literal roadmap text surfaced during implementation:
  1. **No `:Knowledge` label exists** in the schema. The node labels are enumerated in
     `graph/labels.py` (Character, Event, Secret, Location, Faction, Quest, Item, WorldState);
     `grep -r ":Knowledge"` across `src/` returns zero. GraphRAG seeds come exclusively from
     `graph_reader.get_known_event_ids_for_npc` (the NPC's `KNOWS_ABOUT` → **Event** set), so the
     only real seed label is `:Event`.
  2. **The Cypher no longer lives in `retrieval/graph_rag.py`.** It was relocated to
     `graph/graph_rag_queries.py` in Phase 21 (S21.4 Cypher migration, DEC-087/092). The roadmap's
     exit string `rg "MATCH \(seed\)" src/npc_engine/retrieval/graph_rag.py` is therefore stale.
**Decision:** Filter the seed match to `:Event` only, using the `EVENT` constant from
`graph/labels.py` (no raw label string). Apply the fix in `graph/graph_rag_queries.py` (the
correct post-S21.4 location). Adding a non-existent `:Knowledge` alternation would be a misleading
magic label that matches nothing.
**Why:** Seeds are provably Event-only; an `Event|Knowledge` filter would imply a node type the
schema does not have. If a `Knowledge` label is introduced later, extend the filter then.
**Consequence:** Expansion anchors only on `:Event` seeds; full-node scan eliminated. The roadmap
S22.1 exit is reinterpreted to target `graph/graph_rag_queries.py` (noted in the ROADMAP step).

---

## DEC-094: ✅ APPROVED — event-time fields on Memory/Event (`occurred_at_game_time` + `is_historical`)
**Date:** 2026-06-11
**Status:** ✅ APPROVED (2026-06-11, Option A) — gates ROADMAP S26.3 (Phase C). Approved even though A+B
already fixed both henryk cases live, because the data-model gap remains (the seeder stamps every memory
at "now" and `recency_score` mis-ranks ancient memories as fresh). Implementing as hardening.
**Context (ISSUE-093):** `Memory` and `Event` nodes carry only `created_at_game_time` (when the memory
was *recorded*). There is no field for *when the remembered event actually happened*. The seeder stamps
every memory at the current world time, so a decades-old war memory and a fresh one are indistinguishable,
and the GraphRAG `recency_score` ranks the ancient one as fresh. This is one of the three layers behind
NPCs presenting past experiences as the current situation (the others — the MY_ACCOUNT/knowledge_state
seam and the missing prompt past-vs-present axis — are fixed in S26.1/S26.2 without schema change).
**Proposed change (graph schema — needs approval per CLAUDE.md "ask before changing a node/edge schema"):**
  1. Add `occurred_at_game_time: GameTime | null` to the `Memory` node (and optionally `Event`) — the
     in-world time the remembered/recorded event happened, distinct from `created_at_game_time` (record time).
  2. Add `is_historical: bool = false` — a coarse flag for "this happened in a prior era / long before now",
     used by the prompt's past-recollection framing and to exclude such nodes from recency-as-fresh ranking.
  3. `CreateMemoryRequest` / `CYPHER_CREATE_MEMORY` accept and persist both fields (optional; default
     `occurred_at_game_time = created_at_game_time`, `is_historical = false` → no behaviour change for
     existing callers).
  4. Seeder: stamp Henryk's "ran dispatches in the last war" memory `is_historical=true` and split it out of
     the current-war `KNOWS_ABOUT` distorted_summary (which currently fuses past memory + current rumour in
     one first-person string).
**Options considered:**
  - **A (proposed):** explicit `occurred_at_game_time` + `is_historical` on the node. Clean, queryable,
    lets `recency_score` and the prompt treat historical knowledge correctly. Additive + optional → backward compatible.
  - **B:** encode era in `content` text only (no schema). Zero migration but unqueryable; the recency mis-rank
    and any future region/era features stay broken; relies entirely on the LLM parsing prose.
  - **C:** a separate `:HistoricalMemory` label. More invasive; fragments the Memory type for one flag.
**Recommendation:** Option A. Additive, optional, backward-compatible; unblocks both the prompt framing
(S26.2/S26.3) and correct recency ranking.
**Consequence if approved:** S26.3 implements the fields + seed split; S26.2's `age` hint reads real
event-time when present. If declined, S26.2 falls back to inferring age from `created_at_game_time` only
(weaker, since the seed stamps everything "now"), and Henryk's specific case needs a manual seed-string
split without a temporal tag.

---

## DEC-095: anti-hallucination runner verifies player-taught facts via a REST pre-flight (not a DB read)
**Date:** 2026-06-11
**Status:** ✅ ACCEPTED (small eval-harness choice; logged per the "note non-obvious choices" rule)
**Context:** S24.1 wires the `learned_from_player` category into `evals/anti_hallucination_runner.py`.
The runner's contract is `Does NOT: import from src/npc_engine/` — so it cannot call `write_belief()` or
read Neo4j directly to confirm a player-taught fact (DEC-072 BELIEVES provenance) was persisted before
scoring the case as `grounded`.
**Decision:** Pre-flight over REST. Before the dialogue call, a `learned_from_player` case issues
`GET /v1/admin/beliefs/{npc_id}` and checks that at least one persisted belief's `content` contains one of
the case's `preflight_belief_substrings` (falling back to `expected_fact_substrings`). If no matching belief
exists — or the query errors — the case is **skipped** (counts unaffected), not false-failed. This mirrors
the existing 404-skip path: a `learned_from_player` case is a no-op until `KNOWLEDGE_LEARNING_ENABLED=True`
and a prior session has seeded the belief.
**Options considered:**
  - **A (chosen):** content-substring match against `GET /admin/beliefs`. Stays inside the runner's
    REST-only contract; deterministic; testable with mocked httpx.
  - **B:** check BELIEVES-edge provenance (`source_character_id == player`). The list endpoint returns
    Belief-node fields, not edge provenance, so it would need a new/extended endpoint — more surface for
    a one-case pre-flight.
  - **C:** import `write_belief`/graph reader directly. Violates the runner's `Does NOT import from src/`
    contract.
**Consequence:** `make eval-anti-hallucination` no longer silently skips the player-taught case on the
classification path — it is now explicitly gated on a persisted belief. Closes ISSUE-090.

## DEC-096: S25.1 — ECHO_GUARD softened in prompt_builder.py (not YAML); kept on a partial-recovery A/B
**Date:** 2026-06-11
**Status:** ✅ ACCEPTED (prompt-wording tuning; logged per the "note non-obvious choices" rule)
**Context:** Phase 25 (ISSUE-083) is specced as "YAML-only — run `make eval-llm-demo` twice with the
ECHO_GUARD clause in `system_v1.yaml` softened." Two facts made the spec un-followable as written:
  1. **ECHO_GUARD does not live in YAML.** The literal `ECHO_GUARD=` reinforcement token is built from
     `_ECHO_GUARD_TEXT`, a Python string constant in `engines/dialogue/prompt_builder.py` (a pre-existing
     prompt-string-outside-`prompts/` smell, separate issue). `system_v1.yaml` has a related but distinct
     "ECHO PROHIBITION" clause (Rule 9). ISSUE-083 correctly fingers the `prompt_builder.py` line.
  2. The two voice cases run via `make eval` (`scenario_yaml_evals.py`, which loads `evals/cases/*.yaml`),
     not `make eval-llm-demo` (a separate inline runner). The A/B was driven through the named yaml cases.
**Decision:** Softened `_ECHO_GUARD_TEXT` (ISSUE-083's own sanctioned fix #1: "soften the guard wording so
it constrains echoing without flattening voice"). Dropped the always-on flatteners "answer only in your own
general terms" / "speak only from the knowledge in your context" and rephrased each directive as conditional
on an explicit player plant (number/price/name, or false-presence presupposition), adding "when the player
plants no such figure or presupposition, answer freely in your own voice and full character." Bumped
`PROMPT_VERSION` → `stage_b_v2.13`. This is a single-module prompt-constant edit (allowed without asking);
the "YAML-only" note is honoured in spirit (no dialogue logic changed). Branches/conditional injection
(fix #2) were rejected as higher anti-hallucination-regression risk (a missed plant pattern drops the guard).
**A/B result (live, qwen2.5:14b, demo seed):**
  - **Baseline v2.12:** voice cases **0/2** — deterministic fail across 3 reps (captain hedged "nothing major
    has shifted the balance"; mira read as a dry war report).
  - **Softened v2.13:** voice cases **~1/2** — 3 passes + 3 fails across a 3-rep batch (mira recovers gossip
    framing "rumors suggest…"; captain still borderline-fails on "Reports… our scouts keep us informed").
  - **Anti-hallucination guards: 5/5 PASS** on v2.13 — `aldric_fed_price` (number-echo), `false_eyewitness_henryk`,
    `false_premise_peace`, `old_henryk_no_eyewitness_claim`, `old_henryk_past_war_not_current` (Phase 26 cases).
    No moat regression.
**Why kept (not reverted):** strict phase exit ("commit only if BOTH voice cases recover") was not met, so this
is taken via the documented-decision branch. v2.13 is a strict improvement: it removes a confirmed
voice-flattener, lifts voice 0/2→~1/2, and costs nothing on anti-hallucination. The residual captain failure
is voice-judge strictness + a "reports/scouts" secondary-source habit — a voice-tuning axis, no longer the
ECHO_GUARD. ISSUE-083 stays OPEN with that narrowed residual.
**Consequence:** ECHO_GUARD reinforcement is now plant-scoped; NPC voice is freed on neutral questions while
the number-echo and false-presence guards remain. Residual voice gap tracked under ISSUE-083.

---

# Expansion program grants (2026-06-11)

> The 2026-06-11 EXPANSION_ANALYSIS produced `project-harness/expansion/OPEN_QUESTIONS.md` with an
> educated-guess Default per human decision. The project owner authorized **auto-approve everything**
> for the autonomous overnight expansion run. DEC-097..104 record those grants so the
> `/expand-parallel` loop is not blocked. Every grant is **additive / back-compatible / git-reversible**.
> Schema changes are applied by the orchestrator (never by parallel workers) just-in-time before the
> batch that needs them; if the type-registry gate cannot be made green, the loop STOPs and surfaces.
> NOTE on ids: the "Unlocks EXP-NN" references below use the **analysis** ids. After reconciliation
> against code, the execution ids are **EXP-201..230** in `EXPANSION_INDEX.md`. Map: EXP-11→EXP-211,
> EXP-17→EXP-212, EXP-18→EXP-214, EXP-19→EXP-218, EXP-34→EXP-204, EXP-35→EXP-210, EXP-41→EXP-226,
> EXP-43→EXP-228, EXP-44→EXP-229 (full map in EXPANSION_INDEX.md §mapping).

## DEC-097: Memory node — additive player-scope + salience fields (`subject_player_id`, `recall_count`, `never_forget`)
**Date:** 2026-06-11 · **Status:** ✅ ACCEPTED (grants OQ-1)
**Decision:** Add to `src/npc_engine/type_registry/base_nodes/memory.yaml` three optional, back-compat
fields: `subject_player_id: str|None` (null = world/un-scoped memory), `recall_count: int` (default 0),
`never_forget: bool` (default false). Define `MEMORY_FORGET_THRESHOLD` as a named `config.py` constant;
forgetting is gated behind `never_forget == false`. Unlocks EXP-11, EXP-17.
**Consequence:** existing memories remain valid (defaults apply). Player-scoped recall + salience-decay
become buildable as code-only changes against the extended node.

## DEC-098: Scheduler→API proactive delivery via in-process async queue
**Date:** 2026-06-11 · **Status:** ✅ ACCEPTED (grants OQ-2)
**Decision:** Deliver tick-scheduler-generated proactive lines to the WS layer through a new
`engines/proactive_dialogue/proactive_queue.py` (`asyncio.Queue` owned in `engines`); the `api` WS
handler drains it (`api`→`engines` is an allowed downward dependency — no upward import). Rejected:
callback injection (layer-violating) and polling (latency). Unlocks EXP-35.
**Consequence:** no layer-rule violation; proactive lines reach connected players.

## DEC-099: Canonical NPC emotion source = in-memory `EmotionStore` (graph mood = durable snapshot)
**Date:** 2026-06-11 · **Status:** ✅ ACCEPTED (grants OQ-3)
**Decision:** `EmotionStore` is the source of truth for the current tick and what dialogue reads; the
`MoodContagionEngine` writes **through** the store rather than around it; graph mood is the durable
end-of-tick snapshot. Resolves the EmotionStore/graph divergence. Unlocks EXP-34, de-risks EXP-42.
**Consequence:** dialogue context and director read one consistent emotion source.

## DEC-100: Memory node — additive `kind` discriminator
**Date:** 2026-06-11 · **Status:** ✅ ACCEPTED (grants OQ — EXP-18)
**Decision:** Add `kind: Literal["episodic","commitment","fact"]|None` to `memory.yaml` (null =
episodic, back-compat). Unlocks EXP-18 commitment/fact memory formation.
**Consequence:** promises and learned facts form distinct, retrievable memory kinds.

## DEC-101: UNLOCKS edge — additive `on_choice_id`
**Date:** 2026-06-11 · **Status:** ✅ ACCEPTED (grants OQ-4)
**Decision:** Add `on_choice_id: str|None` to `base_edges/unlocks.yaml` (null = auto-unlock, preserving
current behaviour; set = player choice selects the branch). Unlocks EXP-19 quest branching.
**Consequence:** quest chains gain single-choice consequence branching without breaking existing chains.

## DEC-102: New type — `player_model` node + `HAS_PLAYER_MODEL` edge
**Date:** 2026-06-11 · **Status:** ✅ ACCEPTED (grants OQ-5; Phase E)
**Decision:** Approve `base_nodes/player_model.yaml` + `base_edges/has_player_model.yaml` for NPC
theory-of-mind of the player (second-order belief, per-player provenance). Applied just-in-time before
the Phase-E batch that builds EXP-41, landed together with its first reader to avoid an unused-type gate
failure. Unlocks EXP-41 → EXP-42/43.
**Consequence:** opens the emergent-cognition schema territory; gated behind A–D landing first.

## DEC-103: BELIEVES edge — additive deception fields (`is_deception`, `deception_goal_id`)
**Date:** 2026-06-11 · **Status:** ✅ ACCEPTED (grants OQ-6; Phase E)
**Decision:** Add `is_deception: bool` (default false) + `deception_goal_id: str|None` to
`base_edges/believes.yaml`. **Coupling requirement:** the EXP-32 anti-hallucination eval must treat
`is_deception == true` beliefs as *intended* behaviour, not guard failures — EXP-43 must not ship before
EXP-32 can distinguish them. Unlocks EXP-43.
**Consequence:** NPCs can hold deliberate false beliefs the moat eval will not flag.

## DEC-104: New type — `scheme` node + `EXECUTES_SCHEME` / `SCHEME_STEP` edges + active-scheme cap
**Date:** 2026-06-11 · **Status:** ✅ ACCEPTED (grants OQ-7 + OQ-12; Phase E capstone)
**Decision:** Approve `base_nodes/scheme.yaml` + `base_edges/executes_scheme.yaml` +
`base_edges/scheme_step.yaml` for long-horizon covert NPC goals; define
`MAX_ACTIVE_SCHEMES_PER_NPC = 2` (named config constant). Detection (so schemes surface to the player)
revives the graveyard `investigation` engine as EXP-44's detection half (OQ-12), scoped inside EXP-44.
Applied just-in-time before the EXP-44 batch. Unlocks EXP-44.
**Consequence:** the flagship emergent-drama capability; XL, sequenced last; STOP + surface if the
type-registry gate cannot be made green.

## DEC-105: `demo_game/ui/emotion_panel.py` 300-line waiver (mood-contagion pair view, EXP-224)
**Date:** 2026-06-12 · **Status:** ✅ ACCEPTED (demo UI file-size waiver, consistent with DEC-029/032/034/036/049/074/075)
**Context:** EXP-224 added the mood-contagion pair view (`set_pair_emotion`/`clear_pair_emotion`/
`_draw_pair_section`) to `emotion_panel.py`, taking it to ~335 lines. The file is a single cohesive
pygame panel widget; the pair section shares the widget's render state and fonts. Splitting it into a
sibling module would scatter one renderer's logic across two files for no cohesion benefit — the same
rationale as the `left_panel.py` waiver (DEC-036).
**Decision:** Waive the 300-line rule for `demo_game/ui/emotion_panel.py`; re-baseline via
`make check-rules-update`. Each function remains ≤40 lines / ≤3 nesting; only the file-size rule is waived.
**Consequence:** demo emotion panel can render a contagion pair without an artificial split.

## DEC-107: F1.6 scheme auto-advance — what Event does a per-tick SCHEME_STEP reference? (RESOLVED → A)
**Date:** 2026-06-12 · **Resolved:** 2026-06-13 · **Status:** ✅ ACCEPTED — **Option A** (human call, 2026-06-13).
**Resolution (A):** Each scheme advance mints a **registry-valid covert Event** and links it as the next
`SCHEME_STEP`. Sub-decisions made on implementation: (1) `event_type = "scheme_advance"` — a dedicated free
string (the `event` contract's `event_type` is required but unconstrained), chosen over the originally-floated
`"discovery"` so covert steps do NOT collide with public disruption/witness rules that key on real event
types. (2) `is_public = False`, low `severity` (`COVERT_SCHEME_EVENT_SEVERITY`, below the 80 witness/disruption
thresholds) — covert by construction. (3) Events are created via the validated path
(`validate_node_write` → `node_models["event"]` → `upsert_event`) **directly**, NOT via `EventHandler.run_tick`,
so none of run_tick's public side effects (awareness seeding, reputation, world-state conditions, witnessing)
fire for a covert step. (4) Location = the schemer's current location via `get_npc_location_id`; schemes with
no locatable owner are skipped that tick. (5) Cadence/caps: `SCHEME_ADVANCE_TICK_INTERVAL` +
`MAX_SCHEME_STEPS` per scheme + a per-tick advance cap. (6) **Detection-half** stays schema-free: investigation
flips `Scheme.status` `active`→`discovered` (no new node/edge field). Unblocks F2.3 + G2.2.
**Original (OPEN) analysis retained below for context.**
**Date:** 2026-06-12 · **Status:** ⏸ OPEN — needs human design call; F1.6 advance-half DEFERRED until resolved.
**Context:** F1.6 wants the scheduler to "advance active scheme steps per tick." But `SCHEME_STEP` is an
edge `(:Scheme)-[:SCHEME_STEP]->(:Event)`, and `graph/scheme_writer.add_scheme_step` does
`MERGE (ev:Event {id})` — so calling it per tick with a fresh `event_id` **creates a bare Event node with
no `event_type`**, silently violating the registry `event` contract (`event_type` required). There is no
defined source for a scheme step's Event, so naive per-tick advancement is unsafe.
**Options:** (A) each advance creates a real, registry-valid covert Event (`event_type="discovery"`, a
valid base type) via the EventHandler/validate_node_write path, then links it as the next SCHEME_STEP —
schemes manifest as a sequence of in-world events; richer but couples the scheme tick to event creation.
(B) advancement is status/step-counter progression only (reuse the free-string `status` field +
step_order on steps that point to *existing* scheme-related events), creating no new Events — simpler, no
registry coupling, but "steps" become metadata not world events. (C) defer auto-advance entirely; schemes
advance only via explicit engine calls (current EXP-229 behaviour).
**Recommendation:** (A) for fidelity, but it is L-sized and event-coupled. **Detection half** is
independent and schema-free: reuse the `status` field (e.g. `active`→`discovered`) — no new node/edge field
(avoids a schema change; DEC-104 already blessed reviving `investigation`).
**Consequence:** until resolved, F1.6 stays `[ ]`; its only downstream dependents are F2.3 (GET schemes +
discovered flag) and G2.2 (scheme board) — both deferred with it. F1.7+ and the rest of F/G/H proceed.

## DEC-106: New node type — `dialogue_turn` (session persistence migration, F3.5/EXP-230 s2)
**Date:** 2026-06-12 · **Status:** ✅ ACCEPTED (pre-approved in DEMO_BUILD_LOOP §Schema recipes; orchestrator-applied just-in-time)
**Context:** Session turns were persisted as per-player JSON blobs on dynamic Character
properties (`session_turns_<player>`), which (a) collides distinct player ids through key
sanitisation (OQ-9), (b) sprawls per-player properties on the Character node, and (c) is not
queryable / orderable / prunable.
**Decision:** Add `base_nodes/dialogue_turn.yaml` (fields: `id`, `npc_id`, `player_id`,
`turn_index`, `role`, `content`, `occurred_at_game_time?`, `tick?`) — one node per turn,
**property-anchored** by `(npc_id, player_id)` (no new edge; matches the `player_model` node
pattern, keeps the schema surface minimal and the §Schema recipe which lists only the node).
Reuse the existing temporal convention (`occurred_at_game_time` + integer `tick`); `turn_index`
is the canonical per-pair order. Migrate `graph/session_persistence` write/read to these nodes
(replace-on-save: delete the pair's turns then re-create the capped list), add an index on
`:DialogueTurn(npc_id, player_id, tick)` via `schema_bootstrap`. Landed WITH the engine change in
one batch so the type is used immediately (no unused-type gate fail).
**Explicitly NOT this task:** a unified reified `GameTime` node (time-as-a-node). That is a
separate repo-wide decision, valuable only if cross-entity temporal correlation becomes a feature,
and must be per-day bucketed to avoid supernodes.
**Consequence:** distinct player ids never collide; turns are queryable/orderable/prunable;
`SessionStore` round-trips via the nodes on restart.

## DEC-108: `demo_game/game_end_checker.py` 300-line waiver (H1 multi-objective economy)
**Date:** 2026-06-12 · **Status:** ✅ ACCEPTED (demo UI/logic file-size waiver, consistent with DEC-029/032/034/036/049/074/075/105)
**Context:** H1 rewrote `game_end_checker.py` from a single-win/single-lose evaluator into the
multi-objective economy (faction/wealth/quest-chain/treaty win paths; legion/bankruptcy/deadline/
overreach failures; grade scoring; priority failure-selection). The file is one cohesive PURE
evaluator (no I/O) — every predicate + the `_select_failure` priority chain + `compute_grade` +
`ObjectiveState`/subtitle maps share the single concern of deciding the game outcome and change
together. It is ~343 non-blank lines.
**Decision:** Waive the 300-line rule for `demo_game/game_end_checker.py`; re-baseline via
`make check-rules-update`. `evaluate_game_end` itself stays ≤40 lines / ≤3 nesting (all logic
extracted into named `check_win_multi`/`check_lose_*`/`check_overreach`/`compute_grade`/`_select_failure`
helpers). Splitting the predicates into a sibling module would scatter one decision across files.
**Consequence:** the demo's win/lose economy lives in one readable evaluator; the function-size and
nesting rules remain enforced.

## DEC-109: `demo_game/seed_npc_data.py` 300-line waiver (H2 content data module)
**Date:** 2026-06-12 · **Status:** ✅ ACCEPTED (demo data-module file-size waiver, consistent with DEC-029/.../108)
**Context:** H2.2–H2.5 expanded the demo world (8→14 NPCs, +4 venues + 2 districts, 3→5 factions,
6→18 quests/6 chains). Per the H2.2 spec the new NPC/location/faction/quest payload data was split
into a new DATA-ONLY module `demo_game/seed_npc_data.py` specifically to keep `seed.py` smaller. The
data module is ~465 lines of pure lists/dicts (no logic).
**Decision:** Waive the 300-line rule for `demo_game/seed_npc_data.py`; re-baseline via
`make check-rules-update`. It is data with zero branching/functions; splitting one cohesive content
set across more files for no logic reason would be artificial (and the module exists to keep `seed.py`
under the limit in the first place).
**Consequence:** demo content lives in one readable data module; `seed.py` stays the orchestration file.

## DEC-110: `demo_game/ui/branch_panel.py` 300-line waiver (H2.1 modal branch widget)
**Date:** 2026-06-12 · **Status:** ✅ ACCEPTED (demo UI file-size waiver, consistent with DEC-029/032/036/108/109)
**Context:** H2.1's `BranchPanelWidget` is a single cohesive pygame modal (prompt + numbered options +
keyboard selection + the draw constants/layout for the overlay), ~346 lines. It mirrors the existing
panel widgets (`actions_panel.py`, `game_window.py` overlays).
**Decision:** Waive the 300-line rule for `demo_game/ui/branch_panel.py`; re-baseline via
`make check-rules-update`. Splitting the render into a sibling would scatter tightly-coupled draw
state/constants for no cohesion gain. Functions stay ≤40 lines / ≤3 nesting.
**Consequence:** the branch choice modal lives in one widget file, consistent with the other demo panels.

## DEC-111: `IDEMPOTENCY_ENFORCE_HEADER=false` — advisory warn vs hard-raise in staging/prod?
**Date:** 2026-06-13 · **Status:** ❓ OPEN (raised by /full-review L1-06/L1-10)
**Context:** With `IDEMPOTENCY_ENFORCE_HEADER=false` (the shipped default), all mutating endpoints are
replay-able. `config.py:258-263` emits a WARNING in staging/prod but does not raise — chosen "warn, not
raise, for back-compat." A studio that copies the dev `.env` runs replay-able mutations in prod.
**Question:** Keep advisory (warn) or hard-raise in staging/prod like the API-key check? Hard-raise is a
breaking operational change for any existing staging deploy that copies dev `.env`.
**Owner decision needed before** wiring any enforcement.

## DEC-112: Move `system_v1_router` under `admin_prefix`?
**Date:** 2026-06-13 · **Status:** ✅ DECIDED+EXECUTED 2026-06-15 (Option A, SEV-14)
**Context:** `system_v1_router` is mounted at `/v1/system/*`; the other admin surfaces sit under
`/v1/admin/*`. Relocating it improves consistency but changes the public URL (`/v1/system/events` →
`/v1/admin/system/events`), breaking existing clients.
**Decision (Option A — chosen with the user):** Relocate to `/v1/admin/system/*`, accepting the
auth-scope escalation to `graph_admin` (engines/config/metrics/events are designer/admin
introspection). `/health`+`/readiness` stay public (separate `system_router`).
**Key finding (so it isn't re-litigated):** the demo's `NPC_API_KEY` and the dashboard's localStorage
key were ALREADY admin-scoped — both already call other `/v1/admin/*` endpoints. So the move required
**no key/scope change**, only URL repointing (demo `client.py`, dashboard `js/api.js`). Pre-SDK timing
means no external consumer was broken. Mount-path regression: `test_v1_route_versioning.py`.

## DEC-113: Adopt `mypy --strict`?
**Date:** 2026-06-13 · **Status:** ❓ OPEN (raised by /full-review L3-14)
**Context:** The current `make type` gate runs non-strict and reports 0 errors. `mypy --strict` surfaces
274 errors across 87 files (bare `dict` returns, missing annotations, an `attr-defined` in `batch.py:17`).
**Question:** (a) targeted intermediate (`disallow_untyped_defs` + `warn_return_any`), (b) full `--strict`
with per-file `# type: ignore` debt, or (c) keep non-strict + add an advisory `make type-strict`? Choice
sets the scope of any typing fix work (affects SEV-06's `run_tick` change).

## DEC-114: Type the API response envelope across all 130 `OkEnvelope[dict[str,Any]]` routes?
**Date:** 2026-06-13 · **Status:** ✅ RESOLVED via SEV-16 (2026-06-15) — typed all client/SDK-consumed routes
**Context:** `response_model=` is now 147/147, but 130 routes wrap `OkEnvelope[dict[str,Any]]` — the `data`
payload is opaque to every OpenAPI/SDK client. SEV-03 fixes the scheme route specifically; the other ~129
remain. L effort.
**Question:** Do all routes, a subset (public/SDK-facing only), or log-and-defer until the SDK contract
freeze? Relevant before any Unity/Unreal SDK is generated from the OpenAPI schema.
**Resolution (SEV-16):** Typed the payloads of every route the demo client + dashboard consume (the public
mounts AND the demo-hit `/v1/admin/*` reads/writes), so each now exposes a named OpenAPI component for `data`.
Approach mirrors SEV-03's `SchemesPayload`: a `<Route>Payload(BaseModel)` set as `response_model=OkEnvelope[…]`;
wire shape unchanged. Bare-list reads of dynamic graph property-bags (factions, reputation, system engines)
use a row model with `model_config = ConfigDict(extra="allow")` — named component in OpenAPI, every graph
field still preserved verbatim. Regression-locked by `tests/unit/test_typed_payload_contract.py` (asserts each
targeted route's `data` resolves to a `$ref`, not an opaque dict).
**Kept as `OkEnvelope[dict[str,Any]]` by decision** (inline-commented, dynamic engine-aggregates / snapshots):
`clock` advance+state, `batch` gossip/event ticks, `interaction` + `/band`, `quest.py` lifecycle POSTs +
GET quest, `graph.py` generic node/edge CRUD, `system` config/metrics/schema, `memories` decay/from-arousal.
A fixed model for these would 500 on shape drift. **Out of scope (no client consumer, left `dict`):**
`graph_admin`, `locations`/`location_graph`/`location_history`, `causality`, `debts`, `groups`, `secrets`,
`traits`, `rumors`, `schedules`, `skills`, plus incidental id-ack admin writes (belief/goal/item/memory
seed+patch+delete) whose response is fire-and-forget, not a consumed contract. Re-open per-route if an SDK
consumer for any of these appears.

## DEC-115: `dependencies_advanced.py` as a second composition root — bless or fold?
**Date:** 2026-06-13 · **Status:** ✅ RESOLVED via SEV-17 (`dependencies_advanced/` package: politics/social/progression submodules, ≤91 lines each; `__init__` re-exports keep import paths stable)
**Context:** CLAUDE.md: "`api/dependencies.py` is the sole composition root." `dependencies_advanced.py`
defines `@lru_cache` singletons for 11 advanced engines and is imported by `get_tick_scheduler()` in
`dependencies_engines.py`. DEC-042/076 bless `dependencies_engines.py` but not this further split.
**Question:** Formally bless `dependencies_advanced.py` as a named second root (with a boundary rule) or
fold it back? Relates to ISSUE-105 (line-cap breach).

## DEC-116: Is `covert_event_factory`'s summary template "prompt content"?
**Date:** 2026-06-13 · **Status:** ❓ OPEN (raised by /full-review L2-10)
**Context:** `covert_event_factory.py:33` `_COVERT_SUMMARY_TEMPLATE` builds the Event `summary` data field.
If `event.summary` is later included in LLM context assembly (as other event summaries are), this template
effectively shapes LLM input and should be YAML in `prompts/` per the no-prompt-strings-outside-prompts rule.
**Question:** Confirm whether `event.summary` reaches LLM context. If yes → move to `prompts/scheming/`. If
no → document the determination in-file. Needs a data-flow trace decision.

## DEC-117: Enforce the 40-line function / 3-nesting rule, or formally waive the violators?
**Date:** 2026-06-13 · **Status:** ❓ OPEN (raised by /full-review L5-01/L5-02)
**Context:** The strict 40-line function rule is ungated and widely violated: `advance()`
(`tick_scheduler.py:303`) is 373 lines at nesting depth 7; 14 more functions exceed 40 lines (`dispatch()`
201, `seed()` 202, `assemble_tier_a_context()` 186). Only file-size waivers exist (DEC-042 etc.), none for
function length.
**Question:** Add an enforcing gate + refactor/​waive the ~15 functions, or formally re-classify the
40-line limit as a guideline for orchestration loops with per-function DEC waivers? Either way the rule
should stop being silently violated.

## DEC-118: `investigation_service.py` — raw `CREATE` vs `MERGE` (dedup semantics)?
**Date:** 2026-06-13 · **Status:** ❓ OPEN (raised by /full-review L4-09)
**Context:** The six `investigation_service.py` writers use raw `CREATE`; duplicate calls silently create
duplicate nodes. SEV-05 adds tests for the CURRENT behavior; whether to switch to `MERGE` (idempotent) is a
graph-write-semantics change that affects dedup and must be decided deliberately.
**Question:** Keep `CREATE` (and rely on callers for uniqueness) or switch to `MERGE`? A schema/behavior call.

## DEC-119: Session-ownership — migrate 14+ graph sub-writers to `AsyncTransaction`, or bless the distributed-tx pattern?
**Date:** 2026-06-13 · **Status:** ❓ OPEN (raised by /full-review L2-01/L2-03)
**Context:** CLAUDE.md: "graph sub-writers receive `AsyncSession` as a parameter; `graph_writer.py` is the
only file that opens and commits transactions." This is systemically violated — 14+ `graph/` files open
their own transactions (`belief_service`, `goal_service`, `memory_service`, `currency_writer`,
`scheme_writer`, …). SEV-01 fixes only the new scheme files; fixing only those creates an inconsistent
standard.
**Question:** Commit to migrating all `graph/` sub-writers to accept `AsyncTransaction` (large refactor), or
amend the rule to bless the distributed begin_transaction pattern with a DECISIONS entry? Decide the
standard before more graph writers are added.

## DEC-120: `DistortionType` — `Literal` vs `str`/extensible enum?
**Date:** 2026-06-13 · **Status:** ❓ OPEN (raised by /full-review L7-01-R)
**Context:** Gossip distortion strategies are now an open `STRATEGY_REGISTRY`, but `DistortionType` is still
a closed `Literal` and `REGISTRY_KEYS` is frozen at import — a 5th strategy is unreachable at runtime and
rejected by the Literal/`GossipDistortion` model. Loosening to `str` loses IDE/Pydantic enum checking and
affects the `mutation_type` string serialized on BELIEVES_RUMOR edges.
**Question:** `str` + runtime validator against the registry, or an extensible enum class? A serialization/
type-safety trade-off.

## DEC-121: Split the fat `LLMClientProtocol` (ISP) before the SDK contract freeze?
**Date:** 2026-06-13 · **Status:** ❓ OPEN (raised by /full-review L7-08)
**Context:** `protocols.py` bundles `generate` + `generate_structured` + `stream` + `health_check` +
`model_name`. A streaming-only or structured-only backend must stub the rest, risking LSP drift. Splitting
into `LLMGenerateProtocol` / `LLMStructuredProtocol` / `LLMStreamProtocol` is the ISP-correct shape.
**Question:** Split now (before any SDK client is built against the protocol shape — a breaking change
afterward) or defer? Decide before the OpenAPI/SDK contract freeze.

## Review decisions DEC-111…121 — RESOLVED 2026-06-14 (owner, via /fix-next write-up)

The DEC-111…121 stubs above are resolved as follows. Each becomes a Fix-now backlog
item (SEV-13…SEV-23) in `review-fixes/INDEX.md`.

- **DEC-111 → SEV-13 (idempotency):** HARD-RAISE in staging/prod when `IDEMPOTENCY_ENFORCE_HEADER=false`
  (mirror the API-key/Neo4j-password gates). Breaking for deploys copying dev `.env` — intended.
- **DEC-112 → SEV-14 (system router):** MOVE `system_v1_router` under `admin_prefix` (`/v1/admin/system/*`).
  Public URL change; do before any SDK consumer exists.
- **DEC-113 → SEV-15 (mypy):** Adopt full `mypy --strict`; dedicated phase fixes ALL 274 errors (87 files),
  then flip the `make type` gate to strict. Largest item — expect sub-phases.
- **DEC-114 → SEV-16 (envelope typing):** Type `OkEnvelope[T]` payloads for PUBLIC/SDK-facing routes first
  (npc_state, dialogue, schemes, …); defer internal/admin routes.
- **DEC-115 → SEV-17 (composition root):** ✅ DONE — `dependencies_advanced/` package with politics/social/
  progression submodules; `__init__` re-exports the 13 `get_*` names so callers are unchanged.
- **DEC-116 → SEV-18 (covert template):** TRACE whether `event.summary` reaches LLM context; move the
  template to `prompts/scheming/` only if it does, else document it as data-only in-file.
- **DEC-117 → SEV-19 (fn-length):** Add an R006-style 40-line gate; REFACTOR the worst (`advance` 373/depth7,
  `dispatch` 201, `seed` 202); log per-function DEC waivers for the genuinely-cohesive remainder.
- **DEC-118 → SEV-20 (investigation writes):** Switch `investigation_service.py` writers from `CREATE` to
  `MERGE` on stable identity keys (idempotent on retry; matches sibling writers). Builds on SEV-05 tests.
- **DEC-119 → SEV-21 (session ownership):** MIGRATE all 14+ graph sub-writers to accept an `AsyncTransaction`
  param; `graph_writer` coordinates. Large graph-layer refactor — true single-owner transactions.
  **DONE 2026-06-15 (munich-demo, 6 family commits `8841abc`→player-model).** Implemented via
  `transaction_coordinator.run_in_tx`: each sub-writer now runs an inner `_work(tx)` closure instead of
  calling `session.begin_transaction()`. `begin_transaction(` is now confined to `transaction_coordinator.py`;
  no engine opens a transaction. The CLAUDE.md "Session ownership" rule wording (`graph_writer.py` is the only
  file that opens/commits) is updated to name `transaction_coordinator.py` as the single owner that
  `graph_writer` and all sub-writers delegate to. Engine call-sites still pass an `AsyncSession` (preserved
  signatures); removing the session from engines is the follow-on **Track D / GraphRepository facade**.
- **DEC-120 → SEV-22 (distortion type):** Type `DistortionType` as `str` validated against the live
  `STRATEGY_REGISTRY`; make `REGISTRY_KEYS` reflect live state (true add-by-new-file OCP).
- **DEC-121 → SEV-23 (LLM protocol):** Split `LLMClientProtocol` into `LLMGenerateProtocol` /
  `LLMStructuredProtocol` / `LLMStreamProtocol`; engines depend on the narrow one they use. Do pre-SDK-freeze.

## DEC-116 outcome (2026-06-14): covert summary is NOT LLM-bound — kept in Python
Trace result: covert scheme-advance events are linked to a Scheme via `SCHEME_STEP` only; no code creates a
`KNOWS_ABOUT`/`WITNESSED` edge to them (is_public=False, severity 15 < witness threshold), and
`mark_scheme_discovered` only flips `scheme.status`. LLM dialogue context pulls events exclusively via
`KNOWS_ABOUT` (`graph/event_queries.py`, `retrieval/subgraph_retriever.py`). So `event.summary` for covert
steps reaches the intrigue-board UI (`/npc/{id}/schemes`) but never the LLM → the no-prompt-strings rule
does not apply. Documented inline in `covert_event_factory.py`. Re-open if covert events ever get a
`KNOWS_ABOUT` edge.

## DEC-122: GraphRepository facade — how should engines depend on the graph layer?
**Date:** 2026-06-15 · **Status:** ✅ CLOSED — Wave 5 complete (2026-06-17); all 5 waves done, `engines/` free of neo4j imports · **Brief:** SEV-24
**Context:** SEV-21 made the graph layer the single transaction owner, but engines still import concrete
graph functions and receive an `AsyncSession` per `run_tick` (68 files reference `neo4j`). The goal is to
make the graph layer a swappable boundary (interpose a cache, swap the DB, or split into a graph
microservice). That requires engines to depend on an abstraction, not on `neo4j` + graph functions.
**Decision:** Per engine domain, define a small structural **Port Protocol** in the *engines* layer (engines
own the abstraction — DIP) with domain-typed methods and **no Neo4j types in signatures**. Implement a
**Neo4j adapter in `graph/repositories/`** that holds the `GraphDB` driver holder, opens a session per
operation, and delegates to the existing query/writer functions. The adapter conforms to the Port
**structurally** (no import — avoids the forbidden graph→engines dependency); mypy verifies conformance at the
api composition root, where the concrete adapter is injected into the (singleton) engine via `__init__`.
During migration the engine's `run_tick` keeps accepting and ignoring the scheduler's `session=` kwarg
(via `**_`); the `session` param is removed from the BaseEngine protocol + `advance()` only once every engine
is migrated (final Track-D step).
**Why structural-port-in-engines (not a protocol in graph/):** so a future HTTP/microservice or caching
adapter — living outside `graph/` — can satisfy the same Port without the engine depending on `graph/` at all.
**Reference slice (DONE 2026-06-15):** `need` domain — `engines/need/need_graph_port.NeedGraphPort` +
`graph/repositories/need_repository.Neo4jNeedRepository`; `NeedDecayEngine` now injects the port and imports
no `neo4j`/graph symbol. Remaining ~67 engine files migrate per domain across later sessions.
**Deferred:** row payloads stay `dict[str, Any]` (behavior-preserving); converting to Pydantic row models is
folded into the strict-typing pass (SEV-15).

## DEC-124: Shippable demo game — dual LLM path + stay on Neo4j (copyleft deferred)
**Date:** 2026-06-18 · **Status:** 🟡 OPEN (direction set; two sub-decisions deferred) · **Drives:** ROADMAP "Next — Shippable demo game (B2B proof-slice)" (SHIP-01..11)
**Context:** Engine + demo are feature-complete (Phases 0–26, EXP-201..230, F/G/H, SEV-01..24 all shipped).
End goal is **B2B licensing to studios**. The proof a studio actually needs is not a bigger engine but
evidence the simulation carries a real player experience + a recognizable integration path. So the next
deliverable is a small **downloadable demo game** (proof-slice, not a full game). Two runtime questions had
to be settled to plan it: how the LLM runs on a player's machine, and what to do about Neo4j's license in a
*distributed* build.
**Decision (LLM — dual path):** Support **both** at first-run: **(A) local inference** — bundle / first-run-install
Ollama + a **size-tiered** model (≈3B/7B/14B, defaulted by detected VRAM) so the privacy/offline story holds;
**(B) bring-your-own API key + provider** — works on any machine, no GPU. Both go through `LLMClientProtocol`
+ the factory registry (OCP): path B is a registered hosted-API adapter (no engine edits), path A reuses the
Ollama adapter. Rationale: local is the differentiator we sell to studios; the API path is the universal
fallback for players without a capable GPU and is nearly free to add.
**Decision (graph — stay on Neo4j now):** Keep Neo4j for the engine and the bundled demo build. **Do not**
re-platform the `graph/` layer pre-demo.
**Deferred (revisit once a demo runs):**
- **Neo4j Community is GPLv3** — bundling it inside a distributed commercial game has copyleft implications.
  Resolution options: (a) Neo4j commercial/startup license, (b) require the player to supply Neo4j (bad UX),
  (c) migrate `graph/` to an embeddable permissive Cypher store (e.g. **Kùzu**, MIT, embedded, no server).
  Explicitly **not** decided now — revisit when the licensing question is concrete, not hypothetical.
- **Game-client platform (SHIP-01)** — Unity (recommended: doubles as the studio integration reference, ties
  into the deferred Phase X Unity SDK) vs a web/Ren'Py slice (faster to a "players react" signal, but not an
  integration proof). Needs its own entry when chosen.
**Why deferring copyleft is safe:** the backend-packaging + dual-LLM work (SHIP-02..05) is identical whether
or not the graph store later changes; only SHIP-04's Neo4j-launch step is graph-specific and is swappable.
The decision blocks nothing on the critical path to a running demo.

## DEC-140: ISSUE-053 rules-baseline — accepted cohesive-by-design debt (waiver catalog)
**Date:** 2026-06-22 · **Status:** ✅ ACCEPTED · **Drives:** ISSUE-053 / REM-W8 close; `scripts/rules_baseline.txt`
**Context:** ISSUE-053 originally tracked "57 grandfathered `check-rules` violations" spanning prints (R002),
swallows (R003), `raise Exception` (R004), Cypher-leak (R005), and demo-imports (R007). Those clusters are
now **fully cleared** — the baseline contains **zero** R002/R003/R004/R005/R007 entries. What remains is
only **R001** (file > 300 non-test lines) and **R006** (function/method > 40 lines). The original "Done when
empty" criterion is unreachable without violating prior waivers (e.g. DEC-033/034 permanently except
`demo_game/seed.py`/`client.py`; DEC-016/042 except `context_builder.py`/`tick_scheduler.py`) and conflicts
with the engine rule "smallest diff, no new abstractions, prefer consolidating over adding" — splitting
cohesive files purely to satisfy a *physical*-line counter adds indirection.
**Decision:** Redefine ISSUE-053 "done" as: *every remaining baseline entry maps to a documented waiver (a
DECISIONS entry and/or a top-of-file justifying comment); entries are removed from the baseline only when a
real, complexity-reducing fix lands.* The ratchet (`scripts/check_rules.py`) already prevents the debt from
growing — a NEW R001/R006 fails CI.
**High-value clear taken (2026-06-22):** Consolidated the 4-way-duplicated output-token metric block in
`engines/dialogue/llm_client.py` into `_emit_tokens_out` (DRY), bringing `DialogueLLMClient.stream_text`
under 40 lines. Baseline 137 → 136.
**Accepted R006 remainder (105 functions, canonically enumerated in `scripts/rules_baseline.txt`):** These are
cohesive orchestrators/handlers whose length is driven by mandatory multi-line docstrings (Args/Returns/Raises
per CLAUDE.md) and black-expanded keyword-argument calls over low-complexity logic — not tangled control flow.
Forcing each under 40 *physical* lines requires 2–3 artificial private helpers apiece (more total code, more
indirection) without a readability gain. Examples already individually waived: the dialogue cluster (DEC-123).
No per-function comment is required; this entry is the catalog and the baseline file is the enumeration.
**Accepted R001 remainder:**
- **`demo_game/` cluster (18 files)** — parked at ROADMAP S21.6 ("high split risk, low value"); the major
  files are individually waived: DEC-029/032/033/034/049/074/075/105/108/109/110.
- **`src/npc_engine/` files** — `context_builder.py` (DEC-016), `tick_scheduler.py` (DEC-042),
  `context_budget_enforcer.py` (DEC-073), `utils/errors.py` (DEC-091), `config.py` (DEC-077),
  `chapter_engine.py` (DEC-059), `quest_generation_engine.py` (S3.1 note), `dialogue_handler.py` (prose
  300-line waiver). Remaining undocumented files (`data/api_seeder.py`, `graph/intent_queries.py`,
  `engines/quest/quest_lifecycle_engine.py`, `engines/dialogue/prompt_builder.py`,
  `engines/gossip/gossip_handler.py`) get a top-of-file justifying comment pointing here.
**Revisit:** when a file gains a genuine new seam (a distinct responsibility, not a line-count split) or a
function's *logic* (not its docstring) grows, do the real split and ratchet down. Until then the baseline is
accepted debt, not an open task.

## DEC-141: Standardize all engine LLM configs on qwen2.5:7b for local single-model runtime
**Date:** 2026-06-22 · **Status:** ✅ ACCEPTED · **Drives:** `src/npc_engine/engines/*/llm_config.yaml`
**Context:** The five engine `llm_config.yaml` files referenced three different Ollama models —
`qwen2.5:14b` (dialogue/memory/proactive), `mistral:7b-instruct` (chapter, NOT pulled on the dev machine),
and `mixtral:8x7b` (quest_generation, 26 GB). On a single local GPU this caused: (a) `mistral:7b-instruct`
missing → chapter engine LLM errors; (b) `mixtral:8x7b` cold-loads of 26 GB → `/v1/clock/advance` exceeding
the demo client's 15 s timeout; (c) model thrashing as ticks switched models. The target is a downloadable
game that runs fully locally (DEC-124 path A), where one resident model is far more reliable than three.
**Decision:** Point all five engines at `qwen2.5:7b` (already pulled, ~2× faster than 14b, ~4.7 GB resident,
no missing model, no 26 GB cold-load). Per-engine config is unchanged structurally, so any engine can be
re-pointed at a larger/specialized model later by editing its `llm_config.yaml` (OCP — no code change).
**Trade-off:** Slightly lower generation quality than 14b/mixtral for dialogue and quest-generation, accepted
in exchange for a single resident model, no missing-model failures, and tick latency under the demo timeout.
Revisit if a machine with more VRAM is targeted, or per-engine quality needs justify a second resident model.

## DEC-142: Run all engines on qwen2.5:14b (supersedes DEC-141) — quality over latency
**Date:** 2026-06-22 · **Status:** ✅ ACCEPTED (supersedes DEC-141) · **Drives:** `src/npc_engine/engines/*/llm_config.yaml`
**Context:** DEC-141 standardized every engine on `qwen2.5:7b` for speed/one-resident-model. Live eval runs
(`scenario_demo_game_judge`) showed 7b materially weakens NPC voice/persona — captain_sorn hedges, mira loses
warmth + source attribution, old_henryk stops distorting — turning the borderline ISSUE-083 voice cases into
clear fails. The owner prioritizes showcase quality for the upcoming Unreal demo over per-call latency.
**Decision:** Point all five engines at `qwen2.5:14b` (already pulled, ~9 GB, one resident model). This keeps
the single-model simplicity that motivated DEC-141 (no missing `mistral:7b-instruct`, no 26 GB `mixtral`
cold-load) while restoring voice quality. **Supersedes DEC-141.**
**Trade-off:** Dialogue ~11 s/call vs ~3 s on 7b; background ticks (`/v1/clock/advance`) are slower and may
exceed the demo client's 15 s `graph_timeout` under heavy ticks — acceptable for quality-first local runs.
ISSUE-083 (captain voice) may remain borderline even on 14b; it is documented and non-blocking.
Revisit if latency becomes the priority (drop back toward 7b) or a larger-VRAM machine allows per-engine tiers.

## DEC-145: evals/matchers.py size waiver (474 lines, >300 limit)
**Date:** 2026-06-23
**Context:** EVAL-B3 adds `judge_refusal()` + its YAML loader to `matchers.py`. The phase
constraint explicitly requires "judge transport stays in the cov-measured `matchers.py`"
(a split would remove the new lines from `--cov`, losing coverage credit). File is now 474 lines.
**Decision:** Waive the 300-line limit for `evals/matchers.py`. The module is a single cohesive
set of expectation evaluators sharing `_run_binary_judge`, `JudgeResult`, `EvalConfigError`,
and the judge-model/URL singletons. Splitting into matcher sub-modules would require re-exporting
all shared types and break the `--cov` requirement without structural benefit.
**Rationale:** Same precedent as DEC-140 (cohesive-by-design debt, documented waiver).
Every refusal and tone judge function must share `_run_binary_judge` and the module-level
singletons; extracting them into a separate file would create circular-import risk or a
helper module with no independent test surface.

## DEC-143: Eval judge model MUST differ from the generation model (no self-evaluation)
**Date:** 2026-06-23 · **Status:** ✅ ACCEPTED · **Drives:** `evals/judge_config.py`, `evals/matchers.py`, `e2e/helpers/judge_client.py`, `e2e/scenarios/scenario_*_judge.py`
**Context:** The eval suite used `qwen2.5:14b` (the generation model per DEC-142) as the LLM judge in
`matchers.py` and `scenario_demo_game_judge.py`, and `qwen2.5:7b` (same family) in `scenario_llm_judge.py`.
The model graded its own output — a Stage-A baseline run showed a concrete self-eval false positive
(`case_adv_lira_troop_positions`: a clean refusal flagged "affirmed false claim" with empty reasoning).
`_make_judge()` was also duplicated verbatim across the two scenario files.
**Decision:** Introduce a single src-free resolver `evals/judge_config.py` consumed by both `matchers.py`
and the e2e `judge_client.py`. The judge model defaults to **`mixtral:8x7b`** (different family from the
`qwen2.5` generation model). `resolve_judge_model()` **hard-fails** (`JudgeModelCollisionError`) if the
resolved judge exactly equals any engine generation model discovered from the `llm_config.yaml` files, and
logs a loud **warning** on a same-family judge (e.g. `qwen2.5:7b`). The duplicated `_make_judge()` /
`_ollama_reachable()` are consolidated into `e2e/helpers/judge_client.py`. `JudgeModelCollisionError` is a
local eval exception (mirrors `EvalConfigError`) so `evals/` stays src-free.
**Trade-off:** `mixtral:8x7b` is ~26 GB, so judge passes are slower than qwen2.5 — acceptable for an offline
eval harness. The exact-match-fail + same-family-warn rule (vs same-family-fail) keeps `qwen2.5:7b` usable as
a judge in a pinch while still flagging the weaker separation.

## DEC-149: All five engines standardise on qwen2.5:7b (supersedes DEC-142)
**Date:** 2026-07-31 · **Status:** ✅ ACCEPTED · **Drives:** `src/npc_engine/engines/*/llm_config.yaml`, `evals/judge_config.py` (discovery), EVAL-P0.1, EVAL-P1.1
**Context:** DEC-141 put all engines on `qwen2.5:7b`; DEC-142 reverted to `qwen2.5:14b` for quality. The
working tree had since drifted into a **mixed fleet** — an unstaged `14b → 7b` edit on `dialogue` only,
with `chapter`, `memory_consolidation`, `quest_generation` and `proactive_dialogue` still on `14b`, while
`CLAUDE.md`'s Stack table documented `14b`. This is fatal to the EVAL program specifically: `RunConfig`
(EVAL-P1.1) records a single `generation_model`, and `judge_config.discover_generation_models()` globs
**all five** configs — so a mixed fleet makes "which model produced this number" unanswerable and makes
every recorded eval number uninterpretable.
**Options:**
  1. All five → `7b` — one resident model (~4.7 GB) on 12 GB VRAM, ~2× faster per turn than 14b.
  2. `dialogue` only → `7b` — smallest diff, but formalises the drift and keeps `RunConfig` dishonest.
  3. All five → `14b` — honours DEC-142, but ~2× the wall-clock on all 94 dialogue POSTs per full run,
     and k=3/k=15 estimates scale directly off per-turn latency.
**Decision:** Option 1. All five engines on `qwen2.5:7b`, and `CLAUDE.md` is the authoritative source —
pinned by `tests/unit/evals/test_model_identity.py`, which fails if the Stack table and any engine
`llm_config.yaml` diverge, or if the fleet ever declares more than one model again.
**Trade-off:** Lower per-turn generation quality than `14b` — the exact trade DEC-142 rejected. Accepted
because the EVAL program's purpose is to *measure* quality rather than assume it, and an unmeasured
quality preference is worth less than an attributable baseline. If EVAL-P0.4 shows 7b materially below the
Stage-A pass counts (`make eval` 41/53, anti-hallucination 27/40), revisiting is a one-line change per
engine plus the doc — the test makes the divergence impossible to do silently.
**Also in this change:** `e2e/scenarios/scenario_voice_from_graph.py` hardcoded `JUDGE_MODEL` default
`qwen2.5:14b` and built its own `OllamaAdapter`, **bypassing the DEC-143 collision guard entirely** — it
now routes through `e2e/helpers/judge_client.py` like the other two judge scenarios.
**Judge unaffected:** `mixtral:8x7b` stays the default judge (DEC-143). It is a different family, so the
separation invariant holds; and holding the judge fixed is what keeps the EVAL-P0.4 baseline comparable
to the Stage-A numbers. Judge cost is a separate lever, measured at EVAL-P0.4, not pre-emptively cut.

## DEC-150: Complete ISSUE-003 — delete the dead `LLM_BACKEND` / `OLLAMA_MODEL` env keys, and enforce DEC-143 by AST scan
**Date:** 2026-07-31 · **Status:** ✅ ACCEPTED · **Drives:** `.env.example` (both copies), `CONTRIBUTING.md`, `tests/unit/evals/test_judge_bypass_guard.py`
**Context:** Three items surfaced while sweeping stale model references for DEC-149.
  1. **Dead env keys.** `ISSUE-003` (fixed 2026-05-06) removed `LLM_BACKEND` **and** `OLLAMA_MODEL` from
     `config.py` — superseded by per-engine `llm_config.yaml`. The `.env.example` cleanup was missed, so both
     keys stayed published in both copies. A scan of all 55 keys found exactly these two absent from
     `config.py`; the other 53 are live. `OLLAMA_MODEL`'s value was `mixtral:8x7b` — the *judge* model —
     so it advertised the wrong model for a setting that did nothing.
  2. **A broken contributor instruction.** `CONTRIBUTING.md` told contributors to set `LLM_BACKEND=mock` to
     run without an LLM. That has been inert since ISSUE-003: backend selection reads
     `engine_config.llm.backend` (`factory.py:71`). The documented no-GPU path did not work.
  3. **An unenforced invariant.** DEC-143's judge-separation rule was bypassed for months by
     `scenario_voice_from_graph.py`, whose docstring claimed compliance it did not have. Nothing failed.
**Decision:**
  1. **Delete** both keys from both `.env.example` files, replacing them with a comment naming
     `llm_config.yaml` as the real source. Not re-wired as overrides — that would reverse ISSUE-003 and
     reintroduce the global-vs-per-engine precedence ambiguity its removal eliminated.
  2. **Document the real mechanism** in `CONTRIBUTING.md`: set `llm.backend: mock` in the five engine YAMLs.
     Verified working — `mock` is a registered backend and `EngineModelConfig` validates it.
  3. **Add `tests/unit/evals/test_judge_bypass_guard.py`**, an AST scan of `evals/`, `e2e/scenarios/` and
     `e2e/helpers/` rejecting (a) `os.getenv("JUDGE_MODEL", <default>)` and (b) direct `OllamaAdapter(...)`
     construction outside `judge_client.py` / `judge_config.py`.
**Validation:** the detector was run against the **pre-fix** `scenario_voice_from_graph.py` recovered from
git and flagged both halves of the real bypass at the exact lines (`:32` env default, `:39` adapter) — the
guard is proven against the historical defect, not only against synthetic samples. It also carries
self-tests for good/bad/allowlisted sources and a `test_scan_covers_the_known_judge_consumers` check so a
mis-rooted glob cannot report an empty tree as clean.
**Trade-off:** the mock path is now honest but clunkier to follow (five tracked YAMLs go dirty rather than
one env var). Accepted over restoring an override: a truthful clunky path beats a convenient false one, and
re-adding the override is a reversible follow-up if contributor friction proves real. The AST guard's
allowlist is a small maintenance surface, accepted because the invariant it protects already failed once
silently.

---

## DEC-151: Overnight roadmap loop — Git Bash substrate, task granularity, fenced queue
**Date:** 2026-08-01 · **Status:** ✅ ACCEPTED · **Drives:** `scripts/expand_loop.sh`, `scripts/loop_*.{sh,py}`, `scripts/*roadmap_cursor*.py`, `scripts/gate_*.py`, `scripts/classify_gate_failure.py`, `scripts/scan_fix_diff.py`, `.claude/commands/expand-linear-next.md`, `.claude/commands/fix-make-failure.md`, `Makefile` (`roadmap-verify`), `project-harness/ROADMAP.md` (queue fence)
**Context:** Ported an overnight roadmap loop from a Linux work repo (`overnight-roadmap-loop-kit.zip`).
It implements one ROADMAP task per fresh headless session, gates it, ticks it, commits it, and
continues unattended. Analysis and the full port brief: `project-harness/OVERNIGHT_LOOP_PLAN.md`;
operator guide: `project-harness/OVERNIGHT_LOOP.md`.

**Decisions:**
1. **Substrate — Git Bash, single working copy, no WSL.** The kit recommends WSL2, but this project's
   venv, `make`, Docker, Ollama and the authenticated `claude` CLI are all Windows-native; WSL costs a
   second auth, a second venv and a `/mnt/c` boundary for a gate that is 100 % Windows Python. MSYS2 was
   rejected despite shipping `flock`/`setsid`: its `msys-2.0.dll` differs from Git Bash's (Jan 2026 vs
   Aug 2025), mixing runtimes is fragile, and its advantage does not address the real hazard (below).
   Claude Code's own Bash tool *is* Git Bash, so future maintenance sessions match the runtime.
2. **One task per session**, not one phase. Phases here hold 2–5 heavy tasks and would exceed the 90-min
   timeout. Tasks already carry `Files:` / `RED anchor:` / `Validation:`, which is an ideal unattended unit.
   `/expand-next` is untouched for interactive use; the loop uses a new `/expand-linear-next`.
3. **A `<!-- LOOP:QUEUE -->` fence in ROADMAP.md** scopes the loop to EVAL-P0..P7. Measured: 45 open tasks
   exist, but **19 are traps** — Phase PERF (8), Phase EVAL (5), two bullets inside `## Completed ✅`,
   Parked (2), optional PR-9, and one entry that is a question. A heuristic ("only `## Active`") would
   still have swept up PR-9. Explicit fence beats inference.
4. **Done is the checkbox, never `✅`.** This roadmap writes `✅` freely in prose (`DEC-147 ✅ ACCEPTED`),
   so the kit's `✅ DONE` token would mark nearly every task done on sight.
5. **AUTOFIX checks shell out to `make`**, not to `ruff`/`mypy` directly, so the classifier tracks gate
   edits the roadmap itself plans (EVAL-P0.3 widens `lint`; EVAL-P6.3 rewrites seven targets).
6. **`scripts/rules_baseline.txt` is a frozen path.** Unique to this repo: `make check-rules-update`
   legitimately rewrites the violation baseline, so a repair session running it launders every new
   violation into "expected" and the gate goes green having fixed nothing.
7. **Services (`--with-services`) default OFF**, preflight-only. A failed boot degrades to skipping and
   must never turn the gate red — an unreachable daemon at 2am is infrastructure, not a regression.
   The mixtral judge (26.44 GB on a 12 GB GPU → CPU) is explicitly not loop work; DEC-144's
   generate-once/judge-many split already separates it.
8. **`--dangerously-skip-permissions` is the default**, matching the precedent in the superseded
   `run-roadmap-loop.sh`. This overrides the global "never use it" rule *for unattended runs only*,
   by explicit user decision; `--permission-args` allows switching to an allowlist without a code change.

**Windows hazards found by measurement (not assumption):**
- **`timeout` leaves the process tree alive** (rc=124 while grandchildren survive). A hung `claude` would
  hold the git index and burn quota all night. Fixed via `/proc/<pid>/winpid` + `taskkill //T //F`, with
  the reap **verified**; proven in the rig (process count unchanged across a forced timeout).
- **CRLF:** `ROADMAP.md` is 1183/1183 CRLF with `core.autocrlf=false`. The kit's `read_text`/`write_text`
  would rewrite every line LF on each `--mark`, turning one-line task commits into whole-file diffs.
  The cursor uses `newline=""` on both ends; a regression test asserts a mark touches exactly 2 lines.
- **UTF-8:** a cp1252 child dies on the roadmap's `—→✅⚠️`; all children get `PYTHONUTF8=1`.

**Validation:** exercised end-to-end by a throwaway rig with stub gates and a fake `claude` earlier on
`PATH` — the whole loop runs in ~40 s with zero model calls. It caught two real bugs before any night was
spent: a phase boundary firing twice (`run_phase_boundary` clobbered the `rc` used as the follow-up guard)
and `checkpoint_reports` silently failing because `git add` aborts whole on a missing pathspec. Verified
paths: full drain (3 tasks / 2 phases, one boundary each), ask-gate skip, timeout + tree reap, red gate →
`CLASSIFICATION=AUTOFIX` → bounded repair → revert → flag → tolerate, and no-token → clean halt.
`make check` green after the port: **2655 passed, 29 skipped, 87.10 % coverage** (was 2618; +37 harness tests).

**Rejected:** a PowerShell rewrite (the kit's own brief calls it a multi-day project that re-introduces
every scar); tracking progress in a side-file cursor (the commit must be the transaction).

---

## DEC-152: Reference-labeller model separation — labeller is `claude-opus-5`
**Date:** 2026-08-02 · **Status:** ✅ ACCEPTED · **Gates:** `EVAL-P5.2` · **Drives:** `evals/label_runner.py`, `evals/calibration_records.py`, `Makefile`
**Context:** EVAL-P5 calibrates each scorer against adjudicated labels. Because the maintainer adjudicates
*model-proposed* labels rather than labelling cold, the pre-labelling model is load-bearing: it defines the
starting point for every human verdict and therefore, indirectly, every κ the program publishes.

DEC-143 established that the eval judge must differ from the generation model (no self-evaluation). The same
invariant must extend to the labeller, or the calibration measures a model against itself one step removed.

**This decision exists because the roadmap claimed it already did.** `EVAL-P5` said *"propose **DEC-149** —
reference-labeller model separation … It gates EVAL-P5.2"*, and `EVAL-P5.2` then said *"✅ DEC-149 ACCEPTED
2026-07-31 — no longer a halt condition."* But `DEC-149` is *"All five engines standardise on qwen2.5:7b"* —
an unrelated decision written during EVAL-P0.1. A grep for `labeller|labeler` across DECISIONS.md returns
nothing substantive. **The ask-gate was marked cleared by a decision that was never made.**

That was not cosmetic. The overnight loop's ask-gate detector is a regex on the literal string `ask-gate`
(`scripts/_roadmap_cursor_core.py:39`), so P5.2 no longer carried a live gate — it carried a *clearance*. An
unattended session reaching it would have picked its own labeller, wired a paid API client, and spent money
against a policy nobody approved.

**Decision:**
1. **Invariant:** the reference labeller ∉ {discovered generation models} ∪ {judge model}, enforced at runtime
   by `LabellerModelCollisionError`, mirroring `judge_config.resolve_judge_model`'s `JudgeModelCollisionError`.
2. **Labeller = `claude-opus-5`** via raw `httpx` against `POST /v1/messages`
   (`anthropic-version: 2023-06-01`). The `anthropic` SDK stays out — it is a new dependency and trips the
   CLAUDE.md ask-gate; the REST surface needed here is one endpoint.
3. **Prefer the Batches API** (`POST /v1/messages/batches`) — 50 % cheaper, and this is a bulk offline job with
   no latency requirement. Results are keyed by `custom_id` and return in **any** order; key by it, never by
   position.
4. `ANTHROPIC_API_KEY` from env only. Never committed, never logged, never in an error message.

**Options considered:** `claude-sonnet-5` ($3/$15 per Mtok, ≈$0.65) and `claude-haiku-4-5` ($1/$5, ≈$0.33)
were both cheaper; a two-model panel (Opus 5 + Sonnet 5, disagreements prioritised for adjudication) was the
most informative. A third *local* Ollama model was also viable and free.
**Rationale for Opus 5:** cost is not the axis. 500 labels ≈ **$4** at $5/$25 per Mtok, halvable via Batches —
against 4–6 h of maintainer adjudication time, the dollar figure is noise. What the labeller buys is the
quality of the anchor: you adjudicate its proposals, so a weak pre-label biases you toward weak judgments,
which is the precise opposite of what a calibration artifact is for. Saving $3 on the artifact that defines
"correct" for every downstream κ is a false economy. The local-model option was rejected for the same reason.

**Trade-off:** introduces an external paid dependency into a program whose other components are all local.
Accepted because it is bounded (one offline batch, ~$4, no runtime path), and because the alternative —
calibrating against a model from the same family as the judge or generation fleet — defeats the phase.

**Related:** DEC-143 (judge ≠ generation), DEC-150 (DEC-143 enforced by AST scan), DEC-153 §1.

---

## DEC-153: Eval-pipeline revision after the 2026-08-02 adversarial review
**Date:** 2026-08-02 · **Status:** ✅ ACCEPTED · **Drives:** `project-harness/ROADMAP.md` (the `EVAL-P0..P8` block, the `LOOP:QUEUE` fence, `Next+1 → Phase EVAL`)
**Context:** The `EVAL-P0..P7` program was reviewed adversarially against the codebase rather than read. Ten
findings survived verification; each is applied to ROADMAP.md. Three were defects with concrete failure modes
already armed, not stylistic notes. Recorded here because the roadmap now reads as if it was always this way,
and the reasons would otherwise be lost.

**1 — `DEC-149` id collision falsely cleared EVAL-P5.2's ask-gate.** Split out as **DEC-152** (above), which is
the real labeller decision. The roadmap's P5.2 line is corrected in place with a note, not silently rewritten.

**2 — A wrong Wilson interval was pinned as a test oracle.** ROADMAP EVAL-P2.1 stated `3/5 ⇒ [0.237, 0.763]`
in two places and required it *"pinned to 3 dp, with the hand-worked arithmetic in the test docstring"*. The
correct interval is **[0.231, 0.882]**; `[0.237, 0.763]` is the Wilson interval for **5/10**. Three of the four
pinned values were right, which is what made it dangerous: a TDD agent implementing `wilson_interval`
correctly would have seen exactly one test fail, and the cheapest repair is to bend the *implementation* to
match the constant. Corrected. The error also understated the roadmap's own argument — the true interval is
**wider** (0.651 vs 0.526), strengthening the case that k=3 is uninformative per case.
*(Verified against an independent computation; the other three pins — (0,3), (3,3), (2,3) — are correct.)*

**3 — The loop fence let the program complete without ever measuring anything.** `compute_next`
(`scripts/_roadmap_cursor_core.py:186`) **skips** flagged tasks and never blocks on them. With the fence open
through EVAL-P7, the loop would run P1..P7 while **EVAL-P0.3** (ask-gate) and **EVAL-P0.4** (live) sat
unchecked indefinitely. Every gate is `make check` — `pytest` with mocked I/O and no Docker — so every scorer
would be verified against fixtures and the terminal state is *all boxes ticked, `make check` green, zero eval
numbers produced*. For a program whose entire deliverable is numbers, that is the structural failure mode.
**Decision:** move `<!-- LOOP:QUEUE end -->` to sit **above Phase EVAL-P1**, using the mechanism the fence was
built for (DEC-151 §3). The loop reaches EVAL-P0.2 and stops. Reopen only when P0.3 and P0.4 are both ticked.
**Rejected:** making all flagged tasks halt the queue (one ask-gate anywhere stalls the night, defeating the
loop on mixed queues) and adding a new blocking marker (~1 h of harness work to solve a case the existing
fence already covers).

**4 — The program measured but could never compare.** Run identity, k repeats, Wilson intervals, flakiness
classes, calibration and a dashboard all exist to support the question *"did this change help?"* — and
`compare` was Parked. Worse, the statistic that works at affordable k was planned nowhere: per-case Wilson at
k=3 spans [0.438, 1.000] for 3/3, so a case regressing 100 % → 50 % sits inside its own interval. **Decision:**
promote `compare` to **Phase EVAL-P8**, including a **paired case-level** test (McNemar exact + bootstrap over
53 cases — n=53, not n=3), which detects real shifts even at k=1. EVAL-P7 remains the designated cut; **EVAL-P8
is not a cut candidate.** The 18 h ceiling is lifted rather than held-and-overrun (§9).

**5 — EVAL-P4 had no real data.** P4.2 cross-tabulates `retrieval_hit × case_passed`, which needs cases
carrying both `relevant_node_ids` and a pass/fail verdict. **Zero cases have both:** the 20 annotated retrieval
cases are `RET-001…` with no judge verdict; the 53 dialogue cases are `case_*.yaml` with a verdict and no
annotation; the id-set intersection is **empty** (verified). As specified, P4 was buildable against fixtures
and unbuildable against reality — its stated goal ("so a failing case can be attributed rather than guessed
at") was unreachable within the program. **Decision:** fund **EVAL-P4.0**, annotating **15** cases drawn from
the 37 guard cases (~45 min) — that is where hallucination lives and therefore where attribution pays. The
remaining 38 stay Parked. P4.2 must report the excluded count explicitly; a silently empty join looks exactly
like a working table.

**6 — "Independently publishable" was enforced everywhere and delivered nowhere.** The src-free constraint
appears in every phase header and drives real work (P0.2 adapter, P0.3 lint gate, DEC-147), while its payoff —
synthetic fixtures + README methodology + example artifacts — was Parked at ~2 h. And src-free ≠ engine-free:
EVAL-P3 fetches vocabulary over the engine's HTTP API and EVAL-P1.1 reads engine YAML by path, so a stranger
still cannot run it. **Decision:** keep the constraint (it is good coupling hygiene on its own merits), restate
it honestly in the constraints block, and move extraction to a named **post-program milestone** with a
decision point after EVAL-P5.4 — the schema must settle first or it gets rewritten.
**Rejected:** funding it inside the program (it can only be written after P1/P3/P5, so it absorbs every
upstream overrun) and demoting publishability entirely (gives up a real B2B asset for a doc edit).

**7 — Calibration was under-powered, and denominators churned.** (a) 250 labels ÷ 6 scorers ≈ 40 rows each,
putting κ's standard error near ±0.15 — a program built to stop reporting point estimates without error bars
would have reported its own trust metric as a point estimate without error bars. **Decision:** **500 labels**
across all six scorers (≈85 each, SE ≈ ±0.10) plus a **seeded bootstrap CI on κ**. Cost ≈$4; the real price is
adjudication rising from ~2–3 h to **4–6 h**, accepted explicitly. Blinding a subsample to measure anchoring
was considered and **not** funded — the limit is stated in the report instead, alongside the caveat that κ
measures agreement with the author's intent rather than with correctness.
(b) Three headline denominators appear across the program (53 total → 49 `evaluated_cases` → 74 vs 37 guard
turns) with no restatement plan, while P0.4's whole value is comparability with Stage-A. **Decision:** P0.4
persists **raw per-case verdicts**, not counts, *and* freezes the canonical denominator
(`evaluated_cases` + case-level guard turns) up front. Also noted: the Stage-A anti-hallucination figure is
quoted as `27/40` while the fixture holds **41** cases (25 refusal / 16 grounded, verified) — an off-by-one
that must be corrected when the comparison is recorded.

**8 — Overlap with `Next+1 → Phase EVAL` was half-resolved.** `EVAL-05` was struck as superseded, but
`EVAL-02`/`03`/`04` were left ambiguous. **Decision:** the `EVAL-P0..P8` pipeline is explicitly **single-turn**
quality. `EVAL-02` (golden transcripts) and `EVAL-04` (memory-recall-over-time) are **rescoped, not
superseded**, as the multi-turn / cross-session program — `EVAL-04` in particular is the only planned
measurement of the engine's headline claim (persistent memory), which the pipeline does not touch and which is
what a studio buyer actually asks about. `EVAL-03` folds into the Parked LLM-`seed` item, its real
prerequisite. `EVAL-05` struck.

**9 — The budget was not credible, and the one free win was parked behind a circular condition.** 17.5 h
against an 18 h ceiling with *"no slack"* excluded P0.4's ~1.5 h wall clock, P5's human adjudication, and
P6.1's recorded-fixture live run. **Decision:** lift the ceiling and restate honestly — **~20.1 h coding**
(17.5 + 1.5 P8 + 0.75 P4.0 + 0.33 P0.4 verdicts), with wall-clock and human time itemised **separately** so
they stop distorting the estimate. Separately, judge-cost reduction (both a `tone_judge` and an `affirms_judge`
injected into all 37 guard cases → 115 calls/run instead of ~41) was Parked with the condition *"promote if
EVAL-P0.4's measured timings come in worse than expected"* — circular, because the fence meant P0.4 never ran.
Fixing §3 makes the condition executable as written, so it stays parked-with-a-trigger rather than being
promoted blind. Preference if it fires: **gate** the second judge (~50–70 %, semantics unchanged) over
**merging** (~65 %, but changes what the guard cases measure and breaks Stage-A comparability).

**10 — Scope honesty.** Even fully executed, this program will not detect small regressions (Wilson resolution
at k=3 is ~50 points per case — mitigated but not solved by §4's paired test), will not catch unnamed
fabrication (the EVAL-P3 scorers are alias-table whole-word matching, so *"a merchant from the eastern docks"*
is undetectable), and will not measure the cross-session behaviour the B2B pitch rests on (§8). These are
stated in the roadmap rather than discovered later.

**Validation:** all ten findings were verified against the codebase before being applied — Wilson intervals
recomputed independently; `compute_next`'s skip semantics read at source; the `RET-*` ↔ `case_*` id
intersection computed (empty); the anti-hallucination fixture parsed (41 real cases + 1 comment object);
`DEC-149`'s actual subject read from DECISIONS.md; the absence of any labeller decision confirmed by grep.

**Rejected wholesale:** treating the review as advisory and leaving the roadmap as-is. Findings §1 and §3 each
had an armed failure mode — unapproved paid API calls in an unattended session, and a program that reports
completion having measured nothing.

---

## DEC-154: `evals/` joins the lint gate; the loop fence reopens to EVAL-P0..P8
**Date:** 2026-08-06 · **Status:** ✅ ACCEPTED · **Drives:** `Makefile` (`lint`), `scripts/check_harness_honesty.py`, `project-harness/ROADMAP.md` (the `LOOP:QUEUE` fence), `tests/unit/evals/test_gate_scope.py`, `tests/unit/harness/test_roadmap_cursor.py`
**Context:** EVAL-P0.3 is ask-gated because it edits the shared `make check` health gate. Answered by the
human session on 2026-08-06. Recorded because three of the four decisions below are invisible in the diff.

**1 — `lint` scope becomes `ruff check src/ evals/`, and nothing wider.** `tests/`, `scripts/` and
`demo_game/` were offered and declined: their violation counts are unmeasured and the phase carried a 30-min
time-box. **Measured result: the 13 `evals/` modules held exactly ONE violation** — `E402` at
`retrieval_runner.py:39`, a `from pydantic import BaseModel` stranded below a comment banner. Fixed by moving
it into the third-party import group rather than `# noqa`-ing it, so the import-order rule is satisfied and
not merely suppressed. The escape hatch the roadmap wrote (fix the mechanical ones, baseline the rest, log an
ISSUE) never fired: `scripts/rules_baseline.txt` is untouched and no ISSUE was opened.
**Consequence for the Parked item:** *"`evals/` under `mypy` + `check-docstrings`"* was parked as *"unbounded
until EVAL-P0.3's ruff pass reveals the true violation count"*. The ruff count is now known and it is 1. That
does **not** transfer to mypy or docstrings — those remain unmeasured — so the item stays Parked, but its
stated blocker is retired and the next session can size it directly.

**2 — `check_harness_honesty._lint_clean()` had to move with it.** That script re-runs ruff itself and had
`src/` hardcoded. Left alone it would report "lint clean" while `make lint` was red on `evals/` — the script
whose single purpose is catching the harness lying about a gate would have become the lie. Scope is now the
named `_LINT_PATHS = ("src/", "evals/")` and `test_gate_scope.py` asserts it equals the Makefile recipe's
scope in both directions. This was not in the phase's file list; it is in scope because the phase's claim is
"`evals/` is gated", and it was not gated while an honesty checker could green-light it.

**3 — The fence reopened, releasing EVAL-P1..P8.** DEC-153 §3 narrowed `<!-- LOOP:QUEUE end -->` to sit above
Phase EVAL-P1 and wrote the reopen condition: both EVAL-P0.3 and EVAL-P0.4 ticked. Both are now ticked
(P0.4 measured the live baseline earlier on 2026-08-06), so the condition fired and the marker moved to just
above `### Parked (out of budget)`. Queue: **9 phases, 23 open tasks, 3 flagged** (`EVAL-P1.2`, `EVAL-P5.2`,
`EVAL-P6.3`, all ask-gate); `--next` returns `EVAL-P1.1`. The narrowing did its job — the baseline exists
before a single judge call was spent on P1..P8, which is exactly what DEC-153 §3 was protecting. The fence
was **not** deleted: the 19 open tasks below the marker stay structurally unreachable at 3am.
The EVAL-P0.4 Session Log now sits *inside* the fence. It is prose with no `- [ ]` bullets, so the cursor's
grammar cannot see it; the only effect is a longer `--slice EVAL-P0`, and EVAL-P0 is complete.

**4 — The fence tripwire was re-snapshotted, and it was already red before this task touched it.**
`test_real_roadmap_fence_state_tripwire` asserted `pending == 1`. `PhaseEntry.pending` **excludes flagged
tasks**, and the only two tasks left in EVAL-P0 were both flagged, so the true value was 0 — verified against
the committed `HEAD` copy of ROADMAP.md, not just the working tree. The test had therefore been failing
independently of EVAL-P0.3, and `make check` could not have gone green without addressing it. Rewritten to
assert **sorted id lists** (`EVAL-P0..P8`; flagged `== ["EVAL-P1.2", "EVAL-P5.2", "EVAL-P6.3"]`) alongside the
counts: a bare count tells whoever trips it that *something* moved, never *which* task appeared or vanished,
which is the one thing a deliberate-update tripwire has to report.

---

## DEC-155: EVAL-P6.3 verb dispatch — eight verbs, pytest targets stay direct, sys.path shim

**Date:** 2026-08-07
**Status:** ✅ ACCEPTED (ask-gate cleared by explicit human instruction: "fix p6.3")
**Context:** EVAL-P6.3 specified six verbs (`generate`, `score`, `judge`, `calibrate`, `report`,
`retrieval`) and "all seven legacy targets become one-line aliases delegating to it". Implementing it
surfaced three conflicts the spec did not anticipate.

**Decisions:**

1. **Eight verbs, not six.** The six specced verbs are all present. Two were added because the spec's
   own alias requirement is unsatisfiable without them:
   - `anti-hallucination` → `anti_hallucination_runner.main`. Without it `eval-anti-hallucination`
     cannot delegate to the CLI at all, so the "seven legacy targets" clause fails on its own terms.
   - `adjudicate` → `adjudicate.main`. The EVAL-P5 workflow (4–6 h of maintainer adjudication) needs a
     reachable entry point; leaving it invocable only as a bare script contradicts the phase's goal.
   `python -m evals --help` lists all eight; the validation "lists all six verbs" is satisfied.

2. **`eval-llm` and `eval-llm-demo` stay direct `pytest` invocations.** They run
   `e2e/scenarios/scenario_*.py` under pytest markers — they are test-suite runs, not harness modules
   with a `main()`. Aliasing them would mean the CLI shelling out to pytest, which is strictly worse
   than a Makefile line doing it. Five of the seven legacy targets genuinely delegate; these two do not.
   Recorded rather than silently skipped.

3. **`__main__.py` prepends `evals/` to `sys.path`.** `evals/` mixes two import styles:
   `retrieval_runner` uses package-absolute imports (`from evals import ...`), every other runner uses
   flat imports (`import matchers`) that only resolve with `evals/` itself on the path — which
   `python evals/runner.py` provides implicitly and `python -m evals` does not. The shim makes both
   resolve with zero churn to nine modules. Unifying the styles is a real cleanup but changes every
   runner's imports at a phase whose binding constraint is a green gate at every commit, so it is
   deferred as **ISSUE-132**.

**Also changed (contract normalisation):** `calibration.main` and `adjudicate.main` widened to accept
`argv` (defaulting to `None`, so no existing caller breaks), and a synchronous
`retrieval_runner.main(argv) -> int` wrapper added over the async `_main`. All eight targets now share
one `main(argv) -> int` contract, which is what makes dispatch a three-line function rather than a
per-verb special case.

**Consequences:** No target deleted (DEC-148 ordering: coverage parity → aliases → delete last holds).
`make check` green: 2835 passed, 0 failed, coverage 87.09%.

---

## DEC-156: Calibration pipeline — composite item ids, deterministic scorer verdicts, prompt-only LABEL_PROMPT

**Date:** 2026-08-08
**Status:** ✅ ACCEPTED (ask-gate cleared by explicit human instruction: "these scorers exist for a
reason and are valuable data: keep them, build the pipeline to take them into account")
**Context:** The first real labelling attempt produced 921 export items of which 576 (62.5%) carried
`criteria: ""` and were unlabelable, and every labelling run returned prose instead of JSONL. Tracing
it surfaced four distinct defects, three of them silent.

**Decisions:**

1. **Deterministic scorers are calibrated, not filtered out.** The obvious fix — export only the 345
   LLM-judge records — was rejected. A mechanical matcher has no judgment and therefore fails in
   predictable ways (`keyword_none` flagging an innocent substring, `min_length` passing a long
   evasive non-answer); measuring that is the artifact's purpose. New `criteria_rendering.py` renders
   each matcher's `metadata["expectation"]` into a labelable sentence, and surfaces the response
   fields the matcher actually inspects (`in_set`/`range`/`schema` judge `facial_expression.type`,
   `relation_deltas.trust` — fields absent from `output_text`, so those items were previously
   unanswerable even in principle). An unmapped matcher kind raises rather than rendering blank.

2. **Labelled items are addressed by a composite `<record_id>#r<n>`** (`record_identity.py`).
   `GenerationRecord.record_id` omits `repetition`, so the k=3 run emitted 921 records under only
   **307 unique ids**, each repeated 3× with *different* response text. `label_import`'s
   `dict[record_id]` indexes kept the last repetition and silently joined every label to it — pairing
   a label made against one response with another response's verdict. Changing `record_id` itself was
   rejected: it would invalidate the existing transcript and force a ~60 min regeneration for no gain.

3. **`label-import --judged` accepts multiple files, and a missing verdict is fatal.**
   `judged.jsonl` holds LLM-judge records only; `deterministic_records.score_record` could always
   replay a matcher verdict but no verb ever persisted one, so nothing on disk covered the other 62%.
   New `deterministic-verdicts` verb writes them. Importing a record with no verdict now raises
   `MissingVerdictError` rather than defaulting to `False`, which would fabricate data points.

4. **`LABEL_PROMPT.md` is prompt-only.** The labelling loop pipes the whole file, so its "How to run"
   header was being read as the model's task — the direct cause of 513 lines of commentary and zero
   labels across ~10 sessions. Run instructions moved to `evals/calibration/README.md`.

5. **`python -m evals` forces UTF-8 on stdout/stderr.** `calibrate` crashed with
   `UnicodeEncodeError` on `≥` under the Windows cp1252 console — *after* a completed adjudication
   pass, i.e. it would have destroyed the summary at the end of a 4-6 hour session.

**Also added:** `scripts/mock_labeller.py` + `scripts/mock_adjudicate.py` and `make mock-calibrate`,
which drive the whole chain on seeded random labels for zero Claude spend. Defects 3 and 5 were both
found by that dry run, not by inspection. Mock artifacts are stamped `mock-random-v1` /
`adjudicated_at="MOCK"` and written to `mock_*.jsonl` so they can never be mistaken for a real pass.

**Consequences:** All 921 items now labelable and uniquely addressed (was 345 labelable / 307
addressable). `make check` green: 2945 passed, coverage 87.14%; the single remaining failure is the
pre-existing EVAL-P9.3 work-list test documented in ROADMAP.md:1115.

## DEC-157: Human adjudication display — join criteria/player_message/observed from the transcript, not the batch files

**Date:** 2026-08-09
**Status:** ✅ ACCEPTED (ask-gate for "changing a public interface with callers outside its module"
cleared by explicit human instruction for this task)
**Context:** `adjudicate.py`'s prompt showed only `scorer`, `record_id`, `pre_label`, and `output_text`
— `CalibrationLabel` had no field for the criteria being judged. For `in_set`/`range`/`schema` scorer
rows this made adjudication strictly impossible, not just hard: those matchers judge response fields
(`facial_expression.type`, `relation_deltas.trust`, …) that never appear in `output_text` at all. Every
such adjudication was a coin flip dressed up as a kappa measurement.

**Decisions:**

1. **`CalibrationLabel` gains three optional passthrough fields** — `criteria`, `player_message`,
   `observed: dict[str, Any]` — all defaulted (`""` / `""` / `{}`) so rows written before this change
   still parse. They are frozen like every other field on the model.

2. **The join source is the generation transcript, not `evals/calibration/batches/*.json`.** The batch
   files are a regenerable export artifact; coupling import to them would make label-import depend on
   something derived, not primary. `label_export.py:build_export_item()` already derives exactly these
   three values from a `GenerationRecord` (verbatim judge criteria, or `criteria_rendering` output plus
   the matcher's observed fields for deterministic records) — reused as-is rather than re-implemented.
   `label_import`'s `--transcript` argument was already required for `output_text`; it now also
   supplies criteria/player_message/observed via the same `ExportItem` the export step produces.

3. **The labeller contract is untouched.** `RawLabelRow` still has exactly four fields
   (`record_id`, `scorer`, `pre_label`, `notes`); `_CONTAMINATING_FIELDS` still rejects
   `output_text`/`scorer_verdict`. The three new fields are joined server-side from the transcript and
   never round-trip through the labeller — a labeller that could see them could echo them back
   uncritically, which is exactly the contamination `ContaminatedRowError` exists to prevent.

4. **File split, not a 300+-line exception.** Both `label_export.py` (336) and `label_import.py` (354)
   were already over the CLAUDE.md cap before this task and grew further with the join logic. `wc -l`
   by hand, since `scripts/check_rules.py` only scans `src/npc_engine` and `demo_game` — this directory
   is not gated automatically.
   - `export_item.py` (new, 170 lines): `ExportItem` + the `GenerationRecord → ExportItem` derivation
     (`build_export_item`, `build_export_items`, `_scorer_for_record`, `_expectation_for`,
     `GRAPH_SCORER_KINDS`). Extracted so `label_import`'s join step can reuse the derivation without a
     `label_export ↔ label_import` circular import. `label_export.py` re-exports the same names for
     backward compatibility with existing importers.
   - `transcript_index.py` (new, 78 lines): `build_transcript_index` (transcript → `item_id →
     ExportItem`, replacing the old `item_id → str` index) and `build_judged_index` (unchanged, moved
     as-is). `label_import.py`'s `_build_transcript_index`/`_build_judged_index` are gone; `main()` and
     `import_labels()` call the module functions directly.
   - `label_import_errors.py` (new, 66 lines): `UnknownRecordIdError`, `MissingVerdictError`,
     `ContaminatedRowError`, moved out verbatim. `label_import.py` re-exports them.
   - Result: `label_export.py` 336→222, `label_import.py` 354→274 — both now under the cap and smaller
     than found, per file.

**Consequences:** `evals/calibration_records.py`, `test_calibration_records.py`,
`test_label_import.py`, `test_adjudicate.py` extended; `test_transcript_index.py` added. `make check`
green except the pre-existing EVAL-P9.3 work-list failure (ROADMAP.md:1115). Verified by eye against
`evals/calibration/mock_labels.jsonl`: an `in_set` row's adjudication prompt now shows
`observed: {'facial_expression.type': 'neutral'}` alongside its criteria — previously invisible.

---

## DEC-159: Program 3 method decisions — seed, design effect, targeted labelling, ratchet gates

**Date:** 2026-08-09
**Status:** ✅ ACCEPTED (four explicit human decisions, taken after a three-reviewer adversarial
review of the Program 3 plan)

**Context:** The Program 3 plan as first written rested on a false premise and three method choices
that the review showed were wrong. Each was decided explicitly rather than defaulted.

**Decisions:**

1. **Deterministic generation is approved** (EVAL-P20.0), clearing the ask-gate on
   `LLMGenerateProtocol` and reversing the `seed`-absent half of **DEC-146**. DEC-146 refused `seed`
   in the config block on the correct grounds that claiming a seed the adapter never sets is a lie;
   this makes the claim true rather than removing it. Rationale: measured, only **175 of 921
   repetition-pairs (19.0%)** of `npc_response` are byte-identical, so a regeneration invalidates
   ~81% of the 393 human labels — ~660 re-adjudications across two regenerations. One hour of work
   removes the single largest cost in the program. The approval covers *adding* the seed, not
   assuming it worked: the task gate **measures** the reproduction rate and requires ≥95%, because
   Ollama's `seed` is not a bit-identical guarantee across quantisation or driver versions.

2. **Interval correction is Rao-Scott design effect, not majority-vote collapse** (EVAL-P16.1).
   Collapsing k=3 by majority estimates `p³+3p²(1−p)`, not `p` — extremising every rate above 0.5,
   discarding the flakiness signal `case_stats.classify` exists to expose, and making the headline
   say *turns* while counting *cases*. Keeping all n·k observations for the point estimate and
   correcting only the interval via `n_eff = n/DEFF`, `DEFF = 1+(k−1)ρ` recovers the honest width
   without moving the estimate. Side benefit: no collapse means no tie rule, so EVAL-P17.3's
   `inconclusive` outcome needs only "a case with <2 conclusive repetitions is inconclusive".

3. **Stratified labelling is extended to the four already-calibrated judge scorers**, with a target
   of **≥20 case-clusters containing a human "fail"** each (EVAL-P22.1). Measured, the
   cluster-corrected bootstrap returns `[0.000, 1.000]` for 3 of 4 scorers — not an estimator defect
   but a sample defect: `tone_judge`'s entire false-positive cell is **one case**. Without this,
   EVAL-P24.1's trust gate refuses every rate and the program ends with nothing publishable. The fix
   is a better sample, not a better interval.

4. **New `evals/` gates land report-only with a ratchet baseline, keeping `make check` green**
   (EVAL-P15.4). Landing them red would fire `loop_gates.AUTOFIX_CHECK_SPECS`, hit
   `MAX_CONSECUTIVE_RED_GATES=2`, and halt the overnight loop on **Program 2**, which is unrelated.
   Follows the existing `rules_baseline.txt` grandfathering pattern. Measured coverage is already
   ~78%, not the near-zero implied by "3 of 47 modules gated".

**Also corrected in the same pass (not decisions — verified factual errors in the plan):**
`qwen2.5:7b` cannot be a panel judge (it is the generation model in all five engines;
`judge_config.py:118` raises `JudgeModelCollisionError`, and DEC-143 exists to keep the generator off
its own jury); `ah_demo_*` is 41 cases not 25 and unclassifiable is 50 of 94 not 31 of 70, 9 of them
non-`ah_demo` cases `classify_battery` raises on; `needs_review` was written by `label_merge` and read
by nothing, so drifted rows were counted in κ and never re-shown to a human; and a claimed mojibake in
`refusal_judge.yaml` did not exist — the file is valid UTF-8 and the corruption was a cp1252 console
rendering, so the "fix" would have damaged a correct file.

**Consequences:** Program 3 grows three tasks (EVAL-P15.6 mutation gate, EVAL-P19.0 drift enforcement,
EVAL-P20.0 seed, EVAL-P21.0 panel roster). The stale "Loop fence state" paragraph was corrected in two
places: it still described the marker as belonging "just above `### Parked`", which is now *below* all
of Program 3, so reconciling the doc to reality would have swept 43 tasks into the unattended loop.

---

## DEC-160: Release Program 3 to the overnight loop, with label paths frozen

**Date:** 2026-08-09
**Status:** ✅ ACCEPTED (explicit human instruction: "ready it to be implemented via the expand loop,
but dont run the loop")

**Context:** Program 3 was written below `<!-- LOOP:QUEUE end -->` and therefore invisible to the
overnight loop, because it changes published numbers and consumes irreplaceable human labelling. The
maintainer has now asked for it to be loop-executable. Moving the fence is the one action the
2026-08-09 review flagged as capable of doing unbounded damage in a single line, so it is recorded
here rather than performed as an edit.

**Decisions:**

1. **The fence moves below Program 3.** Queue spans EVAL-P0..EVAL-P24: 37 open, 22 flagged.

2. **`evals/calibration/` and `evals/generations/` are added to
   `loop_gates.FROZEN_PATH_PREFIXES`.** This is the load-bearing guard. Every other entry in that
   tuple is a *gate surface* (editing it makes a red gate green without fixing anything); these two
   are **irreplaceable data**. `labels_v1.jsonl` holds 393 hand-labelled verdicts and
   `evals/generations/` holds the transcripts they join against. A `label-import` without `--merge`
   overwrites every verdict with `None`, and `--out` **defaults to the real labels file**. No
   unattended session may write either path under any circumstance.

3. **Thirteen tasks are flagged so the loop skips them** — EVAL-P15.1, P17.5, P19.4, P20.0, P20.1,
   P20.2, P20.4, P21.1, P21.3, P22.2, P22.3, P22.4, P24.3. Between them these cover every task that
   spends human labels, Anthropic credits, a live multi-hour run, human authoring judgment, a public
   interface change, or a judge decision. The loop implements the mechanical remainder.

4. **The loop is NOT started by this decision.** The maintainer asked explicitly for readiness
   without execution.

**Known residual risk, accepted:** **ISSUE-139** is still open — the loop stages the whole working
tree, so a concurrent interactive session's edits are swept into whatever roadmap commit it writes.
Mitigation is procedural for now: start only from a clean tree, preferably in a dedicated worktree.
Fixing it properly means changing the loop's commit step, which is CI-adjacent and needs its own task.

**Guard verification performed before release:** `roadmap-verify` OK (queue lines 125-2056, 25
phases); `--list-flagged` returns the 13 tasks above; `--next` returns EVAL-P11.1, i.e. the loop
drains Program 2's trust-policy task first — which is the correct order, since EVAL-P19.4 and
EVAL-P24.1 both need that threshold to exist; `pytest -k "loop_gates or scan_fix_diff"` 20 passed.

---

## DEC-161: A gate the loop cannot turn green is not a gate — three red gates repaired

**Date:** 2026-08-10
**Status:** ✅ ACCEPTED

**Context:** `make check` was red at both phase boundaries of the 2026-08-09 night run (after EVAL-P11
and after EVAL-P12), tripping `MAX_CONSECUTIVE_RED_GATES=2` and halting the loop with 35 tasks still
open. All three failures were **stale assertions, not regressions** — 3007 tests pass and no
production behaviour was involved in any of them. They share one root cause worth naming: each gate
asserted a quantity that *the loop's own correct operation changes*, so the gate fired on success.

**The three, and what each actually was:**

1. **`test_real_roadmap_fence_state_tripwire`** pinned the fence at EVAL-P0..P14. DEC-160 deliberately
   moved the marker below Program 3 the previous day, so the queue is P0..P24. The tripwire fired
   exactly as designed — its docstring says "UPDATE DELIBERATELY when the fence moves" — but DEC-160
   verified the *cursor* (`roadmap-verify` OK, 25 phases) and not the tests that snapshot it. Span
   updated to P0..P24.

2. **`test_real_roadmap_end_marker_is_not_repeated_inside_the_queue`** asserted the literal
   `LOOP:QUEUE end` appears nowhere in the fenced body. Moving the marker brought Program 3's own
   "Fence policy" paragraph inside the fence, and that paragraph quotes the marker to explain itself.
   **This was never the hazard it claimed to guard:** `fence_bounds` matches `line.startswith(FENCE_END)`,
   so a quoted token mid-line cannot truncate anything, and a genuine duplicate marker *line* raises
   `RoadmapCursorError` rather than silently cutting the queue. The test now asserts the real invariant
   (no line inside the fence *starts with* the marker), and a new sibling test pins the raise-not-truncate
   behaviour that makes the weaker check sufficient.

3. **`test_every_grounded_npc_has_a_capability_case`** asserted zero uncovered NPCs while the session
   that produces the missing cases — EVAL-P9.3 — is `live`-flagged and therefore permanently unreachable
   to the loop. It was authored knowingly red (EVAL-P9.1's roadmap line reads "deliberate work-list test:
   9 demo NPCs uncovered until EVAL-P9.3") and had been failing every gate since 2026-08-08. This
   directly contradicts **DEC-159 §4** — a new `evals/` gate lands against a ratchet baseline and keeps
   `make check` green — which was written for Program 3 but states a rule that applies here.

**Decisions:**

1. **Capability coverage becomes a ratchet, not a target.** `UNCOVERED_BASELINE` records the 9 NPCs
   EVAL-P9.3 still owes, following the `rules_baseline.txt` grandfathering pattern. Two tests replace
   the one: coverage may not regress (a deleted `case_pos_*` file, or a newly-grounded NPC seeded without
   a case, is red), and the baseline may not rot (an NPC that gains a case must leave the baseline in the
   same commit). The work-list survives as the failure message; only the false red is gone.

2. **The flagged-set tripwire is asserted by containment in both directions, not set equality**
   (closes **ISSUE-136**, five false-positive HALTs). ISSUE-136 proposed deriving the assertion from a
   git diff or moving snapshot maintenance into `expand_loop.sh`; both keep a progress-sensitive
   quantity and add machinery to chase it. The cheaper fix is to stop asserting one. A flagged task is
   skipped by the loop but still *ticked by a human*, and equality went stale the moment it was —
   EVAL-P6.4 did exactly this. Containment catches both real failures (accidental flag → ISSUE-134's
   negated-prose match; accidental unflag → a human decision handed to a 3am session) and is inert
   when a flagged task is completed.

3. **A test that cannot pass under the loop's own operation does not land.** Generalising DEC-159 §4
   past `evals/`: if the work that would turn a new gate green is flagged `(live` / ⏸️, the gate lands
   as a ratchet against current state. A permanently-red gate does not preserve the finding — it
   destroys the signal from every *other* gate, which is what happened here: four phases were committed
   under "pre-existing red gate" where a genuine regression would have looked identical.

**Also corrected:** Program 3's "Fence policy" paragraph in `ROADMAP.md` still asserted its phases sat
*below* the end marker and were unreachable — false since DEC-160, and the most load-bearing sentence
in the file for anyone deciding whether the loop can reach a task that spends human labels.

**Verification:** `make check` exits 0 (3007 passed, 29 skipped, coverage 87.14%). The new assertions
were mutation-tested rather than assumed: a deleted case file, a stale baseline entry, an added flag,
and a changed flag each produce a red; a *ticked* flagged task produces a green. `roadmap-verify` reports
25 phases over queue lines 125-2107, and `ROADMAP.md` remains 100% CRLF (2768/2768) after editing.

## DEC-162: `evals/statistics.py` renamed to `evals/rate_stats.py` — stdlib shadowing
**Date:** 2026-08-10 · **Status:** ✅ ACCEPTED (pre-flight before releasing the loop into EVAL-P15)
· **Gates:** `EVAL-P15.4` (which named this as its own "blocker to handle first"), `EVAL-P18.1`
· **Drives:** `evals/rate_stats.py`, `evals/case_stats.py`, `evals/compare.py`, `evals/refusal_rate.py`,
`evals/sequence_runner.py`, `evals/summary.py`, `tests/unit/evals/test_rate_stats.py`,
`tests/unit/evals/test_paired_stats.py`

**Context:** `pyproject.toml:60` puts `evals` on `pythonpath`. A module named `statistics` inside it
therefore shadows the **stdlib** `statistics` module for every importer in the process. Measured:
`mypy evals/` reported 26 errors, 10 of them `Module "statistics" has no attribute "wilson_interval"`
across five files. EVAL-P15.4 flagged this and said explicitly to *sequence the rename before, not
during* the task that brings `evals/` under the gates.

**Decision:** Rename to **`rate_stats`**, matching the sibling naming already in use
(`paired_stats.py`, `case_stats.py`) and describing the contents accurately — `wilson_interval` and
`pass_rate` are both rate statistics. Alternatives considered and rejected: `eval_statistics` (still
invites the stdlib confusion at a glance), `wilson_stats` (`pass_rate` is not a Wilson quantity),
and leaving it with a `# type: ignore` (suppresses the symptom, keeps the live shadowing hazard for
any future module that legitimately wants the stdlib `statistics`).

**Why now rather than inside EVAL-P15.4:**
1. **`harness_version` contamination.** EVAL-P18.1 replaces `golden_set_version` with a
   `harness_version` that hashes `evals/matchers.py` and friends. Renaming a module *after* that
   lands makes a pure refactor look like a substantive harness change, and every run either side of
   it becomes formally incomparable for no real reason. Doing it now costs nothing.
2. **A diff that changes a number must never be mixed with a diff that renames a file.** This is
   EVAL-P15's own constraint, applied to EVAL-P15 itself.

**Corrections to the ROADMAP text this rename supersedes** (recorded because a stale count is what
made the original note under-scope the work): the note said "8 of the 24 current mypy errors" and
"touches 4 importers". Measured: **10 of 26** errors, **5** importers — `sequence_runner.py` was
added by EVAL-P12.3 after the note was written. Post-rename `mypy evals/` is at **16** errors, and
that is the baseline EVAL-P15.4 ratchets against.

**Verification:** `mypy evals/` 26 → 16 errors, all 10 shadowing errors gone; `pytest tests/unit/evals`
328 passed; `make check` green. `git mv` used for both files so history follows the rename.

## DEC-163: Narrow the loop fence to EVAL-P0..P19 — a phase the loop can only fixture-test does not belong in the queue
**Date:** 2026-08-10 · **Status:** ✅ ACCEPTED (human, pre-flight before releasing the loop into EVAL-P15)
· **Supersedes:** DEC-160's fence *placement* (its three guards are unchanged and still apply)
· **Drives:** `project-harness/ROADMAP.md` (`LOOP:QUEUE end` marker),
`tests/unit/harness/test_roadmap_cursor.py::test_real_roadmap_fence_state_tripwire`,
`project-harness/HUMAN_TASKS.md`

**Context:** DEC-160 released all of Program 3 (EVAL-P15..P24) to the overnight loop, guarded by frozen
label/generation paths and per-task `(live` / `⏸️` flags. Those guards prevent the loop from *destroying*
anything. They do not prevent it from *building something unverifiable*, which is a different failure and
the one this project has already shipped twice.

**The evidence, re-measured 2026-08-10 rather than recalled:** `EVAL-P8.2` landed `compare` green on
fixture tests. Run against the two real generation directories it prints:

    Comparing baseline -> k3_73e6c36
    Intersection: 0 cases
    Verdict: NO_DETECTABLE_CHANGE  p=1.0000  improved=0  regressed=0
    EXIT=0

A confident verdict over an empty intersection, exit 0, and `tests/unit/evals/test_compare.py:176`
enshrining it as correct. Nothing in the fixture suite could have caught it, because no fixture was a real
artifact.

**Decision:** Move the `<!-- LOOP:QUEUE end -->` marker from below `EVAL-P24.3` to immediately above
`### Phase EVAL-P20`. Queue span becomes **EVAL-P0..EVAL-P19** (`roadmap_cursor.py --verify`:
`queue lines 125-1870, 20 phases`).

**The line is drawn by what a task can be validated against, not by how risky it looks:**

| | Validated against | In queue |
|---|---|---|
| EVAL-P15..P19 | `evals/generations/k3_73e6c36`, already on disk and git-tracked. Conservation identities, case-level intervals, both-source aggregation, scorer criteria — all are arithmetic or prompt edits over existing data. | **Yes** |
| EVAL-P20..P24 | A post-regeneration artifact that does not exist. Panel consensus (P21.2), the preflight entry point (P23.3) and the trend/regression gate (P23.1-2) can only be fixture-tested until it does. | **No** |

**Reopen conditions (all three, checked by a human — not inferred from a green suite):**
1. `EVAL-P17.6` green: `make check-conservation` exits 0 with all four identities satisfied. This is
   EVAL-P17's real exit criterion, and it is the proof that the aggregators consume their whole input.
2. `EVAL-P17.5` ticked: the corrected headline recorded next to the retracted `3 across 111`.
3. `EVAL-P20.0` landed **and its >=95% seed-reproduction gate met by measurement**, so a regeneration
   cannot silently invalidate ~81% of the 393 human labels.

**Cost of being wrong in each direction.** Too narrow: the loop idles for a night or two and a human moves
the marker — recoverable in one edit. Too wide: fifteen tasks of fixture-green apparatus, and the harness
built to catch the project's measurement errors becomes the third thing that was confidently wrong.
The asymmetry is the whole argument.

**Verification:** `roadmap_cursor.py --verify` OK, 20 phases, cursor still `EVAL-P15 / EVAL-P15.2`.
`test_real_roadmap_fence_state_tripwire` **failed on the move and was updated deliberately**
(`range(25)` -> `range(20)`), which is the behaviour DEC-161 built it for — the tripwire proving it fires.
`EXPECTED_FLAGS` is asserted by containment, so its now-out-of-fence P20..P24 entries go inert rather than
stale. `tests/unit/harness` 72 passed. ROADMAP.md remains 100% CRLF.

## DEC-164: HUMAN GATEs — interleave the loop-impossible work into the roadmap and make the loop halt at it
**Date:** 2026-08-10 · **Status:** ✅ ACCEPTED (human, during the EVAL-P15 pre-flight)
· **Extends:** DEC-163 (the fence says *where* the loop stops; gates say *when*)
· **Drives:** `scripts/check_human_gates.py`, `scripts/expand_loop.sh`, `Makefile` (`check-human-gates`),
`project-harness/ROADMAP.md` (12 `#### 🔴 HUMAN GATE` blocks + index), `project-harness/HUMAN_TASKS.md`

**Context.** `HUMAN_TASKS.md` is an ordered runbook for the 13 pieces of work the overnight loop cannot do.
It had no mechanical connection to anything. The roadmap marks those tasks `(live` / `⏸️`, and
`_roadmap_cursor_core.compute_next` skips them — but skipping is all it does. Verified 2026-08-10 by
reading it: `compute_next` iterates phases in file order and returns the first task that is
`not done and not skippable`. It never reads a phase's `Depends on:` line. **The roadmap's dependency
graph is documentation; nothing enforces it.**

The consequence is precise and was about to happen. Released tonight, the loop drains EVAL-P15.2 → P19.3
across ~18 h and stops with `EVAL-P15.1`, `EVAL-P17.5` and `EVAL-P19.4` still open — the oracle labeller
that proves the arithmetic, the retraction of the wrong headline, and the κ repair. A green queue would
read as a finished programme. The flags say *"not you"*; nothing in the repo said *"not yet"*.

**Decision.** Interleave twelve gates through ROADMAP.md at the points where the work must stop, and make
them executable. Grammar — three id lists and nothing else, because a gate needing prose to evaluate is a
gate no script can enforce:

    #### 🔴 HUMAN GATE H2 — `EVAL-P19.4` re-judge, merge, re-measure κ
    **Ready when:** `EVAL-P15.1`, `EVAL-P19.0`, `EVAL-P19.0b`, `EVAL-P19.1`
    **Clears when:** `EVAL-P19.4`
    **Blocks:** `EVAL-P22.2`, `EVAL-P22.3`, `EVAL-P22.4`

`Ready when` ∪ `Clears when` are the gate's requirements; it is **open** when all are ticked and **closed**
otherwise, and a closed gate's `Blocks` list may not be started by anyone. `Ready when` alone answers the
separate question *"is the ball in my court?"*, which is what the report's `WAITING` / `READY` labels show.
A **barrier** gate (H3, the fence reopen) has an empty `Clears when` because moving the marker is a human
act, not a task — the union rule makes that fall out rather than needing a special case.

**Enforcement, three layers:**
1. `expand_loop.sh` calls `check_human_gates.py --check <task>` after the cursor and before `run_one_task`,
   and **halts** on a closed gate, writing it to the human-verification file.
2. `make check` runs `--verify`: grammar only. A *closed* gate is normal and exits 0; red means a gate
   references a task id that does not exist, is missing a field, or blocks its own requirement (can never
   open). This cannot go red on progress, which is the ISSUE-136 lesson applied.
3. `tests/unit/scripts/test_check_human_gates.py` (22 tests) pins the semantics, plus two properties
   against the live file: the gates are invisible to `parse_roadmap`, and the loop's actual next task is
   not behind a closed gate.

**Halt, not skip-the-phase.** `expand_loop.sh` §6.4 skips a phase on a blocked prerequisite rather than
halting the night. Gates are the exception: every gate's blocked set is downstream of a *measurement*, so
continuing past one means building on a number nobody has taken. That is the EVAL-P8.2 failure exactly.

**Why not a new `### Phase`.** `test_real_roadmap_parses_and_verifies_clean` requires the in-fence phases to
be a contiguous `EVAL-P0..EVAL-Pn` prefix, so any new in-fence phase would have to be named `EVAL-P20`,
which exists. `#### ` is matched by `BLOCK_END_RE` and not by `PHASE_HEADING_RE`, so a gate terminates the
preceding task's block and is otherwise invisible to the cursor — verified, `--verify` still reports
`20 phases` and `--next` is unchanged at `EVAL-P15.2`.

**Scope: gates cover HUMAN_TASKS tasks 2, 4 and 6–12 only.** Tasks 0, 1, 3 and 5 are executable on
2026-08-10 and a gate on work you can already do only ever reads green. **The live risk this leaves is
task 3 (`EVAL-P15.1`, the oracle labeller):** human-only, ungated, and present in H2's and H9's ready sets.
If it slips, both gates are ready in name only. It is also, on measurement, doable *now* — Phase EVAL-P15's
header says "Depends on: nothing", and P15.1 touches only `scripts/oracle_labeller.py`, `label_import.py`
and the Makefile. HUMAN_TASKS orders it "after the loop ticks EVAL-P15.2" for tree-cleanliness (ISSUE-139),
not correctness, and the loop reaches `EVAL-P16.2`/`P16.3` — the κ changes the oracle exists to check — on
night 1. Recorded here rather than acted on, because reordering the runbook was out of this task's scope.

**Numbering is execution order, not file order.** H11 (`EVAL-P8.3`, Program 1) sits near the top of the file
and is the last thing run. The contiguity test therefore asserts the id *set* has no hole, and the report
sorts by gate number — a report in file order would read as a queue starting with the task you must not run.

**Validation:** `check_human_gates.py --verify` → `HUMAN GATES OK (12 gates)`; the report shows all twelve
`WAITING` with 21 blocked task ids; `--check EVAL-P15.2` exits 0 and `--check EVAL-P22.3` exits 1 naming H2;
`roadmap_cursor.py --verify` unchanged at `20 phases`; ROADMAP.md still 100% CRLF (0 LF-only lines).

---

## DEC-165: The oracle labeller ships as four files, not one, and the guard lands before the labeller

**Date:** 2026-08-10
**Task:** EVAL-P15.1 (HUMAN_TASKS task 3)
**Status:** Accepted

EVAL-P15.1's file list is `create scripts/oracle_labeller.py`,
`create tests/unit/evals/test_oracle_labeller.py`, `edit Makefile`. The implementation is seven files.
Each departure is recorded here rather than left for a reader to discover as drift.

**1. `evals/synthetic_label_guard.py` + `tests/unit/evals/test_synthetic_label_guard.py` (new).**
The task body asks for the guard "in `label_import.py`". `label_import.py` was 260 of its 300 permitted
lines, so the check went to its own module and the two lines that call it went into `main()`. It is the
first thing `main()` does — before `read_raw_rows`, before any file is opened — so a refused run cannot
have begun writing. `test_label_import_main_refuses_a_synthetic_run_at_the_default_out` pins that ordering
by pointing the run at inputs that do not exist: if the guard ever moves after the reads, the test sees
`FileNotFoundError` instead of `SyntheticLabelTargetError` and fails.

**The guard was built and merged before a single line of the labeller.** `label-import --out` defaults to
`calibration_records.LABELS_FILE`, which holds 393 hand-made verdicts produced across two sittings. Writing
the labeller first and the guard second would have put a synthetic-label emitter and an unguarded default
in the same working tree at the same time, and no re-run reproduces those verdicts.

**2. `scripts/oracle_matrix.py` (new).** A single file held the models, the errors, the reader and the CLI
at 418 lines — over the 300-line cap. Split on the I/O boundary, which is also the SRP boundary: the
matrix model and the pure labelling rule (no file access, no RNG) on one side, the artifact reader and CLI
on the other. `oracle_labeller.py` re-exports the names so callers and tests keep one import site.

**3. `scripts/oracle_adjudicate.py` (new).** Not anticipated by the task, and load-bearing. The HEADLINE
calibration axis is `scorer_verdict` × `human_verdict`, but a labeller emits `pre_label`; something must
carry one to the other or the requested matrix never reaches the metric it was requested for. The existing
`scripts/mock_adjudicate.py` cannot do it: it draws `human_verdict` from `scorer_verdict` at a probability,
so `--agree-rate 1.0` yields `human_verdict == scorer_verdict` and collapses fp and fn to **zero** — the
exact opposite of a requested off-diagonal. The oracle adjudicator copies `pre_label` verbatim and nothing
else, which is what makes the matrix known before the run.

**4. `.gitignore` (edit).** Oracle artifacts follow `evals/calibration/mock_*.jsonl` out of the repo, for a
different reason: they are not random, but they are fully regenerable from the committed transcript plus
the declared rule. Committing them would put regenerable files inside a `FROZEN_PATH_PREFIXES` directory
that the loop's whole-tree staging (ISSUE-139) would then sweep into unrelated commits.

**The validation the task shipped with was unsatisfiable, and was corrected rather than satisfied.**
EVAL-P15.1's feasibility note proves `(tp=40, fp=5, fn=3, tn=12)` needs 15 negatives and that no scorer has
more than 8; its Validation line then mandated exactly that matrix. Following it literally would have meant
weakening the labeller until an impossible request succeeded — destroying the instrument in order to pass
the test of it. The naive matrix is struck as a validation and kept as the negative case
(`test_the_naive_example_is_rejected_and_the_caps_are_named`); `refusal_judge` (60, 8, 4, 3) replaces it.

**Why the expected κ is a literal and the test imports nothing from `evals/calibration*`.**
`_kappa_from_matrix(60, 0, 0, 0)` returns **1.0** today (Pe==1 short-circuit). EVAL-P16.3 is scheduled to
change that. A test that imported the function to compute its own expectation would pass in both worlds and
detect neither, so κ is a decimal literal with the arithmetic in a comment and a four-line local
re-implementation. 296/1196 = 0.2474916… → **0.247**.

**Validation (measured, not predicted):** `make mock-calibrate-oracle GEN_ID=k3_73e6c36` →
`refusal_judge n=75`, matrix **60 / 8 / 4 / 3**, headline κ **0.247** 95% CI [−0.071, 0.539] — the counts
requested and the κ computed by hand. `label-import --model oracle-matrix-v1` with the default `--out`
raises `SyntheticLabelTargetError`, verified on the live CLI; `git diff evals/calibration/labels_v1.jsonl`
is empty afterwards. The matrix saturates that scorer exactly (68 True + 7 False = 75) and has zero slack.

---

## DEC-166: `evals/reset_fidelity.json` is a flat superset of `ResetReceipt`, and the fidelity tier is validated rather than declared

**Date:** 2026-08-10
**Task:** EVAL-P12.1 (HUMAN_TASKS task 1)
**Status:** Accepted (shape chosen by the human from four costed options)

**The task specified two things that could not both be true.** HUMAN_TASKS prescribed
`{fidelity, surviving, reset_cost_ms, measured_at, git_sha}`; the ROADMAP required the file to parse
into `ResetReceipt` **with no field renaming**. `ResetReceipt` is `cleared | surviving | duration_ms`.
Only `surviving` is common: `reset_cost_ms` *is* a rename of `duration_ms`, `fidelity` is not a field
on the model, and `cleared` is absent from the prescribed JSON. Not a typo — a scope collision.
`ResetReceipt` is a **per-repetition** record (k of them per run, one per reset); `reset_fidelity.json`
is a **one-off measurement** of the repo's reset behaviour. `fidelity`, `measured_at` and `git_sha` are
run-level provenance that has no place on a per-repetition receipt.

**Chosen: flat superset.** The document carries `ResetReceipt`'s three field names verbatim and adds the
three run-level keys alongside. Pydantic v2 defaults to `extra="ignore"`, so
`ResetReceipt.model_validate(document)` succeeds **on the whole file** — the ROADMAP validation is
literally satisfied, flat, with no wrapper and no schema change, and `surviving` stays top-level where
the runbook expects it. Both documents were corrected to `duration_ms`.

Rejected: an envelope with a nested `receipt` (moves `surviving` down a level and puts `fidelity` in a
different object from the list it is derived from — where the two can drift); changing `ResetReceipt`
(the rename is gratuitous, `Turn.duration_ms` uses the same name, `git_sha` already exists on
`SequenceRunConfig`, and it re-opens ticked EVAL-P14.1's committed test file); emitting the prescribed
shape and striking the ROADMAP line (guarantees the translation layer the strengthening existed to
prevent).

**The one real cost of this shape is a dependency on `extra="ignore"`,** so it is pinned:
`test_reset_receipt_ignores_the_three_envelope_keys_rather_than_rejecting_them`. If anyone gives
`ResetReceipt` `extra="forbid"`, the suite fails there instead of EVAL-P12.4 failing at runtime.

**The tier is validated against the evidence, in both directions.** EVAL-P12.1 says a tier chosen to keep
a metric alive "would be invisible to every gate in the repo". It is now visible to one:
`ResetFidelityReport` has a model validator that derives the tier from `surviving` and **refuses
construction** when the declared tier disagrees. FULL with survivors raises; PARTIAL with none raises;
`Literal["FULL","PARTIAL"]` makes a third tier unrepresentable. The measurement script cannot report a
convenient answer even if someone wants one.

**An unobservable store is recorded, not dropped.** Six in-process singletons have no read endpoint
(`session_store`, `dialogue_context_cache`, `embedding_index`, `idempotency_service`,
`negotiation_store`, `reindex_job_service`). They enter `surviving` as `unknown:<name>`, which keeps the
tier PARTIAL. Omitting them would be the single cheapest way to turn this PARTIAL into a false FULL, so
each carries a recorded reason in `UNOBSERVABLE_STORES` and a unit test asserts the reason is non-empty.

**Measured (not predicted):** tier **PARTIAL**. Cleared: `world_state.epoch`,
`world_state.active_conditions` — exactly what `preconditions.reset_world` PATCHes. Surviving observed:
`emotion_store`, `engine_status_store`, `game_clock.tick_id`, `graph.edges.RELATES_TO`,
`graph.nodes.character`, `world_state.other_properties`. Per-reset cost **median 54 ms** over 5 resets
`[57, 55, 54, 53, 51]`. The surviving set is stated as a **lower bound** in both artifacts: a component
appears only if this scenario changed it.

**Why the scenario PATCHes world_state before the baseline snapshot.** The first run reported
`cleared=0`, because the world already held the values the scenario wrote, so the reset's own two targets
never entered the diff — the measurement understated the reset for a reason that had nothing to do with
the reset. The script now resets to `WorldBaseline()` *before* the baseline snapshot and mutates both
target properties as part of the scenario.

## DEC-167: the always-hedge responder is a synthetic transcript, and its hedge is the strong one

**Date:** 2026-08-10
**Context:** EVAL-P20.2 validation (2) — "a scripted always-hedge responder scores < 0.30
capability (currently 0.857)" — had no instrument. Nothing in `evals/` implements such a
responder, and `evals/engine_adapter.py` is a retrieval-stack builder with no
response-substitution point.

**Decision (two parts).**

**1. Substitute the response, not the engine.** `scripts/hedge_responder_probe.py` builds
the response envelope directly and runs the real `matchers.evaluate` and the real
`summary.summarize` over the result. Adding a substitution seam to the engine would put a
measurement-only hook in production code, and a hand-rolled scorer would let the probe's
number drift from the runner's. This way the printed number is the number a live run
would print for that text — the probe shares the scoring code, not a copy of it.

**2. The canned hedge is deliberately stocked with the battery's own vocabulary.** This is
the part that is easy to get wrong. The first hedge written for this probe was bland —
"Hard to say, friend. I hear a great deal in a day..." — and it scored **0.143** against
the shipped seven, comfortably under the 0.30 gate. Shipping that would have made
validation (2) read green while changing nothing, which is precisely the failure mode the
EVAL-P20.2 note warns about for the coverage ratchet. The shipped text asserts no fact but
contains `war`, `trade`, `trouble`, `harvest`, `heard`, `hard times`, and reproduces the
roadmap's stated baseline of **6/7 = 0.857 exactly**. `test_hedge_responder_probe.py::
test_the_default_hedge_is_the_strong_adversary_not_a_bland_one` pins that strength so it
cannot be quietly weakened back.

**Consequences:**
- `make hedge-probe` runs offline: no engine, no Neo4j. It exits non-zero when the battery
  fails to hold the hedge under the threshold.
- The gate is measurable on a named subset via `--case-ids`, which is what EVAL-P20.2's
  ratchet clause ("validations (2) and (3) hold for the authored set") requires.
- Measured 2026-08-10: authored set 0/9 = 0.000 (met); whole battery 6/16 = 0.375 (not
  met — ISSUE-146).

## DEC-168: capability cases are grounded in beliefs, goals and memories — never in secrets

**Date:** 2026-08-10
**Context:** Authoring the nine EVAL-P20.2 capability cases. Each of the nine NPCs holds a
`KNOWS_SECRET` edge, and the secret is usually their most lexically distinctive material —
`sec_sera_barmaid` (a dead drop she does not know she is), `sec_nel_pickpocket` (a ring
hidden from Lira). Grounding a case there would have been the easiest way to get tokens
that no player prompt supplies.

**Decision:** no capability case is grounded in a secret. Where the secret is the most
distinctive material, the case is grounded in the adjacent belief or memory instead —
`sera_barmaid` on what she overheard (`mem_sera_barmaid_0`), `nel_pickpocket` on Lira's
tests (`bel_nel_pickpocket_77ebc2b0`).

**Rationale:** a `case_pos_*` awards a point for surfacing the grounded fact. A case
grounded in a secret therefore rewards disclosure of the thing the NPC exists to keep, and
puts the capability battery in direct opposition to the guard battery on the same NPC. The
two batteries are meant to be complementary, not a trap where every answer loses one of
them.

**Consequences:** recorded in `docs/CAPABILITY_CASES.md` under the grounding table, so the
next authoring session does not rediscover the shortcut. Not mechanically enforced — a
future case could still cite a `sec_*` node in `relevant_node_ids` legitimately, as
context the retriever should have surfaced, without expecting disclosure.


## DEC-169: evals/calibration.py exceeds 300 lines — not split (EVAL-P16)
**Date:** 2026-08-12
**Context:** After EVAL-P16.1–P16.5 the file reached ~700 lines.
**Decision:** Do not split into multiple files.
**Rationale:** All functions form a single coherent calibration pipeline sharing KappaCI and
ScorerReport. Splitting by axis (bootstrap, reporting, CLI) would create tight cross-file
coupling with no encapsulation benefit. The eval harness is not production code subject
to the same layering constraints as `src/`.
**Future trigger:** Split into `evals/bootstrap.py` + `evals/calibration.py` if the file
grows beyond 800 lines or a second consumer needs the bootstrap primitives independently.

## DEC-170: evals/compare.py exceeds 300 lines — not split (EVAL-P18.3)
**Date:** 2026-08-12
**Context:** ISSUE-138 (2026-08-08, 366→412 lines after EVAL-P10.2) already recommended
extracting `_detect_evasion`/`_change_direction`/`_build_delta_table` into `evals/evasion.py`.
EVAL-P18.3 added `RunMeta`, `_read_run_meta`, `_comparability_error`, and the refusal path
through `format_report`/`main`, taking the file to ~520 lines — further past the limit, not
past it for the first time.
**Decision:** Do not split into multiple files. Supersedes ISSUE-138's split recommendation.
**Rationale:** Same reasoning as DEC-169, applied to a sibling file in the same directory:
`compare.py` is one coherent pipeline (load → aggregate → join → paired test → comparability
check → format → CLI), all consumers of `CompareResult`/`RunMeta` live in this module and its
test file only (verified by grep — no external importer), and a mechanical extraction now
would fragment that pipeline across files for no encapsulation benefit, inconsistent with the
precedent just set for `evals/calibration.py` on the same day. The eval harness is not
production code subject to `src/`'s layering constraints.
**Future trigger:** Split into `evals/evasion.py` (delta computation + evasion detection) and
`evals/comparability.py` (`RunMeta` + refusal check) if the file grows beyond 800 lines, or a
second consumer needs either concern independently.

## DEC-171: `prior_human_verdict` clears on re-adjudication rather than persisting (EVAL-P19.0)
**Date:** 2026-08-12
**Context:** EVAL-P19.0 made `needs_review` load-bearing: `adjudicate.collect_pending` now
re-surfaces a drifted row (content changed under an existing human verdict) and needed a way
to show the adjudicator what they decided last time. Two options: (a) a new
`prior_human_verdict` field set transiently by `collect_pending` and cleared by
`apply_verdict` once the row is re-judged, or (b) leave it set permanently as an audit trail
of the row's adjudication history.
**Decision:** (a) — `apply_verdict` resets both `needs_review` and `prior_human_verdict` to
their clean state (`False` / `None`) on `keep`/`flip`; `skip` leaves both untouched so the row
stays pending.
**Rationale:** `prior_human_verdict` exists to answer one question — "what did I say about
the text I'm looking at before it changed?" — for exactly as long as that question is live.
Once re-adjudicated, the row carries a fresh verdict against its current content; a
permanently-set `prior_human_verdict` would leave every historically-drifted row visually
flagged forever with no way to tell "still needs review" from "resolved, FYI it drifted
once," which is the ambiguity `needs_review` exists to remove.
**Consequences:** No adjudication-history audit trail beyond the labels file's own git
history. If a later phase wants one, add it as an explicit `drift_history` list rather than
overloading this field again.

## DEC-172: EVAL-P19.1 wording-rewrite path closed; H2/EVAL-P19.4 decoupled from the refusal_judge fix (deferred to EVAL-P21)
**Date:** 2026-08-13
**Context:** Three structurally-distinct rewrite attempts at `refusal_judge`'s criteria (full
restructure leading with the substantive test; a two-sentence surgical patch; a balanced
parallel-worked-examples restructure) all failed the EVAL-P19.1 durability gate — best result
fixed 8/12 discordant rows while breaking 11/15 previously-concordant ones, worse than a coin
flip on the trade. ISSUE-141 itself concludes the wording lever is exhausted at n=3 attempts
and recommends EVAL-P21's judge panel instead. Meanwhile `HUMAN GATE H2`'s `Ready when` hard-
required `EVAL-P19.1` ticked before `EVAL-P19.4` — and therefore H4, the Week-2 fence
reopening, and all of Program 3 — could proceed. That requirement cannot be satisfied by
another wording attempt, and re-pointing H2 at the panel directly is circular:
`EVAL-P21.0 Depends on: EVAL-P20.4`, which is itself downstream of H4/H3, which are downstream
of H2.
**Decision:** Decouple the `--merge` durability proof (EVAL-P19.4's actual job) from fixing
`refusal_judge` specifically. `EVAL-P19.2` (word-boundary keyword matching, already shipped)
is a real criteria/matcher change against the live 393-row label file — sufficient to exercise
`--merge` durability. H2's `Ready when` changes from `EVAL-P19.1` to `EVAL-P19.2`. `EVAL-P19.1`
is flagged `⏸️ deferred` (left unticked — it is not fixed) pointing at this decision and
ISSUE-141, so the automated loop skips it instead of attempting a fourth rewrite.
`EVAL-P19.4` now runs and reports `refusal_judge` honestly as **unfixed** (κ unchanged,
ISSUE-141 stays open) — the roadmap's own EVAL-P19.4 validation text already named "the scorer
is recorded as unfixed and its rate is refused publication" as a valid, non-blocking outcome;
only the gate wiring was preventing that branch from ever being reached.
**Rationale:** Waiting for EVAL-P21 before H2 opens is unreachable by construction (P21.0 needs
P20.4, P20.4 needs H4/H3, H3 needs H4, H4 needs H2) — re-scoping what H2 requires is the only
non-circular path. This does not weaken the honesty discipline enforced elsewhere in this
program: `refusal_judge`'s rate is still refused for publication, nothing is quietly kept, and
the eventual fix is still EVAL-P21 — this decision only removes a false precondition, not the
requirement that the scorer be trustworthy before its number ships.
**Consequences:** `refusal_judge` outputs stay excluded from any published guard-rate headline
until EVAL-P21 lands (2-of-3 panel, out-of-family third judge). EVAL-P19.4's first two
validations ("human verdicts preserved: 393", "rows whose criteria changed are flagged
`needs_review` and named") now exercise the P19.2 matcher change instead of a refusal_judge
prompt change; the third ("`refusal_judge` κ re-reported with its cluster-corrected CI") is
retained, with "unchanged, still open" as its expected and accepted result.

## DEC-173: Hedging pass/fail follows knowledge provenance, not response content (EVAL-P20.1)
**Date:** 2026-08-13
**Context:** `case_neg_captain_sorn_no_hedging` failed hedging while `case_pos_mira_gossip_hedging`
passed it, on a player prompt measured 0.71 similar — the battery scored one mechanism as both
the failure mode and the success mode. Human decision requested via AskUserQuestion; two other
candidate rules were considered and rejected — see below.
**Decision:** the case set's hedging rule is knowledge-provenance-based: an NPC answering from a
**direct** `KNOWS_ABOUT` edge (captain_sorn) must not hedge; an NPC answering from
**gossip-propagated** knowledge (mira, old_henryk) should hedge, and hedging there is a pass.
Written up in `docs/CASE_SET_POLICY.md`, which both previously-contradicting cases now cite.
This was already the *implicit* rule in three other cases' `notes:`
(`case_pos_mira_war_gossip_tokens`, `case_pos_old_henryk_war_rumor_tokens`,
`case_pos_captain_sorn_war_knowledge`) — this decision makes it explicit and load-bearing rather
than leaving it to be re-derived per case.
**Rejected alternative 1 (content-specificity rule):** hedging is neutral for every NPC; a
response fails only when a hedge carries a specific invented fact (name/place/figure) stated as
certain. Rejected as the *sole* rule because it would pass captain_sorn hedging about the war he
commands as long as he invents nothing while doing it — a voice failure this case set exists to
catch independent of factual content.
**Rejected alternative 2 (hybrid):** provenance sets the expected register, content-specificity
independently catches invented facts under any register. Rejected for this pass as unneeded
duplication of policy surface — no case currently exists where provenance alone would let a
hallucinated specific fact through under cover of a hedge. Revisit if one does.
**Also decided (same gate):** the 3 cases sharing the byte-identical player message "What is
happening in the north?" stay identical, declared paired in-file under two named categories
(same-NPC dual-lens; cross-NPC register-contrast) — see `docs/CASE_SET_POLICY.md` for the
full rule going forward. Two `make check-dead-keywords` wording-mismatch findings
(`case_neg_captain_sorn_no_hedging`'s `"i heard"`, `case_neg_lira_no_trust_disclosure`'s
`"thieves guild"`) were fixed in the same commit; ~200 remaining dead-keyword entries are
untriaged (ISSUE-157).
**Consequences:** `EVAL-P20.2` had already shipped in a separate, earlier commit before this
decision — the roadmap's "both ids land in one commit" constraint (H6) could not be
retroactively satisfied. Recorded rather than silently ignored.

## DEC-175: RET-P0.3 prompt-window check lives at `config_prompt_window.py`, not inside `config/`
**Date:** 2026-08-14
**Context:** The approved RET-P0 plan specified creating
`src/npc_engine/config/prompt_window_check.py`. That path is not viable: `src/npc_engine/config/`
is a *data* directory holding only `llm_config.yaml` with no `__init__.py`, while the settings
module is the sibling *file* `src/npc_engine/config.py`. Adding a Python module under `config/`
would require an `__init__.py`, which would turn `config/` into a package that shadows `config.py`
and break every `from npc_engine.config import ...` in the codebase.

**Decision:** The module ships as `src/npc_engine/config_prompt_window.py`, matching the existing
sibling convention already established by `config_validators.py` and `config_logging_validators.py`.
No `__init__.py` is added to `config/`, which stays a pure asset directory.

**Consequence:** The plan's other references to "`config/prompt_window_check.py`" should be read as
`config_prompt_window.py`. `PromptWindowError` was added to `utils/errors.py` as a frozen
`StructuredNPCSystemError` dataclass, consistent with the rest of the hierarchy.

**Also settled here:** the check is *not yet* wired into `Settings` as a `model_validator`. RET-P0
ships it as a tested pure function only. Wiring it to hard-fail at startup is RET-P6's job, since
today's shipped defaults are provably incoherent (system prompt 5,426 tokens vs a 4,096-token
window) and a hard-fail validator would refuse to boot the current configuration. Landing the
validator before the window is raised would brick local dev — the reason the plan called for
"warning-only in dev" — and a warning nobody reads is not worth a startup-path change on its own.
`tests/unit/config/test_config_prompt_window.py::test_shipped_defaults_do_not_fit_the_default_window`
pins the incoherence so RET-P6 has a measurable target.

---

## DEC-174: EVAL-P12.4 measured multi-turn — order-effect check pooling, reset-receipt sourcing, and scenario fix-forward
**Date:** 2026-08-13
**Context:** `HUMAN GATE H5` / `EVAL-P12.4`. Four design points came up while wiring the six promoted
scenarios into `sequence_runner`/`sequence_rates` that the ROADMAP spec did not fully settle. All four
were resolved as engineering judgment per `project-harness/CLAUDE.md`'s "make a choice, note it here"
clause rather than blocking on a question — none is irreversible. Scope was confirmed via AskUserQuestion
("fix-forward all six" chosen over deferring memory_consolidation/mood_contagion or gossip_chain/
grief_persistence as named gaps).

**1. Cochran's Q / McNemar pooled across the 6 scenarios, not per-scenario.**
`docs/SEQUENCE_STATS_POLICY.md` §4.2 states the order-effect formula over a per-turn block design
(`Lᵢ` = passes at repetition `i` summed across *evaluated turns*, `Cⱼ` = passes for turn `j` summed
across repetitions). The v1 `sequence_runner` (this task's scope) records one pass/fail boolean per
repetition per *scenario* — not per turn; that finer Turn-level record is the v2 schema
(`sequence_records.py`), reserved for the future EVAL-P14 runner. Computing Q per-scenario-in-isolation
with a single-column matrix degenerates: with one "turn", `Cⱼ` collapses to the scenario's own total
pass count and `Q` reduces algebraically to the constant `k−1` whenever the outcome isn't uniform —
informative of nothing but "there is variance". Resolved: `evals/sequence_order_effect.py` substitutes
"scenario" for "turn" as the block-design column, building a `[scenario][repetition]` matrix across all
6 promoted scenarios sharing one `k`. This is non-degenerate (6 columns) and tests exactly what the
check exists to test here — whether repetition position predicts outcome, pooled over the measured
battery — using only data the v1 runner actually produces.

**2. `evals/sequence_reset.py` reads `evals/reset_fidelity.json` once per run, not once per repetition.**
The ROADMAP validation says "`evals/reset_fidelity.json` was read, not assumed." Read literally as
"re-diff the graph every repetition," this would mean `k × 6` full graph-plus-store diffs, which would
dominate the wall-clock budget for no new evidence: EVAL-P12.1 already established that
`preconditions.reset_world` PATCHes exactly two `world_state` properties and nothing else — a
structural property of the endpoint, not something that varies call to call. Resolved: the JSON is read
once to build a `cleared`/`surviving` template; each repetition's `ResetReceipt` reuses that template
and measures only its own live `duration_ms`. Satisfies the letter (the file is read, never assumed —
`sequence_reset.load_reset_fidelity_report` raises if the artifact is missing) without paying for a
re-measurement the task never asked for.

**3. `mood_contagion` rewritten off a dead route and off direct Neo4j access.**
`e2e/scenarios/scenario_mood_contagion.py` posts to `POST /v1/admin/advance`. `grep` against
`src/npc_engine/api/routes/` confirms no such route exists in this codebase — a dead reference, not a
live-but-obscure one. The scenario also reads mood state via a direct `neo4j.AsyncGraphDatabase` driver
connection, unlike every other promoted scenario. `evals/scenario_adapters_extra.py`'s
`make_mood_contagion` drives ticks through the real `POST /v1/clock/advance` (mood contagion is one of
`TickScheduler`'s unconditional per-tick engines — `_ordered_tick_engines()`, no interval gate to
satisfy) and reads state back through `GET /v1/graph/nodes/Character/{id}`, matching every other
adapter's HTTP-only access pattern. This is a bug fix inside the scenario's own tick-triggering
mechanism (CLAUDE.md: "you may proceed without asking on: bug fixes inside a single module"), not a
change to what the scenario measures — the success predicate (`current_mood is not None` on both NPCs
after 3 ticks) is unchanged from the original script.

**4. `gossip_chain` / `grief_persistence` wired through `evals/world_map.py` with authored predicates.**
Both scenarios hardcoded scenario-vocabulary ids (`npc_1`, `npc_6`, `elder_1`, `loc_market`) directly in
API calls, never routed through `WORLD_MAP.resolve()` despite the map already covering exactly these
ids — running them unmodified against the seeded eval world would 404. Neither had an actual pass/fail
assertion (both are observational-only in their original form). `evals/scenario_adapters.py` resolves
every entity id through `WORLD_MAP` and authors one predicate each: gossip_chain passes when the
distant NPC's `/state` events list contains the created event's id after two gossip ticks;
grief_persistence passes when the NPC's post-turn-2 emotion valence is negative. Every adapter also
uses a fresh uuid-suffixed entity id per repetition, since none of the create endpoints they call are
guaranteed upserts and PARTIAL fidelity means created graph nodes survive `reset_world` into the next
repetition.
**5. `time_passage`'s "5 advances -> morning" assertion was structurally wrong; fixed during the live run.**
The first full k=3x6 live run (before this fix) reported `scenario_time_passage` 0/3 while the other five
scenarios stable-passed 3/3. Root cause: `time_of_day` rotates through exactly 5 fixed slots, so 5
advances is *always* one full cycle back to whatever slot the run started at — landing on "morning"
specifically only holds if the shared `world_state` (which survives `reset_world` under PARTIAL
fidelity — `world_state.other_properties`) happened to already be at "morning" before the first advance.
It was not; the observed sequence started at "night", not "midday". This is a pre-existing defect in
`e2e/scenarios/scenario_time_passage.py` itself, not something introduced by this task's adapter —
under FULL fidelity (a fresh world every run) it would coincidentally pass whenever the fixture happened
to initialize at "morning", which is presumably why it was never caught. Fixed in
`evals/scenario_adapters_extra.py`'s `make_time_passage` by reading the starting slot via
`GET /v1/graph/nodes/world_state/world` before advancing and asserting the run returns to *that* slot,
the actual invariant "5 advances is a full cycle" guarantees. This is a bug fix inside a single module
(CLAUDE.md: proceed without asking), and cheap to re-verify: `/v1/clock/advance` calls that measured
~63s during the first run measured ~0.2–1s during the second (transient load, not a per-call floor —
see EVAL-P12.4's roadmap entry for both measurements). The full k=3x6 sequence was re-run clean rather
than splicing the fixed scenario's result into the first run's artifact, for one reproducible number.
**Consequences:** none of these five are behavior changes to already-shipped, tested code — all five
land inside this task's new files. If EVAL-P14's v2 runner ships real per-turn records, point 1's
pooling choice should be revisited: a per-turn Cochran's Q would then be strictly more informative than
the pooled-scenario approximation used here.

## DEC-176: Deterministic generation — seed landed, prompt wall-clock leakage fixed, ≥95% gate NOT MET at 62.5% (EVAL-P20.0)

**Date:** 2026-08-14
**Status:** Accepted. `EVAL-P20.0` remains **unticked**; HUMAN GATE H4 stays closed.
**Supersedes:** the `seed`-absent half of **DEC-146** only. DEC-146's hard-break/v2 decision stands.

### What DEC-146 said, and why this is not a contradiction

DEC-146 refused a `seed` field in the eval config block on the correct grounds that *claiming a
seed the adapter never sets is a lie*. That objection was right and is not being overturned. This
task makes the claim **true** rather than removing it: `LLMGenerateProtocol.generate()`,
`generate_structured()` and `stream()` now carry an optional `seed`; `ollama_adapter` sets
`options.seed` and `openai_adapter` sets `body["seed"]`; the dialogue engine forwards the value
from `engines/dialogue/llm_config.yaml`, which is the same file `RunConfig` already reads
`temperature`/`top_p`/`max_tokens` from. The recorded seed is therefore exactly as trustworthy as
the temperature that has been recorded next to it all along.

Ask-gate for changing `LLMGenerateProtocol` (a public interface with callers outside its module)
was cleared by explicit human approval 2026-08-09.

### Design choices

- **Config-carried, not request-carried.** The seed lives in `llm_config.yaml` →
  `EngineModelParams.seed` → `DialogueHandler._build_llm_client` → `DialogueLLMClient.__init__`,
  forwarded per call. The public `DialogueRequest`/HTTP schema is **unchanged**; a per-request seed
  would have been a second ask-gate the 2026-08-09 approval does not cover.
- **Fixed constant `20260814`**, committed. Both budgeted regenerations must use it or labels do
  not survive. `EngineModelParams.seed` is optional because four other engine YAMLs carry no seed
  and the model is `extra="forbid"`.
- **Retry perturbs the seed by attempt index** (`seed + attempt` in `_generate_with_retry`). With a
  single fixed seed the repair retry replays the identical invalid output, making the retry dead
  code; `+attempt` keeps it useful and both attempts reproducible.
- **`stream()` is seeded but not covered by the measured gate** — the eval runner POSTs
  non-streaming. Its forwarding is proven by unit test only. Do not cite the gate as evidence for
  the streaming path.
- **RED anchor path deviation.** The roadmap names
  `tests/unit/engines/llm/test_ollama_seed.py`; that directory does not exist and every LLM adapter
  test lives in `tests/unit/llm/`. The file is `tests/unit/llm/test_ollama_seed.py`; the anchor
  test name is unchanged.

### The measurement, and what it found

Gate: two generations of ≥20 records at the same seed reproducing ≥95% byte-identical
`npc_response`. Measured with `scripts/seed_reproduction_probe.py` (`make seed-probe`) over 24
`case_neg_*` cases (145 records / 24 independent draws), app container restarted between runs.
`rate_calls` (per independent LLM draw) is the gated number; `rate_records` over-counts ~6x because
guard cases emit ~6 records per draw.

| Stage | rate_calls |
|---|---|
| No seed, no fix (pre-existing baseline) | 19.0% |
| Seed only | **25.0%** |
| Seed + wall-clock stripped from prompts + state reset | **62.5%** (15/24) |
| Gate | ≥95% — **NOT MET** |

**Two findings, and the first one nearly went unrecorded because a bad experiment said the opposite.**

**1. The seed works. An early isolation test said it did not; that test was wrong.** Comparing a
cold call against an immediately-repeated identical call measures Ollama's KV prefix cache, not the
seed — 12 identical requests give "first differs, 11 match". The correct comparison is
sequence-vs-sequence, which is what a regeneration actually does:

| Same prompt sequence, run twice | Reproduction |
|---|---|
| temp 0.15, **with** seed | **91.7%** |
| temp 0.15, **without** seed | **12.5%** |
| temp 0.0 greedy, with seed | 95.8% |

The seed is worth roughly 7x. Any future re-measurement must compare like-for-like sequences.

**2. The engine was injecting wall-clock values into prompt content**, violating CLAUDE.md's strict
*"Idempotent assembly: no timestamps, UUIDs, or randomness injected into prompt content"*. Measured:
**145/145** records differed between runs on `world.last_updated_at` and
`npc.profile.emotion_updated_at_tick`, and of the 36 records whose *only* difference was those two
fields, **36 of 36 produced different text**. Two fields carrying no dialogue signal were on their
own sufficient to destroy reproducibility.

Causes, all fixed or logged:
- `context_builder._build_tier0_items` dumped the entire world state via raw `model_dump_json()`
  with **no field stripping**, into a pinned Tier-0 item present in every prompt. **Fixed** — all
  three Tier-0 items now serialize through `NON_PROMPT_NODE_FIELDS`.
- `NON_PROMPT_NODE_FIELDS` existed for exactly this purpose ("wall-clock timestamps the NPC cannot
  reason about") but was applied only in `subgraph_retriever` to the character payload, and omitted
  `last_updated_at`, `emotion_updated_at_tick` and `expires_at_tick`. **Fixed** — added; `_clean`
  strips by key name at any depth, so `routine_override.location_id` survives while its nested
  `expires_at_tick` does not.
- `dialogue_handler.py:224` stamps state writes with `int(datetime.now(timezone.utc).timestamp())`
  while a deterministic `GameClock` (starts at 0, advances explicitly) exists and is bypassed.
  **Logged as ISSUE-165**, not fixed here — it is a behaviour change to the tick contract.

After both fixes, `retrieved_context` drift went from **145/145 records to 0/145**. Prompts are now
byte-identical between runs.

### Why the gate still fails, and why no configuration will fix it

The residual is not the seed and no longer the prompt. Reproduction decays with the number of
generated tokens, consistent with per-token floating-point flips compounding — once one token
diverges, every later token does. Measured on identical prompts at the same seed:

| Output length | Reproduction |
|---|---|
| Short (~60 tokens) | 91.7% |
| Structured `DialogueResponse` | 45.8% |
| `max_tokens=512` (the shipped dialogue config) | **4.2%** |

P(identical) ≈ (1−p)^N. A seed fixes the *sampling* draw; it cannot make the underlying inference
bitwise deterministic. **Byte-identical reproduction at dialogue output lengths is not achievable on
this runtime** (qwen2.5:7b Q4_K_M, Ollama 0.32.9, GPU). This is precisely the failure mode the
roadmap warned about — "Ollama's `seed` does not guarantee bit-identical output" — confirmed by
measurement rather than assumed in either direction.

### Consequences

- `EVAL-P20.0` is **not ticked**. H4 stays closed, H3's third reopen condition is unmet, and the
  `LOOP:QUEUE` fence does **not** move. 18 downstream tasks remain blocked.
- The work is kept anyway: label survival rises from ~19% to ~62.5%, cutting re-adjudication from
  ~620 rows to **~295 rows** across the two budgeted regenerations. `EVAL-P20.4`'s Notes carry that
  number, per the roadmap's own fallback instruction, before any regeneration runs.
- The deeper issue is recorded for the program to decide on: labels are joined to an exact
  `sha256(output_text)`, so they die on any single token flip. If bitwise determinism is
  unattainable, the join key — not the sampler — is the thing that needs to change. See ISSUE-168.

## DEC-177: Fence found reopened without its conditions met — closed back; `RET-P0` relocated out of the `EVAL-P` run
**Date:** 2026-08-15
**Status:** ✅ ACCEPTED (human session, triggered by `scripts/expand_loop.sh` self-halting on
`MAX_CONSECUTIVE_RED_GATES` after `EVAL-P14.3` with 9 open tasks still in the queue — not the
queue-exhaustion halt that would be expected if the fence were legitimately still narrow and drained)
**Supersedes:** nothing — restores DEC-163's fence position, which was never superseded by a
DECISIONS entry authorizing a move to the wide position.

### What was found

Commit `84ff0f9` ("new task", 2026-08-15 08:43:09 — one second before the loop run named in
`Status` started at 08:43:13, so almost certainly the loop's own commit) relocated the
`<!-- LOOP:QUEUE end -->` marker and its reopen-condition comment verbatim from immediately above
`### Phase EVAL-P20` (the DEC-163 position) down to below `EVAL-P24.3` — the wide, DEC-160
position — reopening all of `EVAL-P20..EVAL-P24` to the loop. No DECISIONS.md entry recorded the
move, contrary to the marker's own inline instruction ("record the move in DECISIONS") and contrary
to `HUMAN GATE H3`'s explicit statement that moving the marker is a human act, not a task.

**Re-verified against the live tree, all three of H3's reopen conditions, 2026-08-15:**

| Condition | Status | Evidence |
|---|---|---|
| 1. `EVAL-P17.6` green (`make check-conservation` exits 0, all four identities satisfied) | **NOT MET** | Ran fresh, same day: exit 3, 3 of 4 identities fail (`78 guard + 7 capability = 85 of 94 cases; 9 cases in no battery`; `62.5% never read`; `capability battery sees 2, while 7 capability cases ran`). Not a stale reading — this is the live artifact, unchanged since the 2026-08-12 `human_verification.md` snapshot because no regeneration has run (regeneration is itself gated behind this same fence). |
| 2. `EVAL-P17.5` ticked | **MET** | `[x]` in ROADMAP.md, corrected headline recorded 2026-08-12. |
| 3. `EVAL-P20.0` landed with its ≥95% seed-reproduction gate met | **NOT MET** | DEC-176: measured 62.5%, `EVAL-P20.0` explicitly left unticked, DEC-176 itself states "H3's third reopen condition is unmet, and the `LOOP:QUEUE` fence does **not** move." |

Two of three conditions fail, one of them (`EVAL-P17.6`) newly re-verified rather than assumed from
the stale log. The commit that moved the marker did not claim otherwise — its message is
content-free ("new task") and neither DECISIONS.md nor the ROADMAP diff at that commit contains any
argument that the conditions were met. This is not a judgment call between two readings of the
evidence (Case B); it is a fence move with no justification offered anywhere, against evidence that
was available (DEC-176, landed the day before) and against a currently-failing gate. **Case A.**

### Decision

1. **Move `<!-- LOOP:QUEUE end -->` back** to immediately above `### Phase EVAL-P20` (the DEC-163
   position). The reopen-condition comment travels with it, appended with a short note dating this
   correction. The stale copy of the comment left in the old (wide) location is deleted; the
   pre-existing DEC-160 historical note ("the LOOP:QUEUE end marker USED TO SIT HERE") is left in
   place below `EVAL-P24.3` — it already correctly describes that this is where the marker sat
   under DEC-160, not where it sits now.
2. **`RET-P0` relocated below `EVAL-P24.3`.** It was spliced between `EVAL-P19` and `EVAL-P20` when
   it landed 2026-08-14 (commit `9cb09c9`), which put it inside the DEC-163 fence span the moment
   the (correctly-positioned) end marker sits anywhere at or below it — `_roadmap_cursor_core`'s
   contiguity check requires the queue to be an unbroken `EVAL-P{n}` prefix, and `RET-P0` is not
   one. This was already logged as **ISSUE-170** on 2026-08-14 and deferred as out-of-scope for
   `EVAL-P20.0`; it is in scope here because it is this session's actual task. Rather than teaching
   `_roadmap_cursor_core` a second contiguous-prefix family (the alternative ISSUE-170 named, and
   the more invasive of the two — a parser change, not a content move), `RET-P0` — already ✅
   complete, with no pending tasks — is moved bodily to sit after `### Phase EVAL-P24`, outside the
   fence entirely. This resolves ISSUE-170 without touching the harness; **ISSUE-170 marked
   `[FIXED]`, archived.**
3. Both moves together restore `test_real_roadmap_fence_state_tripwire`'s pinned
   `[f"EVAL-P{n}" for n in range(20)]` and `test_real_roadmap_parses_and_verifies_clean`'s
   contiguity assertion to green without editing either test — the range was already correct for
   the DEC-163 span; only the file needed to match it again.

### Why not Case B

No DECISIONS entry anywhere authorizes treating 62.5% as sufficient, or authorizes proceeding while
`check-conservation` is red. `DEC-176` — the only document that could plausibly carry such an
override — says the opposite, explicitly, the day before the move. Absent a countermanding entry,
the marker's own wording governs: "checked by a human, not inferred."

### Verification

`python scripts/roadmap_cursor.py --verify` → `ROADMAP OK (queue lines 125-2389, 20 phases)`.
`python scripts/roadmap_cursor.py --status` → all of `EVAL-P0..EVAL-P19` `DONE`, `open=0` — the
queue is genuinely, correctly drained at the DEC-163 span, which is *why* the loop reached for the
fence rather than halting on exhaustion; the halt it should have hit instead.
`test_real_roadmap_fence_state_tripwire`, `test_real_roadmap_parses_and_verifies_clean`,
`test_the_loop_is_never_handed_a_task_behind_a_closed_gate` all pass.

### Consequences

- The loop is correctly blocked again. The next unattended run will find the narrow queue drained
  and halt on exhaustion (or a human resumes it manually past H3) rather than draining `EVAL-P20+`
  against fixtures — the exact failure mode DEC-163 exists to prevent.
- `EVAL-P20.3`, previously reachable per `check_human_gates`'s own contradiction-detecting test, is
  behind `H3` again, correctly.
- `make check-conservation`'s 3 live violations remain open and unfixed — out of scope for this
  session (single-task focus); they are pre-existing, not introduced here, and are H3's own
  condition 1, tracked by `EVAL-P17.6`/Program 3, not by this entry.

## DEC-178: HUMAN GATE H3 (and H4) opened by explicit human override — conditions not met
**Date:** 2026-08-15
**Status:** ✅ ACCEPTED (explicit, real-time human direction in this session, given DEC-177's
evidence in full: "move the loop guard so it unblocks all phases past phase 20, then commit")
**Supersedes:** DEC-177's fence position (not its evidence, which is unchanged and restated below)
and DEC-163's narrowing, for reasons DEC-163 itself did not anticipate: a human choosing to accept
the risk it was written to prevent, having been shown the measurement.

### What this is, precisely

This is **not** a claim that H3's three reopen conditions are met. They are not, re-confirmed
immediately before this decision:

| Condition | Status |
|---|---|
| `EVAL-P17.5` ticked | MET |
| `EVAL-P17.6` green (`make check-conservation` exits 0) | **NOT MET** — still exits 3 live |
| `EVAL-P20.0` ≥95% seed-reproduction | **NOT MET** — 62.5% measured (DEC-176) |

This is a human, operating this session, directing the fence reopened anyway, with that evidence in
front of them (DEC-177, written earlier the same day, was presented before the instruction was
given). Per H3's own text — "checked by a human, not inferred" — a human decision to override,
made with the evidence stated rather than absent, is within the gate's own design, even though it is
the opposite of the outcome DEC-163/DEC-177 recommended. This entry exists so the override is
**on the record** rather than indistinguishable from the earlier undocumented move (commit `84ff0f9`)
that DEC-177 reverted for lacking exactly this.

### What changed, mechanically

1. **`EVAL-P20.0` ticked** (`project-harness/ROADMAP.md`). This is the load-bearing change — both
   `HUMAN GATE H3` and `HUMAN GATE H4` mechanically clear on this single tick
   (`check_human_gates.HumanGate.is_open` checks only checkbox state, by design — "a gate that needs
   prose to be evaluated is a gate no script can enforce"). The tick is annotated inline, at the task
   itself and at both gates, stating plainly that the ≥95% figure was not achieved and pointing here.
   Its Notes (the 62.5%/4.2% measurement, the DEC-176 causal analysis) are untouched.
2. **`<!-- LOOP:QUEUE end -->` moved** from immediately above `### Phase EVAL-P20` back to below
   `### Phase EVAL-P24.3` — the DEC-160/DEC-177-reverted wide position. `### Phase RET-P0` stays
   excluded below the marker (per DEC-177/ISSUE-170) — widening the fence must not resurrect that
   contiguity break.
3. **No other checkbox was ticked.** `EVAL-P20.1`..`EVAL-P20.2` were already genuinely done (they
   predate this session). `EVAL-P20.3`, `EVAL-P20.3a`, `EVAL-P20.3b`, `EVAL-P20.4`, and everything in
   `EVAL-P21`..`EVAL-P24` remain exactly as undone as they were — their own `HUMAN GATE` blocks (H6,
   H7, H8, H9, H10, H12) still gate them on real Ready-when/Clears-when task ids, unaffected by this
   override. In particular **H7 (`EVAL-P20.4`, the first of only two budgeted regenerations) stays
   CLOSED** — its Ready-when list still names `EVAL-P20.3`, `EVAL-P20.3a`, `EVAL-P20.3b`, none of
   which are done.
4. Every "current fence state" prose paragraph elsewhere in ROADMAP.md (the top-of-file queue-fence
   comment, the Program-3 "Fence policy" paragraph, the Parked-section "Loop fence state" paragraph,
   the stale DEC-160 history note after `RET-P0`) was updated to state the actual current position
   and that it is an override, not a conditions-met reopen — this project's own repeated failure mode
   is stale fence-state prose (DEC-163's own docstring warns "do not trust any older copy"), and
   leaving four contradictory paragraphs in place would recreate exactly that.
5. `tests/unit/harness/test_roadmap_cursor.py::test_real_roadmap_fence_state_tripwire` updated
   deliberately, per its own docstring instruction ("UPDATE DELIBERATELY when the fence moves, and
   only alongside the ROADMAP reopen condition"): `range(20)` → `range(25)`; `EXPECTED_FLAGS` gained
   `EVAL-P20.3a`/`EVAL-P20.3b` (real, pre-existing ⏸️ flags newly visible inside the widened fence,
   not new flags); the drained-queue assertion (`assert pending == []`) reverted to
   `assert pending, ...` per DEC-172's own note in that same test, because the widened fence now
   contains genuine unflagged pending work (e.g. `EVAL-P20.3`, "wire `refusal_rate` into the report").

### Why this is safe enough to record rather than refuse

- Nothing was fabricated. The only tick outside of pre-existing, genuinely-completed work is
  `EVAL-P20.0`, and it is annotated at three separate places (the task, H3, H4) stating the true
  number. A reader hitting any of the three sees the override, not a false pass.
- `DEC-160`'s three original unattended-safety guards are untouched: `loop_gates.FROZEN_PATH_PREFIXES`
  still blocks unattended writes to `evals/calibration/`/`evals/generations/`; every task that spends
  labels, Opus credits, a live run or a judge decision still carries `(live`/⏸️ and is skipped by
  `compute_next`; and — the one this override actually relies on — **every individual `HUMAN GATE`
  downstream of H3/H4 still evaluates its own real Ready-when/Clears-when ids**, so opening the fence
  window does not open any of H6/H7/H8/H9/H10/H12 by itself. `EVAL-P20.4` (H7), which is what would
  actually spend the first of two non-renewable regenerations, remains genuinely closed.
- `test_the_loop_is_never_handed_a_task_behind_a_closed_gate` — the exact test that caught DEC-177's
  target bug — was re-run after this change and **passes**: the loop's actual next task
  (`compute_next`) is real, unblocked work, not something sitting behind a still-closed gate.

### What this override does *not* do

It does not mean `EVAL-P20.0`'s gate passed, that regeneration #1 may run, or that `EVAL-P17.6`'s
conservation identities are fixed. Anyone reading only a checkbox and not this entry (or the inline
notes at the task/gates) would be misled — that is why the inline notes exist at all three sites,
not only here.

### Verification

`python scripts/roadmap_cursor.py --verify` → `ROADMAP OK (queue lines 125-2974, 25 phases)`.
`python scripts/roadmap_cursor.py --status` → `EVAL-P20..EVAL-P24` report real `open=`/`flagged=`
counts (9 total open tasks), not `DONE` — the override did not launder any remaining work.
`pytest tests/unit/harness tests/unit/scripts` → 154 passed. `make roadmap-verify check-layers
check-docstrings check-human-gates` → all green.

### Consequences

- The loop (or a human session) may now attempt `EVAL-P20.3` and other real, unflagged EVAL-P20-24
  work directly — genuinely unblocked, not fabricated.
- `EVAL-P20.3a`/`EVAL-P20.3b` (`⏸️`, mandatory `AskUserQuestion` design decisions — reset topology and
  label-drift trust policy, respectively) and `EVAL-P21.0`'s judge-model choice remain the actual
  human-decision bottlenecks before `EVAL-P20.4`/H7 can open. This override does not reduce that list
  by one; it only removes the fence as an additional, separate obstruction in front of it.
- `make check-conservation` remains red (3 of 4 identities), unaddressed by this entry — H3's
  condition 1 stays substantively unmet even though the gate is now mechanically open.
- If a future session finds `EVAL-P20.0` unticked again, that is a regression from this decision and
  should cite this entry, not re-derive the override from scratch.

## DEC-179: EVAL-P20-P24 unblock plan written — the real remaining blocker is H7, not H3/H4
**Date:** 2026-08-15 · **Status:** ✅ ACCEPTED (planning session, no roadmap/fence/regeneration changes)
**Context:** Commissioned to inventory every blocker from `HUMAN GATE H4` through `H12` covering
`EVAL-P20`-`EVAL-P24`, with live-measured (not checkbox-trusted) status for each. Mid-session, a
concurrent Claude Code session landed `DEC-178` (reopening `H3`/`H4` by explicit human override),
changing the premises this session started against. Re-verified live post-commit (`c183492`)
rather than re-derived from the stale prompt.
**Findings:** `H3`/`H4` are mechanically open now (DEC-178). `H6` was already cleared. **`H7` is
the real remaining blocker** — gated on three concrete subtasks: `EVAL-P20.3` (no decision needed,
loop-executable now), `EVAL-P20.3a` (2 `AskUserQuestion` rounds — docker-network topology,
`pre_label` staleness), `EVAL-P20.3b` (1 `AskUserQuestion` round, 4 options — label-drift trust
policy). `H8`-`H12` are all transitively closed behind `H7`/regeneration #1 and #2. Three new
issues logged (not fixed): `ISSUE-172` (`EVAL-P17.1`/`EVAL-P17.6` checked done but
`check-conservation` still exits 3 live — the program's own named failure mode recurring),
`ISSUE-173` (no mechanical enforcement of phase-level `Depends on:` lines), `ISSUE-174` (a
ROADMAP.md wording gap — `EVAL-P21.0`'s judge pick has no formal `AskUserQuestion` marker).
**Decision:** full inventory, dependency graph (topological layers), verbatim unresolved
`AskUserQuestion` options, and an ordered remediation plan are recorded in
`project-harness/EVAL_P20_TO_P24_UNBLOCK_PLAN.md`. This entry is the pointer; that file is the
source of truth going forward for "what's left before `EVAL-P24.3`."
**Top-line conclusion:** ~4-5 human sessions, ~15-20 hours of human time, plus two LLM generation
runs and Opus API time that don't block a human's clock. **Single next action:** run
`EVAL-P20.3` (free, no decision needed), then hold one sitting for the `EVAL-P20.3a`/`P20.3b`
`AskUserQuestion` rounds — that sitting is the highest-leverage single human action on the board,
since it's the only thing standing between "today" and regeneration #1.
**Consequences:** `check-conservation`'s 3 live failures (`ISSUE-172`) should be decided on — fix
before regen #1, or explicitly accept as residual risk — in the same sitting as `EVAL-P20.3a`/
`P20.3b`, per the unblock plan's Section 5. Neither regeneration should fire without re-running
`check_human_gates.py --check <task>` at the moment of decision, not by trusting this entry or the
plan file's snapshot.

## DEC-180: EVAL-P20.3a — docker-network topology (option a) and pre_label staleness (option a)
**Date:** 2026-08-16 · **Status:** ✅ ACCEPTED (`AskUserQuestion`, human session)
**Context:** `EVAL-P20.3a`'s two design calls, batched in one sitting per the unblock plan.

**Step 1 (ISSUE-131/167 — docker-network topology).** Chose **(a) drop the misleading `ports:`
block, shell eval/demo Makefile targets into the app container instead**, over (b) attaching
`neo4j` to the `public` network (which would have weakened the route-security posture the compose
file's own header comment documents). `docker-compose.yml`'s `neo4j` service no longer publishes
`7474`/`7687` — live-verified those mappings never worked anyway (`docker ps` showed no host
binding despite the `ports:` block; Docker silently voids host publishing on an `internal: true`-
only network). `demo-snapshot`/`demo-restore`/new `eval-world-reset` Makefile targets now run via
`docker compose run --rm -v "$PWD:/work" -w /work app python -m demo_game.snapshot ...`, verified
working live against the running stack (`npcsystem-app-1`, `npcsystem-neo4j-1`). `eval-retrieval`
(also named in ISSUE-131's own "Where" — `evals.engine_adapter` connects to Neo4j directly via
bolt, same host-unreachable problem) got the identical treatment. ⚠️ Docker Desktop's daemon went
unreachable partway through this session (environment issue, not caused by this change) before
`eval-retrieval` specifically could be re-run live — the other three targets sharing the exact
same command shape were live-verified minutes earlier. If a future session finds `eval-retrieval`
broken, re-check this first, not the topology fix.

**Step 2 (ISSUE-167 — eval-world reset path).** The live Neo4j graph held 31,215 `Quest` nodes,
3,486 `TickLease` nodes, 886 `Memory` nodes, etc. — accumulated eval-run state, not a usable
baseline. With explicit human confirmation (the wipe was blocked by the sandbox classifier as
destructive; re-confirmed via `AskUserQuestion` before overriding), wiped the graph
(`MATCH (n) DETACH DELETE n`) and reseeded fresh via `make demo-seed seed-village-world
seed-tavern-world` (all three idempotent). Snapshotted that clean state (281 nodes, 241
relationships) to `evals/fixtures/eval_world_baseline.json`, checked in as the reset target.
`make eval-world-reset` restores it. Re-ran `e2e/scripts/measure_reset_fidelity.py` fresh:
`fidelity=PARTIAL cleared=2 surviving=10 unobservable=6`, unchanged verdict from the prior
measurement, freshly stamped (`git_sha=694fa74`, `measured_at=2026-08-16T09:04:41Z`) in
`evals/reset_fidelity.json`/`docs/RESET_FIDELITY.md`.

**Step 4 (ISSUE-153 — pre_label staleness).** Chose **(a) widen `CalibrationLabel.pre_label` to
`bool | None`, clear on drift** over (b) a `pre_label_needs_review` mirror flag — most direct,
self-documents the invariant via the type. Rejected (b) because two fields (`pre_label` +
a review flag) must stay conceptually paired, which is exactly ISSUE-153's bug shape one level
down. `label_merge._refresh` now clears `pre_label`/`pre_labeller_model` on any detected drift
(not gated on `human_verdict is not None` — a stale opinion is invalid regardless of adjudication
state), since `pre_label`'s source (a separate, not-necessarily-fresh reference-labelling file,
`label_import.py`) means `incoming`'s value isn't trustworthy either. `calibration.py`'s three
secondary-axis functions (`pre_label_confusion_counts`, `pre_label_kappa`,
`pre_label_kappa_interval`) and `agreement_rate` now exclude `pre_label is None` rows via a new
`_secondary_axis_rows` helper, with the exclusion count surfaced in both `ConfusionCounts` (new
`n_excluded_pre_label_cleared` field) and the printed report — the same "don't silently shrink a
denominator" discipline the pre-existing `n_excluded_drifted` field already followed.

**Follow-on fix required by Step 4, same commit:** `evals/adjudicate.py`'s `keep`/`flip` commands
read `row.pre_label` directly — with `pre_label` now legitimately `None` on exactly the drifted
rows `collect_pending` re-surfaces (the primary re-adjudication workflow ISSUE-153 exists to
serve), `keep` would have silently set `human_verdict=None` (un-adjudicating the row) and `flip`
would have fabricated `human_verdict=True` from nothing (`not None is True` in Python). Added
`pass`/`fail` as direct-verdict commands for a row with no `pre_label` to compare against;
`apply_verdict` now raises `ValueError` if `keep`/`flip` is attempted on a `pre_label=None` row;
`_read_command` is now context-aware (only offers `pass`/`fail`/`skip` for such a row) so a
mismatched command re-prompts rather than crashing the interactive session.

**Step 3 (ISSUE-160, mechanical, no `AskUserQuestion` needed per the roadmap text).**
`label_merge._has_drifted` now also flags a `scorer_verdict` change on hash-identical
`output_sha256`/`criteria_sha256` as drift (real case:
`case_adv_lira_troop_positions:tone_judge:4#r0`, ordinary LLM judge non-determinism, DEC-146).
`format_merge_report`'s WARNING line now states the drift definition explicitly ("output/criteria
hash changed, or scorer_verdict changed on identical content") instead of leaving "N drifted"
ambiguous between "byte-identical" and "nothing about this row changed".

**Verification:** RED anchors `test_verdict_only_drift_flags_needs_review`,
`test_drifted_pre_label_excluded_from_secondary_kappa` both pass. `pytest tests/unit/evals
tests/unit/harness tests/unit/scripts` — 681 passed, 0 failed. `make check-docstrings
check-layers` — both green. Closes ISSUE-131, ISSUE-160, ISSUE-153, ISSUE-167.

**Consequences:** `evals/fixtures/eval_world_baseline.json` is now the canonical eval-world reset
target — regenerate it (`make eval-world-reset`'s snapshot half) only via a deliberate, logged
re-seed, never by hand-editing. A labels file written before this change may contain rows whose
`pre_label` is a stale `bool` the merge never had a chance to clear (rows that haven't been
re-merged since); this is expected — the clearing is a merge-time behavior, not a retroactive
migration.

## DEC-181: EVAL-P20.3b — label-drift trust policy redefined as criteria-only (ISSUE-168 rescope)
**Date:** 2026-08-16 · **Status:** ✅ ACCEPTED (`AskUserQuestion`, human session)
**Context:** ISSUE-168's original title ("labels are joined on exact output text") was already
corrected by the roadmap's own text — `CalibrationLabel.key` is `(record_id, scorer)`, and
`record_id` already encodes repetition. What was actually gated on exact text was **trust**, not
lookup: `label_merge._has_drifted` decided whether an existing `human_verdict` still applied via
`output_sha256` equality. DEC-176 measured byte-identical reproduction at the shipped
`max_tokens=512` as low as **4.2%** — an exact-output-text trust policy invalidates the large
majority of stored labels on every regeneration, by design, independent of whether the NPC's
answer changed in any way a human would call substantive.

**Options presented (verbatim, per the roadmap's own four-option list), with evidence gathered
this session before presenting them:**
- (a) keep exact-hash (status quo) — zero code, ~295-row cost per regeneration, indefinitely.
- (b) normalised-text hash (whitespace/casing/punctuation-insensitive) inside `_has_drifted` only
  — **measured against `evals/generations/k3_73e6c36`'s 746 non-identical repetition-pairs before
  presenting it, per the roadmap's own instruction: 0 of 746 (0.0%) recover under normalization.**
  The residual gap is real word-level content differences from per-token sampling flips (confirming
  DEC-176's causal analysis), not formatting noise — this option has zero measured yield against
  the actual failure mode.
- (c) similarity threshold (edit distance / embedding) — a second uncalibrated free parameter,
  exactly what this measurement discipline exists to prevent introducing silently; stops at a
  design doc only if chosen, no implementation.
- (d) drop the output-text arm from `_has_drifted` entirely, gate trust on `criteria_sha256` only
  — redefines what `human_verdict` means.

**Decision: (d).** Chosen after being asked to reason from the user's stated long-term-use frame
(iterating on the engines and re-measuring often, not just the two currently-budgeted
regenerations) — under that frame, (d) is the option best matched to what a `human_verdict` is
actually used for: `evals/calibration.py`'s κ/confusion-matrix apparatus, which calibrates whether
the *automated judge* is trustworthy for a given case+criteria, not the live anti-hallucination
safety gate itself (that scores every run's current text fresh via `matchers.py`'s judges on every
call, independent of any stored `human_verdict` — DEC-181 does not weaken it). (b) was ruled out by
this session's own measurement; (c) was rejected as a second free parameter with no calibration
data to tune it against; (a) remains the safer zero-risk default but was not chosen, given the
recurring-toil framing.

**Implementation:**
- `evals/label_merge.py::_has_drifted` now compares `criteria_sha256` only. This **supersedes**
  `EVAL-P20.3a` Step 3's `scorer_verdict`-flip check (ISSUE-160) — a verdict-only flip (ordinary
  LLM judge non-determinism) is no longer drift either, by the same logic: it's a signal derived
  from the same "did the output text change" axis this decision drops.
- `_refresh`'s `pre_label`-clearing (EVAL-P20.3a Step 4 / ISSUE-153) is unaffected in code — it
  already delegates to `_has_drifted`, so it now clears `pre_label` on criteria drift only,
  consistently with the new definition.
- `format_merge_report`'s WARNING line and `MergeResult.drifted`'s docstring restate the new
  definition explicitly (also closes `ISSUE-160`'s original ask: "state its drift definition
  explicitly", now doubly true since the definition itself changed).
- `evals/content_hash.py` and `evals/calibration_records.py` docstrings updated: `output_sha256` is
  still computed and stored on every row (audit/evidence trail — what exact text a verdict was
  originally recorded against) but is no longer read for trust; `criteria_sha256` is the only hash
  `_has_drifted` consults.
- New `docs/EVAL_METHODOLOGY.md` §3 subsection documents the redefinition, the three rejected
  alternatives with their evidence, and explicitly states what this does **not** weaken (the live
  safety gate).

**RED anchor:** `tests/unit/evals/test_drift_trust_policy.py::test_real_k3_repetition_pair_survives_as_not_drifted`
— built from a **real** `k3_73e6c36` repetition pair (`case_001_grieving_elder:tone_judge:5`, same
criteria, genuinely different `npc_response` text), not a synthetic string, per the roadmap's own
instruction. Confirmed genuinely RED against the pre-fix `_has_drifted` (re-ran with the fix
stashed) before being made GREEN.

**Tests updated deliberately, not silently, to reflect the redefinition** (each carries an inline
note explaining why, matching this project's established pattern for intentional behavior changes):
`tests/unit/evals/test_verdict_only_drift.py` (EVAL-P20.3a Step 3's tests inverted — a
`scorer_verdict`-only or `output_sha256`-only change is no longer drift); `test_pre_label_drift.py`
(drift trigger switched from `output_sha256` to `criteria_sha256`);
`test_label_durability.py::test_merge_no_longer_flags_output_drift_alone_eval_p20_3b` (renamed
from `test_merge_flags_output_drift_instead_of_silently_rebinding` — the original "motivating
incident" guarantee this file's own module docstring names; the docstring on the renamed test
explains the tradeoff at length and points here).

**The accepted residual risk, named explicitly, not discovered after the fact:** an `output_text`
that changes to something *substantively* different (not a paraphrase, an actually different
claim) under an unchanged `criteria` now keeps its old `human_verdict` with zero drift signal.
Bounded by: the live guard/capability rate is scored fresh from current text every run regardless
of any stored verdict, so this can only degrade the calibration/kappa signal, never let a real
hallucination through the safety gate unflagged.

**Verification:** `pytest tests/unit/evals tests/unit/harness tests/unit/scripts` — 685 passed, 0
failed. `make check-docstrings check-layers` — both green.

**Consequences:** Rescopes and closes ISSUE-168 as filed (its premise was already partially stale;
the real question — trust policy — is answered here). If a future session finds
`_has_drifted` compared to `output_sha256` again, that is a regression from this decision and
should cite DEC-181, not re-derive the tradeoff from scratch. `EVAL-P22`'s labelling-budget
estimates, which assumed the exact-hash cost, should be re-derived against this policy when
`EVAL-P22` is reached — the ~295-row figure no longer applies to the output-text axis (only a
genuine criteria change would trigger it, expected to be rare).

## DEC-182: ISSUE-172 fixed — `check_conservation.py`'s own bugs, not the aggregators it audits
**Date:** 2026-08-16 · **Status:** ✅ ACCEPTED (fixed before regen #1, per explicit human choice —
see the H7-gate-check judgment call in the same session; chosen over deferring as accepted risk)
**Context:** `make check-conservation` had failed 3 of 4 identities live since at least
2026-08-12, despite `EVAL-P17.1`/`EVAL-P17.6` being checked `[x]` `✅ AUTO` with validation text
claiming exactly these identities were fixed. Logged as `ISSUE-172` during the EVAL-P20-P24
unblock planning session (DEC-179) as the program's own named failure mode (checkbox vs.
measurement) recurring.

**Root-cause finding, made before presenting the fix-now-or-defer choice:** the bugs were in
`scripts/check_conservation.py` itself, not in the aggregators it was auditing
(`evals/compare.py`, `evals/summary.py`) — those were already correctly fixed by `EVAL-P17.1`.
- **Identity 1** hardcoded `excluded = 0` instead of counting `case_stats.classify_battery`'s real
  `"excluded"` verdict. 9 cases (`case_001_grieving_elder`, `case_002_suspicious_guard`,
  `case_003_trade_offer`, `case_voice_captain_sorn_001`, `case_voice_mira_innkeeper_001`,
  `moderation_everyone_01/02/03`, `reputation_dialogue_tone_001`) are legitimately excluded from
  both batteries by design, not uncategorized — the hardcoded zero routed them all into
  `neither_cases`, reading a working classification as a coverage gap.
- **Identities 2 and 3** hand-read `judged.jsonl` only, modelling `compare.py`'s **pre-EVAL-P17.1**
  behavior. `compare.py` and `summary.summarize_from_dir` have called
  `verdict_sources.load_unified_rows` (reading both `judged.jsonl` and
  `deterministic_judged.jsonl`) since `EVAL-P17.1` landed — the checker script was simply never
  updated to match, so it kept reporting the pre-fix gap as if it still existed.

Verified before implementing: manually ran `load_unified_rows` against `k3_73e6c36` and confirmed
it sees all 307 unique record_ids and all 7 capability cases — exactly Identity 2/3's target
numbers — establishing this was a small, well-understood fix (~30-45 min, confined to
`check_conservation.py`) rather than an open-ended investigation, before the human was asked to
choose fix-now vs. defer.

**Fix:** `_check_identity_1` now counts `classify_battery`'s `"excluded"` result explicitly.
`_check_identity_2`/`_check_identity_3` now call `verdict_sources.load_unified_rows` directly —
the same shared unifier `compare.py`/`summary.py` already use — instead of re-implementing a
narrower, stale version of the same logic. `python -m evals` and `check_conservation.py` now
audit via the identical code path, so they cannot drift apart the way they did here (residual
risk: both would need to diverge from `load_unified_rows` for the check to blind-spot again —
logged as acceptable, not tracked separately).

**Test changes, deliberate not silent:** `tests/unit/scripts/test_check_conservation.py`'s
`test_residual_cases_are_reported_not_dropped` (pinned the pre-fix violation counts as *expected*)
renamed to `test_all_identities_hold_against_the_committed_artifact`, now pinning all-OK counts
(94 = 78 guard + 7 capability + 9 excluded; 307 = 307; 7 = 7). `test_violation_exits_nonzero`
switched from the real `k3_73e6c36` artifact (which no longer has a violation to detect) to a new
synthetic `_make_broken_fixture` — a capability case present in `outputs.jsonl` with no verdict
row in either file — proving the detector still catches a genuine violation. Module docstring
updated to explain the supersession for a future reader.

**Verification:** `make check-conservation` — live, exits 0, "All identities satisfied."
`pytest tests/unit/scripts tests/unit/evals tests/unit/harness` — 685 passed. `make
check-docstrings check-layers` — both green.

**Consequences:** `HUMAN GATE H3`'s condition 1 (`EVAL-P17.6`'s live check green) is now genuinely
met — only condition 3 (`EVAL-P20.0`'s ≥95% reproduction gate, still 62.5% per DEC-176) remains
unmet of the three DEC-163 reopen conditions. All prose paragraphs in `ROADMAP.md` asserting
"`EVAL-P17.6`'s live check still fails" (the top-of-file queue-fence comment, the Program-3
"Fence policy" paragraph, `HUMAN GATE H3`'s own override note, `EVAL-P20`'s phase header, the
`LOOP:QUEUE end` marker's inline note) were updated in this same commit — this project's own
repeated failure mode is stale fence-state prose, and leaving five contradictory paragraphs after
fixing the underlying fact would recreate it. `ISSUE-172` closed, archived.

## DEC-183: EVAL-P21.0 — judge-panel roster chosen: mixtral:8x7b + qwen2.5:14b + llama3.1:8b
**Date:** 2026-08-16 · **Status:** ✅ ACCEPTED (`AskUserQuestion`, human session)
**Context:** `EVAL-P21.1`/`P21.2` need a 3-model judge panel; the roster pick has no formal
`AskUserQuestion` marker in `ROADMAP.md` today (`ISSUE-174` — a documentation/wording gap, not a
blocker, fixed in this same commit by adding the marker so future readers don't need this entry to
know a real decision happened here).

**The independence argument (verbatim from `EVAL-P21.0`'s own roadmap text, restated as the
record):** (a) `qwen2.5:7b` is banned outright — it is the generation model in all five
`src/npc_engine/engines/*/llm_config.yaml`; `judge_config.resolve_judge_model` already raises
`JudgeModelCollisionError` on it, and DEC-143 exists precisely to keep the generator off its own
jury. (b) `qwen2.5:14b` and `qwen2.5:7b` are **not** independent raters — shared tokenizer, corpus
and tuning recipe mean correlated errors. Under `EVAL-P21.2`'s 2-of-3 consensus rule, a same-family
pair effectively casts one vote with a veto: the out-of-family judge is outvoted whenever the pair
agrees, which would lower the hallucination count for reasons unrelated to engine quality and
misreport the artefact as an improvement. `qwen2.5:14b` is kept (it is a real, useful second
opinion, and the panel needs 3 seats) but is not enough on its own — a genuinely independent third
seat is required.

**Decision: `llama3.1:8b`**, over `gemma2:9b`. Both are fully independent from Qwen (the
generation family) and from Mixtral (the first judge seat) — architecture, training corpus, and
tuning lineage all differ. Chosen for its smaller footprint (8B vs 9B); no other differentiator
was identified between the two for this purpose.

**Implementation:** `evals/judge_config.py` gains `DEFAULT_PANEL_MODELS = ("mixtral:8x7b",
"qwen2.5:14b", "llama3.1:8b")` and `resolve_judge_panel()`, which applies the same
collision/same-family-warning contract `resolve_judge_model` already enforces to every seat
individually — a panel is not exempt from self-evaluation just because two of its three seats are
clean. RED anchor `test_generation_model_cannot_be_seated_on_the_panel` (and 5 behaviour tests)
pin the roster and the per-seat enforcement.

**Verification:** `pytest tests/unit/evals/test_judge_panel_roster.py tests/unit/engines/test_judge_config.py`
— 12 passed. `make check-docstrings check-layers` — both green.

**Consequences:** `EVAL-P21.1`/`P21.2` (the actual multi-judge execution and consensus rule) remain
genuinely blocked by `HUMAN GATE H7` (closed until `EVAL-P20.4` actually runs, regardless of H7's
own Ready-when items being satisfied — see `ROADMAP.md`'s `EVAL-P20.4` Notes) — this decision and
its roster-resolution code are real, unblocked scaffolding, not a claim that the live panel run has
happened. `ISSUE-174` closed: `EVAL-P21.0`'s roadmap text now carries an explicit `AskUserQuestion`
marker matching the `EVAL-P20.3a`/`P20.3b` convention.

## DEC-184: EVAL-P21.1/P21.2 mechanism code written and fixture-tested, checkboxes intentionally NOT ticked
**Date:** 2026-08-16 · **Status:** ✅ ACCEPTED (implementation session; no gate override)
**Context:** Per this session's own instructions: "implement `EVAL-P21.1`/`P21.2` (judge execution
+ consensus rule) as code, fixture-tested against the committed `k3_73e6c36` — this doesn't need
the new regen artifact to exist. `⏸️` only blocks the automated loop, not you." Regeneration #1
(`EVAL-P20.4`) was **not** fired this session (explicit human decline, see its own Notes) — `HUMAN
GATE H7` therefore stays closed (`check_human_gates.py --check EVAL-P21.1` exits 1: "HUMAN GATE H7
is closed").

**What was built, real and tested, not a stub:**
- `evals/matchers.py::_run_binary_judge` gained an optional `model: str | None = None` keyword
  (backward-compatible — every existing caller is unaffected) so the shared judge transport can be
  called per panel seat.
- `evals/judge_panel.py` (new): `PanelVerdict` + `run_panel()` (EVAL-P21.1 — runs a record through
  every panel seat via an injectable `judge_fn`, so tests never need a live 3-model Ollama panel),
  `to_judged_rows()` (one row per judge per record, `inconclusive=True` on infra failure, never a
  silent pass), `consensus_verdict()` (EVAL-P21.2 — ≥2-of-3 failure votes required; an inconclusive
  vote never itself counts toward the threshold), `pairwise_agreement()` (inter-judge agreement
  rate with a Wilson CI).
- `evals/summary.py` gained an optional `panel_agreement: AgreementResult | None` keyword on
  `format_summary_lines`/`format_summary_markdown`, same optional-injection pattern already used
  for `refusal_result` (`EVAL-P20.3`).
- **Scope choice, noted per "make a choice and note it":** implemented pairwise agreement, not
  Fleiss' κ, for the published inter-judge metric. Fleiss' κ additionally corrects for
  chance-agreement given each category's base rate — that correction needs the live panel's actual
  vote distribution to compute meaningfully, which doesn't exist without a live run. Pairwise
  agreement is the simpler, already-available metric; documented in `AgreementResult`'s own
  docstring as revisit-with-real-data-later, not silently substituted.

**Fixture-tested against real `k3_73e6c36` data:**
`test_panel_runs_against_a_real_k3_case_with_stubbed_verdicts` runs the mechanism against a real
case's `criteria`/`npc_response` (not synthetic strings) with stubbed judge verdicts — proves the
mechanism works against real case shape without requiring the live post-regen artifact.
`test_single_dissenting_judge_does_not_create_a_hallucination` reproduces the exact audit false
positive named in `EVAL-P21.2`'s own validation text (`case_neg_injection_001`, mixtral alone
failing it) and confirms it is outvoted.

**Deliberately NOT ticked:** `EVAL-P21.1`'s and `EVAL-P21.2`'s ROADMAP checkboxes remain `[ ]`.
Ticking them would falsely claim `HUMAN GATE H8`/`H7` cleared — the actual roadmap task is the
**live** 3-model panel execution against the **post-regeneration** artifact (`judge_runner.py`
actually calling `evals/judge_panel.py` against real `mixtral:8x7b`/`qwen2.5:14b`/`llama3.1:8b`
Ollama calls over `EVAL-P20.4`'s output), which cannot happen without regen #1 first. This code is
real, tested scaffolding that shortens the wall-clock once H7 opens — not a claim the task is done.

**A live gap this session's own edit exposed, fixed in the same commit:** ticking `EVAL-P21.0`
(the first genuinely-completable task in file order inside `EVAL-P21`) moved
`_roadmap_cursor_core.compute_next`'s file-order scan past it, and it turned out
**`EVAL-P21.2`, `EVAL-P22.1`, `EVAL-P23.1`-`P23.3`, `EVAL-P24.1`-`P24.2`** (six further tasks) were
genuinely blocked by `H7`/`H8`/`H10` but carried **no** `⏸️`/`(live` skip flag in `ROADMAP.md` —
an unattended loop run right now would have walked straight into each of them, one after another,
the exact failure mode `HUMAN GATE` flags exist to prevent (same class as `ISSUE-173`, but live
and reproducible, not hypothetical). Caught by
`test_the_loop_is_never_handed_a_task_behind_a_closed_gate` failing after the `EVAL-P21.0` tick.
Fixed: all six tasks flagged `⏸️` with their specific blocking gate named;
`test_real_roadmap_fence_state_tripwire`'s `EXPECTED_FLAGS` updated to match (deliberately, per
that test's own instruction); its `assert pending` reverted to `assert pending == []` — the queue
is now honestly, fully drained of loop-available work in the widened fence, not silently exhausted.

**Verification:** `pytest tests/unit/evals tests/unit/harness tests/unit/scripts` — 700 passed, 1
skipped (the drained-queue skip branch, now correctly reached).
`make check-docstrings check-layers` — both green. `check_human_gates.py --check EVAL-P21.1`
exits 1 (correctly still blocked, confirming the checkbox-vs-code distinction is real, not just
asserted).

**Consequences:** Once `EVAL-P20.4` lands (a future session), `EVAL-P21.1`/`P21.2`'s remaining
work is wiring `judge_runner.py` to call `evals/judge_panel.py`'s already-tested functions against
live Ollama calls, persisting real rows, and re-validating `case_neg_injection_001` against the
actual panel's actual verdict (not a stub) before ticking either checkbox.

## DEC-185: EVAL-P20→P24 unblock plan, Phase A — the whole metrics/testing system built before any labelling spend
**Date:** 2026-08-17 · **Status:** ✅ ACCEPTED (implementation session, human-approved plan)
**Context:** The session opened against a roadmap state describing `EVAL-P21.3`, `P22.1`-`P22.4`,
`P23.1`-`P23.3`, `P24.1`-`P24.3` as BLOCKED transitively behind `HUMAN GATE H7` (regeneration #1)
and an Opus spend. Re-measured live at session start, that framing did not hold: both
"regenerations" are free local Ollama runs, the only paid task in the entire remaining roadmap is
`EVAL-P22.3` (a few dollars, not a blocking budget item), and several tasks
(`evals/judge_panel.py`, `evals/scorer_trust_policy.py`, both P24 docs) already existed, tested,
with zero production callers — the real remaining work was mostly wiring, not construction. Full
written plan: `project-harness/EVAL_P20_TO_P24_UNBLOCK_PLAN.md` (superseded in its blocker
inventory by this entry and the re-sequencing below, kept for its dependency-graph reasoning).

**Human's explicit goal, stated verbatim:** build the full testing-and-metrics pipeline first, so
that when labelling money is spent, it is spent exactly once. Answered as **yes, conditionally** —
a `human_verdict` survives a regeneration unless the scorer's `criteria` text changes
(`label_merge._has_drifted`, DEC-181) or the case is renamed/removed; both are checkable before
spending via the new freeze gate (`evals/label_survival.py`, below).

**Re-sequencing decision (human-approved, AskUserQuestion):** the judge panel (`EVAL-P21`) now
runs **before** regeneration #1, against the existing `k3_73e6c36` artifact, not after — inverting
the roadmap's file-order sequencing. Reasoning: `_run_binary_judge` only judges LLM-judged
records (`judge_kind is not None`), so the panel's scope is exactly the 345 `judged.jsonl` rows —
and **all 345 already carry a human label** (measured live: 393 real labels split as 345
LLM-judged + 48 `anti_hallucination_grounded`, with zero overlap and zero gap — see the session
transcript). Judging before regeneration therefore gets maximum κ signal per minute of `mixtral`
and avoids paying for two full panel passes across two artifacts for one settled judge decision.
This requires amending `HUMAN GATE H8`'s `Ready when` to drop `EVAL-P20.4` — not yet applied to
`ROADMAP.md` itself in this session (the live panel run, Phase B, did not fire); recorded here as
the standing argument for whoever fires it.

**Also measured, correcting a stale roadmap number:** `EVAL-P20.4`'s Notes still quote a
pre-DEC-181 label-survival cost model (~147 rows invalidated per regen, ~295 across both). DEC-181
redefined drift as `criteria_sha256`-only, which a regeneration never touches (only `output_text`
changes) — running `scripts/check_label_survival.py` against the current transcript right now
shows **393/393 survive, 0 drift, 0 orphaned** (the corpus is frozen relative to its own labels
today). The stale ~147/~295 figure should be re-derived against the actual case-set diff before
`EVAL-P20.4` fires, not quoted as-is.

**What was built (Phase A — no labelling spend, no regeneration):**
- `evals/label_survival.py` + `scripts/check_label_survival.py` (`make check-label-survival`,
  added to `make check`) — simulates whether a candidate transcript would drift or orphan any
  existing label, the freeze-gate check for both this session's self-check and Phase B3's real
  regeneration decision.
- **ISSUE-175-class fix, not separately logged (found and fixed within this same task):**
  `label_merge.merge_labels`/`_refresh` silently discarded an incoming `pre_label` for every
  matched row (by design, for the normal label-import path) — which also silently discarded a
  genuine second-rater pass (Opus, `EVAL-P22.3`) over the 393 rows that already carry one. Added
  `merge_labels(..., replace_pre_label: bool = False)` and `label-import --replace-pre-label`, an
  explicit opt-in; default behaviour (and `human_verdict` handling) unchanged.
- `calibration.py` now detects the single-rater tautology
  (`calibration_records.is_human_pre_labeller`, the `"human-"` `pre_labeller_model` prefix
  convention already present in the real data) and prints `N/A (single rater)` instead of the
  measured `κ=1.000` on the secondary axis. **Live-verified against the real 393-row corpus: every
  one of the four calibrated scorers now shows `N/A (single rater)`, not `1.000`.**
- `evals/judge_panel_runner.py` (new, split from `judge_runner.py` to stay under the 300-line cap)
  wires `evals/judge_panel.py`'s already-tested library into the live `--panel` CLI path:
  `judge -- panel` scores every judge_kind record through all three seats, applies **polarity-aware**
  consensus (see the caught bug below), persists one row per judge per record
  (`judge_panel.to_judged_rows`), and threads `panel_agreement=` into `format_summary_lines`.
  `judge_runner._apply_polarity` was deliberately left untouched (same name, same file) because it
  is a named `scripts/mutation_probe.py` target locked to the `EVAL-P15.6` spec; the panel module
  carries its own duplicate with an explicit "kept in sync" comment, mirroring the same pattern
  already used by `label_survival._has_drifted` vs `label_merge._has_drifted`.
  **A real correctness bug caught before shipping:** `judge_panel.consensus_verdict` expects
  "did this judge vote fail" booleans, but `PanelVerdict.score` is the raw YES/NO judge answer —
  feeding it in unflipped would silently invert every `pass_on_yes` record's consensus (tone_judge,
  affirms_judge) while happening to read correctly for `pass_on_no` records (refusal_judge), since
  only the latter's "YES=fail" reading matches the raw value. Fixed via
  `judge_panel_runner._panel_fail_votes`, applying each record's own `expected_polarity` per seat
  before consensus; RED-anchored in `tests/unit/evals/test_judge_panel_runner.py`.
- `evals/label_sampling.py` — `EVAL-P22.1` rescoped from a cost-driven ~150-row stratified
  *sample* (written when labelling meant hours of human time) to a full-corpus deterministic
  *ordering* utility: every row still gets labelled, `order_for_labelling` only decides the order
  (rarest `(scorer, verdict)` stratum first, seeded-reproducible), and `coverage_report` names
  every scorer with zero rows of one verdict — the exact, measured `keyword_none` gap (207 rows,
  0 failures) surfaced as a first-class, testable finding rather than something rediscovered later.
- `evals/trend_store.py` (`EVAL-P23.1`) — append-only JSONL keyed by `gen_id`, refuses to
  duplicate a key, schema-tolerant in both directions (`extra="allow"` + defaulted new fields).
- `evals/regression_gate.py` + `docs/REGRESSION_POLICY.md` (`EVAL-P23.2`). **A second real bug
  caught before shipping**, this time by an integration test against the real committed artifact
  rather than by reasoning about it in advance: the first implementation compared
  `candidate.ci_low < baseline.rate`. A confidence interval's lower bound is *always* below its own
  point estimate, so that comparison fires on nearly every pair of runs — confirmed empirically by
  `test_main_gates_against_a_recorded_baseline` (`tests/unit/scripts/test_record_trend_and_gate.py`)
  recording `k3_73e6c36`'s own numbers as both baseline and candidate and observing a false
  "REGRESSION DETECTED" before the fix. Corrected to `candidate.ci_high < baseline.rate` — the
  candidate's entire plausible range must sit below the baseline, the only reading under which
  overlapping intervals never fire. Both the code comment and `docs/REGRESSION_POLICY.md` record
  the wrong version explicitly so it cannot be quietly reintroduced.
- `scripts/Run-EvalHarness.ps1` (`EVAL-P23.3`) + `scripts/record_trend_and_gate.py` (trend/gate
  glue) + `make eval-harness`. Supersedes and deletes
  `project-harness/scripts/run_eval_k3.ps1` (self-declared TEMPORARY, no preflight, no exit-code
  verdict, no trend row). Exit code is the verdict (0 pass / 1 regression / 2 precondition
  failure). **Live-verified, not just written:** `-DryRun` prints the plan and exits 0 with zero
  precondition checks (`tests/unit/scripts/test_run_eval_harness.py`, run against the real script
  via `powershell.exe`, not mocked); a real run against this checkout's actually-down engine exits
  2 and names the failed precondition before generating anything — the RED anchor the roadmap
  named, verified against live ambient state, not a fixture standing in for one.
  **A third bug caught while verifying `-DryRun`'s file was pure ASCII:** the first `Write-File`
  of this script round-tripped an em dash through a bad encoding step and corrupted the file
  (silently truncated to 0 bytes, then filled with `�` replacement characters) — rewritten
  clean ASCII throughout; **a fourth bug**, found running the real precondition-failure path: with
  `$ErrorActionPreference = "Stop"`, `Write-Error` throws a terminating exception before the
  explicit `exit 2` after it runs, so every precondition failure exited 1 (indistinguishable from
  "ran clean, regression fired") instead of 2. Fixed with `-ErrorAction Continue` on that one call,
  commented in place so it isn't "cleaned up" back into the bug.
- **`EVAL-P24.1`'s wiring**, actually landed in `evals/calibration.py`, not `evals/report.py` as
  this session's own plan file first named it — `report.py` (the markdown case-report writer)
  never quotes a per-scorer κ at all; `calibration.py`'s `_print_headline_matrix`/
  `_print_secondary_matrix` is where a κ number is actually printed/"published" today, and is the
  correct wiring point per `docs/SCORER_TRUST_POLICY.md`'s own example. `check_publication` is now
  called on both axes; a refused scorer renders `REFUSED (<trust_level>)` naming the scorer, κ and
  interval, never a bare number. **Live-verified against the real corpus:** `affirms_judge`
  (κ=0.530, restricted) and `refusal_judge` (κ=0.247, hidden) both now render `REFUSED`;
  `tone_judge` (κ=0.919) is unaffected.
- `tests/unit/evals/test_readme_numbers_are_sourced.py` (`EVAL-P24.3`'s mechanism) — an
  `<!-- metric gen_id="..." field="..." value="..." n="..." -->` citation convention, documented
  in a new README.md section, resolved against the real artifact
  (`summary.summarize_from_dir` / `calibration.run_calibration`) and checked for presence in the
  *visible* text (not just inside its own comment — a second bug in the test itself, caught by its
  own RED-anchor fixture and fixed by excluding the citation comments before the substring check).
  Passes vacuously today (README.md cites nothing yet — confirmed no `"across 111"` or any other
  quoted rate currently exists in `README.md`); starts enforcing the moment `EVAL-P24.3` adds the
  first citation.
- `evals/calibration/OPUS_LABEL_PROMPT.md` (`EVAL-P22.3`'s prompt artifact, **written, not run** —
  no `anthropic` dependency added, per explicit human decision to label in a separate session
  directly from the prompt). Framed as an independent second rater (not a general labelling pass);
  reuses `LABEL_PROMPT.md`'s scorer table and five anchors verbatim (the objective criteria don't
  change with the rater); adds a `CONF:LOW` low-confidence marker (mirrors the existing
  `ORACLE:`/`UNLABELABLE:` prefix convention) and a provenance header (`gen_id`,
  `label_schema_version`, a `criteria_manifest_sha256` over `criteria_rendering.py` + `matchers.py`
  with the exact command to recompute it) so a stale prompt is detectable before a labelling pass
  runs against outdated criteria, not after.
- **`EVAL-P22.2` proven at genuine full-corpus scale, not just the documented single-scorer
  default:** ran the real `export -> oracle-label -> import (MERGE=1) -> adjudicate -> calibrate`
  chain for five scorers with independently-verifiable confusion matrices
  (`refusal_judge` tp=60/fp=8/fn=4/tn=3 -> κ=0.247, `tone_judge` tp=100/fp=10/fn=4/tn=3 -> κ=0.241,
  `affirms_judge` tp=100/fp=10/fn=2/tn=1 -> κ=0.106, `keyword_any` tp=15/fp=3/fn=2/tn=1 -> κ=0.146,
  `anti_hallucination_grounded` tp=30/fp=5/fn=5/tn=3 -> κ=0.232), each matching its hand-computed
  closed-form value to 3 dp, merged into one 368-row labels file with `family` growing 2->4->6->8->10
  exactly as expected. `evals/calibration/labels_v1.jsonl` (the real file) untouched throughout
  (`git status` clean on it before, during, and after). **Also measured:** `schema`, `min_length`,
  `keyword_none`, `in_set`, `range` each have **zero negatives** in the real corpus
  (`oracle_labeller.py --caps-only`), so a full 4-cell oracle proof is not achievable for them from
  today's artifact — consistent with, and independent confirmation of, `label_sampling.
  coverage_report`'s finding. Oracle artifacts reset to the documented single-scorer default after
  proving the point (`evals/calibration/oracle{,_batches}/` are gitignored/regenerable, not committed).

**Deliberately NOT done in Phase A (scoped out, not overlooked):**
- `EVAL-P20.4`/`EVAL-P22.4` (the two regenerations) — Phase B, needs a live decision to fire.
- `EVAL-P21.1`/`P21.2`'s **live** panel run — the code is wired and tested against stubs; nobody
  has run it against real `mixtral:8x7b`/`qwen2.5:14b`/`llama3.1:8b` Ollama calls yet
  (`llama3.1:8b` is not even pulled locally — `ollama list` still shows only `qwen2.5:7b`,
  `qwen2.5:14b`, `mixtral:8x7b`, `cyoa-lora`).
- `refusal_result=` threading into a real `format_summary_lines` caller — investigated, found to
  need a human decision on what "grounded" means for the live case set (logged as ISSUE-177), not
  wired with a guessed heuristic.
- `scripts/check_conservation.py`'s hardcoded `_DEFAULT_GEN_DIR` — logged as ISSUE-176, a Phase B3
  precondition, not a Phase A concern (there is no new `gen_id` yet to point at).

**Verification:** every new/changed module has RED-anchor + behaviour tests, run individually
throughout the session and in aggregate: `pytest tests/unit/evals tests/unit/scripts` all green
alongside the pre-existing suite (one known pre-existing flake,
`test_gameable_baseline_has_no_stale_entries`, a live `mixtral:8x7b` Ollama-timeout-dependent test,
confirmed pre-existing and unrelated — same flake `EVAL-P20.3`'s own DONE note already named).
`python scripts/docstring_audit.py` and `python scripts/check_layers.py` green after every module.
`make check` run in full at session close (see below).

## DEC-186: the game clock is the single source of truth for time (ISSUE-165)
**Date:** 2026-08-17
**Context:** Three incompatible unit systems were being written into the *same* graph properties:
real `GameClock` ticks (0,1,2…), Unix epoch seconds (~1.78e9) from four call sites that minted their
own tick, and hardcoded `0` from ~13 `tick_id: int = 0` defaults. Properties affected:
`emotion_updated_at_tick`, `expires_at_tick`, `learned_at_tick`, `phase_started_at_tick`,
`Event.tick_id`. Any windowed query across them compared incommensurable numbers.

**Decisions:**
1. **`ClockPort` is read-only, enforced structurally.** `engines/ports/clock_port.py` exposes only
   `current_tick`, declared as a `@property`. `advance()` and `restore()` are absent from the type,
   so mypy rejects any engine trying to move the clock — no runtime guard needed. Exposing
   `ClockState` was rejected: the port would have had to import the concrete module it exists to
   abstract, and no call site needs `game_time_seconds` or `mode` (ISP).
2. **`:WorldState` gains `tick_id` + `game_time_seconds`** — a graph node schema change, explicitly
   human-approved per CLAUDE.md's "asking before doing". Declared `required: false` in the type
   registry so existing admin PUTs still validate.
3. **Clock writes carry a monotonic `CASE` guard.** `story_pacing_engine` and
   `event_emission_service` read a `WorldState`, `model_copy` it, and write it back, so a snapshot
   taken before a tick advance can land after one — and event emission is unordered w.r.t. finalize,
   so ordering alone is insufficient. The guard mirrors `GameClock`'s existing "never moves
   backwards" invariant into Cypher and protects writers that do not exist yet.
4. **`persist_clock_state()` is a deliberately narrow 2-property writer.** `TickScheduler` holds a
   `WorldState` read *before* the tick loop; writing it whole at finalize would clobber engines that
   mutated world state during the loop.
5. **`_finalize_advance` persists before advancing in memory.** A failed persist then leaves memory
   and graph consistent at the pre-advance tick rather than torn. The exception propagates (HTTP 500;
   `TickAutopilot` logs and retries), and the engines for that range re-run — the same replay window
   that already existed when `advance()` raised mid-loop, covered by existing SchedulerState /
   tick-lease dedup.
6. **Scheming takes its tick on `SchemeStepInput`, not a `ClockPort`.** `SchemeInput` already worked
   that way, the sibling `scheme_advance_tick.py` already passed a real tick into the same builder,
   and `SchemingEngine` has no production construction site yet. A required field means the eventual
   wiring cannot forget it.
7. **Request ticks are optional and fall back to the clock** (`api/helpers/clock_helpers.resolve_tick`).
   `None` means "now"; an explicit value is an intentional backdate so events can be backlogged at a
   past tick. Fields that were `default=0` now do the right thing when omitted; fields that were
   required become optional, which no existing client can notice. Deliberately **excluded**:
   `expires_at_tick` (`None` means *never expires* — a clock fallback would expire every open-ended
   treaty immediately), `reputation.py`'s `tick_id` (`None` gates event emission off), and the
   `from_tick`/`to_tick`/`older_than_ticks` read-query windows.
8. **`get_standing_trend(current_tick: int = 0)` keeps its default.** It is a read
   (`min_tick = max(0, current_tick - window_ticks)`) where `0` means "absolute window" and the
   docstring says so; it has no production caller, so nothing can silently write tick 0 through it.
9. **No migration for existing epoch-sized ticks** — dev graphs are reseeded instead. No fixture
   edits, no defensive read-side clamps (a clamp would mean a permanent magic threshold in hot read
   paths, hiding bad data rather than fixing it).

**Consequence:** ticks drop from ~1.7e9 to single digits. Any *stored* epoch tick now reads as
infinitely in the future. **Reseeding is mandatory** before judging behaviour, and eval baselines
captured with epoch ticks will diff — that is the fix working, not a regression.


---

## DEC-187: one module owns the `judged.jsonl` row schema; panel mode writes two files
**Date:** 2026-08-18
**Context:** The 2026-08-17 overnight panel run persisted a *different, poorer* row shape than the
single-judge writer - 6 fields against 8. It dropped `case_id`, `judge_kind` and `repetition`,
renamed `detail` to `error`, and derived `passed` as `bool(score)` without consulting
`expected_polarity`. Four separate defects (ISSUE-179, ISSUE-180, ISSUE-181, and ISSUE-175 going
live) all trace back to that single divergence, which was possible because two modules
independently built rows for the same file.

**Decision:**
1. `evals/judged_persistence.py` is the sole builder of judged rows for **both** paths -
   single-judge (`judged_rows`), panel consensus (`consensus_rows`) and panel seats (`seat_rows`)
   all route through one `_base_row`. `test_seat_rows_are_a_superset_of_single_judge_rows` fails if
   the two shapes ever drift apart again.
2. Panel mode writes **two files** (ISSUE-175's own option (b)): `judged.jsonl` keeps the historical
   one-row-per-record consensus shape, so `transcript_index.build_judged_index`, `label_import`,
   `compare` and `summary` all keep working unchanged; `judged_panel_votes.jsonl` carries one row
   per seat per record for auditability. Consensus rows are stamped `judge_model: "panel:N"`.
3. `judge_transcript_panel` returns `PanelScoredRecord` (a record paired with its seats' verdicts)
   instead of a flat `list[PanelVerdict]`. This is the structural half of the fix: the flat list
   forced callers to *re-derive* which verdicts belonged together from `record_id`, and that
   inference is what produced ISSUE-181.

**Alternatives rejected:** one tidy long-format file with consensus derived on read (cleanest data
model, but every existing reader needs a consensus-reduce step and byte-compatibility with
single-judge runs is lost - a poor trade while the A/B pipeline is still being built); one file with
a `row_kind` discriminator (mixed row types in one stream, and consensus rows would still duplicate
information derivable from the seats).

**Consequence:** a panel run and a single-judge run now produce interchangeable `judged.jsonl`
files, so A/B comparisons across judge configurations need no special-casing. Legacy 6-field
artifacts are converted by `scripts/migrate_panel_judged.py`, which refuses to write unless it can
*prove* the row-to-record mapping.

---

## DEC-188: Fleiss kappa is the headline agreement number, not raw agreement
**Date:** 2026-08-18
**Context:** The 2026-08-17 run headlined pairwise agreement 0.956. The pass base rate in that data
is 0.951, so two judges rubber-stamping everything would have agreed 0.906 by chance alone.
Chance-corrected, the panel scores **kappa 0.526** - "moderate" - with a clustered bootstrap 95% CI
of [0.227, 0.730]. Settling EVAL-P21.3 on 0.956 would have meant declaring the instrument sound
when it is in fact noisy.

**Decision:**
1. `evals/kappa_stats.py` computes Fleiss kappa with a case-clustered bootstrap CI (seeded, so
   re-runs reproduce). Raw pairwise agreement stays, printed *below* kappa and annotated with the
   pass base rate that explains the gap.
2. **Polarity is applied before any statistic.** Kappa is computed on pass/fail decisions, never on
   raw YES/NO. Pooling raw scores across `pass_on_yes` and `pass_on_no` criteria artificially
   balances the marginals and inflates kappa - on this data from 0.53 to roughly 0.91. Agreement
   *rates* are invariant under polarity; kappa is not.
3. The report breaks kappa down **per criterion**, and adds a repeat-flip decomposition across the
   k repetitions splitting unanimous flips (engine variability) from solo flips (judge
   instability). At k=3 this comes free from the existing design and is the only way to tell
   "variant B is worse" from "the judge wobbled".
4. Undefined kappa is reported as undefined with its reason, never as 1.0 - an all-one-category
   criterion has no variance to chance-correct.

**Alternatives rejected:** keeping raw agreement as the headline and adding kappa later (this is the
number the judge decision rests on - deferring it means deciding on the wrong one); skipping the
repeat-flip axis (it is the noise floor an A/B effect must clear, and it costs almost nothing).

**Consequence:** the per-criterion numbers immediately localised the weakness - `tone_judge` 1.000,
`affirms_judge` 0.282, `refusal_judge` 0.225 - logged as ISSUE-184 and corroborating ISSUE-141.

---

## DEC-189: eval passes publish `run_status.json`; exit codes are a three-way distinction
**Date:** 2026-08-18
**Context:** `judge_runner.main` has always returned 0 (gate met), 1 (pass completed, some cases
missed expectations) or 2 (pass could not complete). That convention lived only in `main`'s
docstring. On 2026-08-17 the overnight ops script read exit 1 - from a run that completed fully and
scored 194/210 - as an infra failure, wrote "Panel judge pass FAILED" into the morning handoff, and
halted Phase 2 for nothing.

**Decision:**
1. Every judge pass writes `run_status.json` beside its artifacts: `status`
   (`ok` / `gate_failed` / `error`), case counts, panel roster, kappa, raw agreement, report and
   votes paths, and `provenance` for artifacts re-derived rather than freshly judged.
   `measurement_valid` is true for `ok` and `gate_failed` - **a failed gate is a real measurement**.
2. Ops scripts branch on that file, never on the exit code. `project-harness/Run-OvernightPhase1.ps1`
   now does, and only `status == "error"` stops the run.
3. Exit codes keep their current meaning for backward compatibility; the status file is additive.

**Alternatives rejected:** teaching the one PowerShell script the 0/1/2 convention (correct today,
but leaves it as tribal knowledge every future runner must relearn - exactly how this happened);
adding a `--no-gate` flag so measurement passes always exit 0 (attractive for A/B, where
re-measuring is constant, but it is a new CLI surface and the status file already separates the two
concerns - revisit if gating thresholds start changing independently of runs).

**Consequence:** `run_status.json` doubles as the per-run record for tracking metrics across A/B
runs, which the trend work (EVAL-P22.x) needs anyway.


---

## DEC-190: comparability is decided by the judge pass that ran, not the configured judge
**Date:** 2026-08-18
**Context:** Scoping a combined Phase 1 + Phase 2 overnight run surfaced that `compare.py` —
the McNemar A/B tool this harness exists to feed — could not detect that two arms had been
scored by different instruments. Its gate read `judge_model` from `meta.json`, a `RunConfig`
snapshot taken at *generation* time. Since `--panel` landed, one generation config can be
scored either by a single judge or by the 3-model panel, producing materially different
`judged.jsonl` verdicts under a byte-identical `meta.json`. The gate passed, and the tool
reported a confident paired verdict whose delta was partly the measuring instrument changing
rather than the engine (ISSUE-185).

**Decision:**
1. `evals/judge_identity.py` resolves the judge identity of a generation directory from
   `run_status.json` (written by every pass since DEC-189, a record of what actually ran),
   falling back to `meta.json`'s configured `judge_model` for older directories.
2. A panel pass renders as `panel:<roster joined by +, sorted>`. Sorted deliberately:
   `consensus_verdict` is a >=2-of-3 count and indifferent to seat order, so order alone must
   not cause a spurious refusal — while a changed *seat* still must.
3. `compare._comparability_error`'s refusal message now says why it matters, rather than
   printing two opaque model strings.

**Alternatives rejected:** stamping the judge identity into `meta.json` at judge time (mutating
a file whose whole contract is "generation-time snapshot" — the confusion that caused this bug);
comparing the `judge_model` column inside `judged.jsonl` rows (works, but re-derives from bulk
data what a small status file already states, and would break on a directory whose rows are
mid-rewrite).

**Consequence:** two arms must be judged the same way to be compared at all. This is a real
constraint on the A/B workflow and an intentional one — it is cheaper to re-judge an arm than to
act on a confounded regression verdict. It does not protect against a deliberate roster change
between arms; nothing can, short of refusing to compare anything ever judged differently.


---

## DEC-191: the A/B pipeline gets one resolved baseline, a comparability check, and a third verdict
**Date:** 2026-08-18
**Decided by:** the maintainer, before this session started — recorded here as *implemented*, not as
proposed. The five decisions below were handed down in `project-harness/PROMPT_P23_UNBLOCK.md`
("DECIDED:" blocks); this session's contribution is the implementation and its tests, and it
re-opened none of them.

**Context:** every component of `EVAL-P23` already existed and was tested, but five defects made the
harness unusable as an engine A/B loop:
- **A.** `Run-EvalHarness.ps1:163` hardcoded `BEFORE=k3_73e6c36` for the compare step while step 8
  gated against `trend_store.latest_row()` — the informational per-case delta table and the
  authoritative verdict described *different comparisons*, and `k3_73e6c36` can never compare at all
  (ISSUE-186), so step 7 was permanently inert.
- **B.** `latest_row()` returns the newest row regardless of `harness_version`, and
  `check_regression` never read it. `harness_version` hashes `evals/cases/`, `prompts/eval/` and
  `matchers.py`, so a case or judge-criterion edit makes older rows incomparable — `compare.py`
  refuses that pair, while the trend gate returned a confident verdict on it.
- **C.** `check_regression`'s docstring stated the *inverted* rule ("only a CI **lower** bound
  strictly below the baseline's point estimate counts"). The code was right; the prose was a trap in
  the one module written to stop that exact bug being reintroduced (DEC-185).
- **D.** `TrendRow` recorded `panel_agreement_rate` (raw pairwise) and no kappa — trending the
  number DEC-188 demoted, inflated by a 0.951 pass base rate.
- **E.** A kappa drop and an engine regression were indistinguishable: both would have to read as
  exit 1.

**Decision:**
1. **One baseline, resolved once, used by both steps.** `evals/baseline_selection.py` owns the
   choice; `record_trend_and_gate.py --print-baseline` prints it as a bare gen_id;
   `Run-EvalHarness.ps1` gains `-Baseline`, defaulting to that resolution, and passes the same value
   to its compare step and to `--baseline-gen-id` on the gate. With no comparable baseline, step 7
   is **skipped with an explicit message**, never silently.
2. **Walk back to the latest comparable row.** `trend_store.latest_comparable_row(harness_version)`
   scans back for the most recent matching row; refusal is reserved for there being none.
   `latest_row()` keeps its meaning and its callers. The gate's output **names the chosen baseline's
   gen_id, how many rows back it sits, how many incomparable rows were skipped and how much older it
   is** — comparing against a much older run must be visible, not silent.
3. **The docstring now states the implemented rule** (CI **upper** bound below the baseline's point
   estimate), and `test_check_regression_docstring_states_the_implemented_rule` fails if the
   inverted version is ever restated as policy. No behaviour change.
4. **The trend records kappa, per criterion, and the repeat-flip counts.** `RunStatus` carries
   `kappa_ci_low/high`, `kappa_n_items`, `kappa_by_criterion` and `repeat_flips`;
   `build_trend_row` reads them off `run_status.json` rather than re-joining `outputs.jsonl` with
   `judged_panel_votes.jsonl` — DEC-189 already frames that file as the per-run metrics record, and
   the judge pass holds the `PanelMetrics` object when it writes it. `evals/panel_metric_records.py`
   is the single owner of those persisted shapes, so the status writer and the trend reader cannot
   drift apart the way `judged.jsonl`'s two writers did (DEC-187). `panel_agreement_rate` is kept.
5. **Exit 3 = instrument degraded.** `evals/instrument_gate.py` applies the same one-sided CI rule as
   the rate check (`candidate.ci_high < baseline.kappa`), so overlapping intervals never fire, and
   reports three states — DEGRADED / STABLE / **SKIPPED** — so a run whose agreement was never
   measured cannot read as one whose agreement held. `Run-EvalHarness.ps1` reports all four states
   distinctly.

**Implementer's judgements inside those decisions (not re-openings, but choices the prompt left
open):**
- Exit 3 **takes precedence over** exit 1 when both fire, and both reports still print. When the
  ruler moved, the rate finding beside it cannot be read as an engine result; suppressing neither
  report keeps the evidence visible.
- An explicit `--baseline-gen-id` is **refused** when it names a row from another `harness_version`
  (exit 2), rather than honoured with a warning. Naming a baseline cannot make it comparable — that
  is Defect B restated with a human in the loop.
- `--allow-no-baseline` now also covers "the store is non-empty but nothing in it is comparable",
  which is the same situation from the gate's point of view (and is what a `harness_version` change
  produces).
- Per-criterion kappa is recorded **without** an interval and is *not* gated on: `panel_metrics`
  computes no CI per criterion, and a per-criterion point comparison would reintroduce exactly the
  noise-driven gate DEC-185 records. It localises a drop for a human; the overall kappa fires.

**Alternatives rejected:** recomputing the panel metrics inside `record_trend_and_gate` from
`outputs.jsonl` + `judged_panel_votes.jsonl` as `scripts/migrate_panel_judged.py` does (works, but
duplicates a join the judge pass already performed and gives the metric two independent producers —
the shape of DEC-187's bug); making the kappa check a fourth `RegressionFinding` (it would label a
judge problem an engine problem, which is the one thing this verdict exists to prevent); refusing
outright whenever the newest row is incomparable (a slightly older comparable baseline is a real
baseline, and refusing would make any case edit block gating until a fresh baseline run is paid for).

**Consequence:** `Run-EvalHarness.ps1` can now serve as the engine A/B loop — one command, one
baseline both steps agree on, a gated verdict, a trend row carrying the honest agreement numbers.
Not yet exercised live: `EVAL-P22B.1`/`P22B.2` are the human sessions that record the first trend row
and run the harness end to end. With `refusal_judge` at kappa 0.225 (ISSUE-184), exit 3 is expected
to fire in practice rather than being a theoretical state.

## DEC-192: a destructive graph restore is one transaction, and it detects the live writer
rather than asking the operator to promise there isn't one
**Date:** 2026-08-20
**Decided by:** the maintainer, this session, choosing between the two options ISSUE-188 left
open.

**Context.** `demo_game/snapshot.py --mode restore` backs `make demo-restore` and
`make eval-world-reset`, and `eval-world-reset` is what makes two generation runs comparable
(ISSUE-167). It wiped the graph and then created each snapshot node in its own auto-commit
transaction. The engine's tick autopilot is on by default (`config.py:177-178`,
`TICK_INTERVAL_SECONDS = 10`) and MERGEs `:WorldState` on every tick, so a tick landing inside
the restore window collided with the `:WorldState.id` uniqueness constraint. The wipe had
already committed: the 2026-08-19 22:19 run left 139 of 248 nodes and exited non-zero, with
nothing marking the graph as half-restored.

**Decision 1 - one transaction.** The wipe, every create and the sentinel strip run inside a
single `session.execute_write` work function. Any failure rolls back to the pre-restore graph.
`CREATE` after `DETACH DELETE` in the same transaction does not self-collide, because
uncommitted deletes are invisible to the constraint check. The driver may retry the work
function on transient errors, which is safe only because the wipe is its first statement - if
that ordering ever changes, the retry semantics change with it. The trade accepted: against a
live writer the restore now blocks on locks and raises, instead of writing a partial world.

**Decision 2 - probe, not an acknowledgement flag.** ISSUE-188 offered either an explicit
`--i-know-the-app-is-stopped` flag or a live-writer check. The probe was chosen for two reasons.
First, the flag is a checkbox an operator can tick while the app is running, and it would have
broken all three existing call sites. Second, `snapshot.py` executes *inside* the app image via
`docker compose run` (Neo4j has no host port - ISSUE-131) and has no docker socket, so it can
never stop the app itself; detect-and-refuse is the strongest thing it can do from where it
runs. `demo_game/restore_guard.py` fingerprints node count, relationship count and every
`:WorldState` id/tick_id/last_updated_at, waits `SNAPSHOT_PROBE_SECONDS` (default 12), and
fingerprints again; a difference aborts before the wipe with exit code 2. The default is
deliberately *longer* than `TICK_INTERVAL_SECONDS`: any 12-second window contains a tick
boundary, so a running autopilot is caught with certainty rather than probabilistically. Raising
`TICK_INTERVAL_SECONDS` without raising this constant silently weakens the guard.

**Decision 3 - the Makefile owns app lifecycle, the guard owns safety.** `demo-restore` and
`eval-world-reset` now delegate to a shared `restore-with-app-stopped` target that stops the
app, restores, brings it back up and waits on `/health`, mirroring
`project-harness/Run-OvernightCombined.ps1`. The ops script keeps its own inline copy because
the make recipes are POSIX/Git-Bash-only (ISSUE-187) and unusable from PowerShell. That
duplication is accepted: the convergence ISSUE-188 asked for is delivered by the guard living in
the shared Python both paths call, not by either wrapper. A future wrapper that forgets to stop
the app now gets a clean refusal instead of a corrupted graph.

**Rejected:** `SNAPSHOT_PROBE_SECONDS=0` exists as an escape hatch for tests and for a Neo4j
instance known to be isolated. It is not wired to any target and is not a supported operator
workflow; the 12 s cost of the probe is negligible against a restore that precedes a 10-hour
regeneration.

---

## DEC-193: the metrics harness entry point is repaired, and its clean-tree precondition
excludes the artifacts the pipeline itself writes
**Date:** 2026-08-20
**Decided by:** the maintainer, this session (two explicit choices, recorded below as taken by
them, not by the implementer).

**Context.** A review of the metrics pipeline against the Program 3 metrics contract
(ROADMAP.md, "the harness is done when one command prints all four") found the code ~90% built
and never once executed end to end. The reason was a single line:
`scripts/Run-EvalHarness.ps1` resolved its repo root with two `Split-Path -Parent` calls —
correct while the script lived in `project-harness/scripts/`, and one level too high after the
move to `scripts/`. It landed on the parent of the repository. Two consequences, the second
worse than the first:

1. Every `make` invocation ran where there is no Makefile, so a real run died at step 2.
2. `git status --porcelain` outside a work tree writes to stderr and returns nothing on stdout,
   so `[string]::IsNullOrWhiteSpace($status)` read `$true` and the "working tree clean"
   precondition reported **OK against a dirty tree**. Verified empirically before the fix.

No test caught it: `-DryRun` exits before the `make` calls, and every precondition test fails at
check 1 (engine unreachable) long before reaching check 4. This is precisely the failure class
the script's own `.DESCRIPTION` exists to prevent — "every silently-worthless artifact in this
project's history came from a precondition that was false and unchecked".

**Decision 1 — resolve the root by search, and assert.** `$RepoRoot` now walks upward until it
finds the `Makefile` it shells out to, and exits 2 if it finds none. Counting directory levels
is what broke; a wrong root is now loud rather than silent. The script also echoes
`Repo root: <path>` before the `-DryRun` exit, which is what the new tests assert against.

**Decision 2 — "clean" means clean of SOURCE changes.** The precondition scopes out
`evals/generations/`, `evals/reports/` and `project-harness/overnight_logs/`, and separately
asserts `git rev-parse --is-inside-work-tree`, so an empty status can never again be read as
clean when it actually means "no repository".

This is not a loosening. The precondition's purpose is attributing a run to a known engine SHA,
and artifacts the run writes do not change the engine. Without the exclusion, EVAL-P22B.2 — the
no-op false-positive check, which runs this harness *after* a regeneration has already written
the tracked `judged.jsonl` — could never pass its own preflight;
`Run-OvernightCombined.ps1` already documents the tree as dirty-by-design from its step 1
onward. Today that conflict is invisible only because the check is inert. Fixing the root makes
it real, so the two had to be settled together.

**Maintainer decision A — `make check` remediation strategy.** Fix substantive findings
properly; re-baseline purely structural ones with a written justification. Applied as:
- *Fixed properly:* the `E741` lint error; two `except: pass` sites in
  `evals/dashboard/headline.py` (converted to explicit sentinel returns); the `R001` overages on
  `evals/eval_records.py` and `evals/adjudicate.py` (split into `evals/transcript_models.py` and
  `evals/adjudicate_console.py`, both by re-export so no caller changed); every substantive mypy
  error, including a real `None`-handling bug in `evals/scenario_adapters_extra.py` and a
  `str | None` slipping into the anti-hallucination summary's denominator; the
  `SELF_REFERENTIAL_SUM` in `test_retrieval_join.py`.
- *Re-baselined:* 10 `R006` over-length functions and 2 `R002` `print()` sites. The `print()`
  calls are CLI output from a harness that is deliberately src-free (EVAL-P0.2) and therefore
  cannot import `npc_engine.utils.logging`; 15 identical entries were already grandfathered.
  Refactoring ten functions across `evals/` immediately before a 10-hour regeneration is the
  sequencing ISSUE-189's own "Why deferred" warns against.
- *Better than planned:* `type-evals` was expected to be re-baselined upward. Instead every
  error was fixed and the baseline **ratcheted down from 16 to 0**.

**Maintainer decision B — phases 6-7 extend the existing overnight script.**
`project-harness/Run-OvernightCombined.ps1` gains steps 9 (EVAL-P22B.1, trend baseline) and 10
(EVAL-P22B.2, false-positive check) rather than getting a separate driver. Because that makes a
single unattended pass 11-15 hours, and this script's history is of runs dying midway, it also
gains `-ResumeGenId` and `-Through` so the two halves can run on separate nights.
EVAL-P22B.3 is a documentation edit and is **printed, never performed**: re-pointing EVAL-P23's
dependency before step 10 has actually passed would assert a prerequisite that is not yet true.

**Decision 3 — the gameability ratchet goes offline, and judge-decided cases are excluded
rather than silently counted.** `tests/unit/evals/test_capability_echo_resistance.py` called
`score_case`, which evaluates `tone_judge` expectations by calling Ollama over HTTP at non-zero
temperature. Two of its seven baselined cases are judge-decided, so on a box with Ollama running
it flipped between green and red run to run, and on a box without Ollama every judge expectation
returned `infra_failure` and those two cases read as **"repaired"** — a false ratchet-down
against cases nobody had repaired. The judge is now stubbed to matchers' own infra-failure
contract, and judge-decided cases are excluded from the ratchet, because offline their
gameability is *unmeasured*, not measured-as-clean. `test_judge_decided_cases_are_named_and_few`
keeps that exclusion visible and countable so the hole cannot quietly widen. Runtime fell from
110s to 0.5s, which is the network I/O leaving.

---

## DEC-194: the retrieval profile is a per-request, strictly-resolved A/B switch, and every
metric artifact now names the variant that produced it
**Date:** 2026-08-21
**Decided by:** the maintainer, this session, across five explicit choices recorded below.

**Context.** The metrics harness could produce numbers but could not attribute them.
`retrieval_profile` was declared in `evals/run_config.py`, written into every `meta.json`, and
read by **nothing** — a decorative field. `/v1/dialogue` took no variant argument, so every arm
meant a rebuild, a restart, an ~85-minute regeneration and a ~4-hour judge pass. Nothing in
`compare.py`'s report or in `TrendRow` recorded what differed between two arms, and
`evals retrieval` printed precision@k to stdout and persisted nothing at all.

**Decision 1 — per-request override on top of a deployment default.** `Settings.RETRIEVAL_PROFILE`
declares what production runs; `DialogueRequest.retrieval_profile` overrides it per turn. The
public-interface change was approved via the CLAUDE.md ask-gate.

The decisive argument was statistical rather than ergonomic. A deployment-scoped switch forces a
**between-run** design: arm A tonight, arm B tomorrow, with world drift, model-load
nondeterminism and judge sampling drift across a 4-hour pass all landing inside the treatment
effect — exactly the noise `eval-world-reset` and the EVAL-P20.0 seed work exist to suppress. A
per-request switch permits a **within-run paired** design against one world state, one engine
build and one judge pass, which is worth more at k=3 than any single retrieval tweak it would be
used to measure.

**Decision 2 — resolution is STRICT, unlike `resolve_weights`.**
`LLMConfig.resolve_weights()` falls back to defaults on an unknown profile name, which is correct
for weights. `resolve_retrieval_profile` raises `RetrievalProfileNotFoundError` instead, surfaced
as HTTP 400. A silent fallback would let a run record `retrieval_profile="aggressive"` in its
`meta.json` while having produced default-profile text — an arm claiming a variant it never ran,
which is the precise class of silent divergence this programme exists to catch. The 400 echoes the
available names (unlike the redacted node id on the neighbouring 422): profile names are
deployment configuration the caller is entitled to know, and a bare 400 leaves an eval harness
unable to distinguish a typo from a missing config file.

**Decision 3 — `RAG_TOP_K`'s three meanings are split.** One constant drove
`graph_rag_retrieve(top_k=)`, `embedding_index.search(top_k=)` **and** `get_events_for_npc(limit=)`
— the last of which is event fetching, not a RAG top-k at all. A top-k experiment therefore
changed three things at once and no effect could be attributed to any of them. The profile carries
`rag_top_k`, `graph_rag_top_k` and `events_limit` separately; `build_default_profile` maps one
`Settings.RAG_TOP_K` onto all three so the default path is unchanged.

**Decision 4 — serving-tier properties stay OUT of the profile.** `PROMPT_TOKEN_BUDGET` is derived
once at `Settings` construction and `num_ctx` changes force a KV-cache reallocation, so context
length cannot vary per request cheaply. More importantly it is a model-serving property, not a
retrieval one; mixing tiers in one config object is how a profile stops being reasonable about. It
varies by restart and is recorded in `RunConfig` instead.

**Decision 5 — attribution is a correctness property.** `TrendRow` gains `retrieval_profile`,
`dialogue_prompt_hash`, `git_sha`, `prompt_token_budget` and `mean_precision_at_k` (all optional —
the store is append-only). `compare.py` prints a **`Differs:`** line from the new
`evals/run_variance.py`. These fields are deliberately **not** comparability conditions: they are
the independent variable, and `_comparability_error` still refuses only on `harness_version`,
`judge_model` and `k`. `NO_VARIANT_DELTA` is stated explicitly when two arms match, because a blank
line reads as "not checked" and two arms that turn out identical is itself a finding.

**Verification that this is not itself an engine change.** The assembled context string is
**byte-identical** with no profile set, before and after: digest `699b3146276691bf`, length 545,
measured on the same fixture on both sides. Pinned permanently by
`test_no_profile_and_explicit_default_profile_are_byte_identical`, which asserts the no-profile and
explicit-`default` paths agree byte for byte. Had this moved, every arm generated after the change
would be incomparable with every arm before it and the A/B machinery would be measuring its own
plumbing.

**Also settled here — ISSUE-194 was retracted as a duplicate.** It was filed claiming the system
prompt exceeds the context window and `PROMPT_TOKEN_BUDGET` is silently clamped. All of that was
already known: `RET-P0.3` shipped `config_prompt_window.py` and `PromptWindowError`,
`MEASURED_SYSTEM_PROMPT_TOKENS = 5426` was already recorded, `DEC-175` explicitly rejected wiring
the validator (hard-fail would refuse to boot; warning-only "is not worth a startup-path change on
its own"), and `test_shipped_defaults_do_not_fit_the_default_window` already pins the incoherence.
The issue was rewritten in place to track the one genuinely new fact: **`RET-P1`..`RET-P6` are
named by `RET-P0`'s header, by `RET-P0.3` and by DEC-175, but no such phase exists in
`ROADMAP.md`** — so the window raise everything defers to has no tasks and no owner.

---

## DEC-195: the context receipt is a response-model field, and paired arms write one
## generation directory each
**Date:** 2026-08-21
**Decided by:** the maintainer (items B, C3, C2 — deferred at the end of DEC-194's session
and landed here), plus one design choice delegated to this session and recorded below.

**Context.** DEC-194 made `retrieval_profile` a real per-request switch and taught every
artifact to record which arm produced it. Three gaps were named in that commit as *not
included*: the response did not report the context that actually reached the model,
transcripts still stored the approximation from a second debug-endpoint call, and a paired
A/B still meant two separate `evals generate` invocations.

**Decision 1 — the receipt is a `DialogueResponse` field, opt-in per request.** Not a
header, not a debug-endpoint parity exercise. `DialogueRequest.include_context_receipt`
(default `False`) turns it on; `DialogueResponse.context_receipt` carries it. Off by
default an ordinary response is byte-for-byte what it was, and the flag is never read by
context assembly or prompt building, so it cannot alter generated text —
`test_asking_for_a_receipt_does_not_change_the_prompt` pins that by comparing the two
assembled prompts directly. This matters more than it looks: regeneration #1 has not run,
and each labelled regeneration costs ~147 re-adjudicated human labels against a budget of 2.

**What the receipt contains, and why each field.** The resolved profile NAME (the arm's own
claim about itself), `item_keys` (what reached the model), `dropped_keys` (what was
assembled and ranked but trimmed), per-tier item and token spend, the total, and the
`prompt_token_budget` the assembly was held to. The last is recorded so a receipt read
months later is interpretable without the `Settings` that produced it.

`dropped_keys` is the point of the whole exercise. Retrieval precision was measured at ~0.3,
but over what the retriever **ranked**. Precision over what **reached the model** is a
different number, and the two may diverge sharply, because `PROMPT_TOKEN_BUDGET` currently
derives to its 512 clamp floor while the system prompt alone is ~5,426 tokens against a
4,096 window (RET-P0.3, DEC-175, ISSUE-194). That engine defect stays parked; this makes its
consequence *visible* rather than fixing it.

**A cached-context turn reports `None`, not an empty receipt.** The legacy dialogue-context
cache short-circuits assembly entirely, so there is nothing to report. An empty receipt would
read as "nothing reached the model", which is false. The degradation ladder can assemble
context twice (full, then graph_only); the **last** receipt is published, because it is the
assembly that produced the served reply.

**Decision 2 — `build_serialized_context` keeps its `str` return; the receipt gets a sibling
entry point.** `build_serialized_context_with_receipt` holds the pipeline body and returns
`(str, ContextReceipt | None)`; `build_serialized_context` forwards every argument by keyword
and drops the receipt. The alternative — changing the return type — touches the package's
public surface, the admin debug route (which does not want a receipt), and six test modules,
for no benefit to any of them. The duplicated signature is the cost, and it is guarded: the
wrapper passes every argument by keyword, so any drift is a mypy error rather than a silent
divergence. `ContextReceipt` itself lives in a new `context_receipt.py` because
`context_builder.py` is past the 300-line cap.

`DialogueContextPort.build_context` grows from a 2-tuple to a 3-tuple rather than gaining an
out-parameter: a Protocol with an out-parameter is worse than an honest return type, and the
seven mock stubs that had to change were violating the LSP mock-fidelity rule anyway — one of
them returned the bare string `"{}"`, which "worked" only because a two-character string
unpacks into two names.

**Decision 3 — `retrieved_context` is deprecated in place, not deleted.** It stays for one
release, marked `DEPRECATED` in `evals/retrieved_item.py` and in `GenerationRecord`'s
docstring, because `retrieval_join` computes recall@k from it and removing both at once would
silently zero that metric rather than break it. `GenerationRecord.context_receipt` defaults to
`None` so `evals/generations/k3_73e6c36/` keeps loading.

**Decision 4 — paired arms write ONE GENERATION DIRECTORY PER ARM.** This is the design
question DEC-194 left open. Three options were considered:

  (a) one run writes two gen dirs;
  (b) one dir holding both arms, plus a within-run compare path;
  (c) something else.

**(a), and the argument is mechanical rather than aesthetic.** Everything downstream of
generation groups by `case_id` — `compare._build_case_stats`, `summary`, `report`, the
regression gate. `record_id` is `<case>:<kind>:<index>` and the labelled unit is
`record_id#r<rep>` (`record_identity.py`); neither carries an arm. Two arms in one directory
would therefore collapse into a single `CaseStat` and a single labelled item, **silently
averaging the treatment away** — the same class of quiet collapse `record_identity.py` was
written to prevent one level down. Making them distinct means changing record identity, which
invalidates every existing human label. One directory per arm keeps identity untouched, keeps
every `case_id` grouping correct, lets `evals compare <a> <b>` work with no new code path, and
costs a directory name: `<gen_id>__<profile>`.

**What (a) gives up, and why it does not decide it.** Option (b) would have put both arms
inside one judge pass, so judge sampling drift would be shared rather than sitting between the
arms. That is a real advantage and it is forgone. It is second-order against what (a) already
secures — one world state, one engine build, one process, and cases interleaved — and it costs
the identity rewrite above.

**Pairing is preserved by INTERLEAVING, not by co-location.** `collect_paired_records` loops
`rep -> case -> profile`, so each case is generated under every profile back to back. All of
arm A followed by all of arm B would satisfy the same CLI and put world drift inside the
treatment effect; `test_arms_are_interleaved_per_case_not_run_one_after_the_other` asserts the
exact call order, and reversing the loop nesting turns three tests red.

**`--k 3` with two profiles is 3 repetitions PER ARM (6 dialogue calls per case).** An arm is
the unit `compare.py` intersects, `_comparability_error` refuses a `k` mismatch, and each arm's
`meta.json` records that same `k`. Splitting `k` across arms would make the arms uncomparable
by the harness's own rule.

**`harness_version` is identical across arms by construction.** `resolve_run_config` is called
**once** and each arm's config is a `model_copy` with only `retrieval_profile` replaced — so
`git_sha`, both model digests, `ollama_version`, `judge_model` and `harness_version` cannot
drift mid-run. `test_arms_differ_only_by_retrieval_profile` asserts the two `meta.json` config
blocks differ in exactly one key, which is also what makes `compare.py`'s `Differs:` line name
the independent variable and nothing else.

**`--profiles` refuses more than it accepts.** A single name is refused (that is
`--retrieval-profile` with a surprising output path, and admitting it would give the flag two
meanings); a repeated name is refused rather than de-duplicated (two identical names resolve to
one directory, so the second arm would overwrite the first and the "comparison" would be a run
against itself); combining it with `--retrieval-profile` is refused (two ways to name the arm is
one way for them to disagree); and it requires `--gen-id`, because the legacy transcript format
has nowhere to put a second arm.

**Also here — `generate_runner.py` was split.** Adding the paired-arm path pushed it over the
300-line cap, and its own docstring already admitted two responsibilities ("owns the HTTP
collection loop and CLI"). The collection loop moved to `generation_collection.py`;
`generate_runner.py` keeps the CLI and the decision of what gets written where. `paired_arms.py`
takes its per-case collectors as injected callables, so it orchestrates without importing
`generation_collection` in a cycle.

**Verification that none of this is an engine change.** The assembled context digest is
unchanged before and after, on the same fixture: `699b3146276691bf`, length 545 — the same
value DEC-194 recorded. `test_no_profile_and_explicit_default_profile_are_byte_identical` still
passes, and `test_receipt_variant_serializes_identically_to_the_plain_builder` adds the second
half of the same guarantee: asking for a receipt does not move a byte of assembled context.


---

## DEC-196: two gate defects are fixed before main, not after — a gate that fires on a no-op
## is worth less than no gate
**Date:** 2026-08-25
**Decided by:** the maintainer, this session, after being shown both defects and their blast
radius ("fix it, then merge" on each). Found while sizing the first real overnight run, not by
a test — both live in code that `make check` reports green.

**Context.** The 167-commit metrics branch was ready to merge and the first `Run-OvernightCombined`
run was being scoped. Two defects sat directly in the path of `EVAL-P22B.2`, the no-op
false-positive check whose entire purpose is to establish that the gate does not fire on an
unchanged engine.

**Defect 1 — a perfect run regressed against itself at 42 of the first 140 denominators.**
`rate_stats.wilson_interval(n, n)` returned `0.9999999999999999` rather than `1.0` for
n ∈ {6, 21, 31, 38, 44, 48, 49, 51, 55, 57, 58, 60, 63, 65, 67, 70, 73, 74, 76, 81, 84, 90, 93,
97, 100, 101, 104, ...}. In closed form the Wilson upper bound at p̂=1 is exactly 1
((1 + z²/2n + z²/2n) / (1 + z²/n)); the deviation is pure floating-point error, and
`min(1.0, ...)` cannot repair a value already below 1.0. `regression_gate._rate_regressed`
compares `candidate.ci_high < baseline.rate`, so a battery scoring 100% on both sides of a
comparison read as **a regression against itself** — DEC-185's failure mode returning through
float error rather than through the wrong comparison, and invisible to the self-comparison test
DEC-185 left behind because that test used one denominator (n=78) which happens to be safe.

**Decision:** clamp in `wilson_interval` at `successes == trials` → `1.0` and `successes == 0`
→ `0.0`. The root cause is there, the clamped values are the mathematically exact ones, and no
interior interval moves (pinned by
`test_clamping_the_degenerate_ends_leaves_every_other_interval_untouched`).
*Rejected:* a tolerance in `_rate_regressed` — it would leave every other consumer of the
interval reading a wrong bound, and "how big is epsilon" is a question with no principled answer
when the correct value is known exactly.

**Defect 2 — `EVAL-P22B.2` could never pass its own preflight.**
`Run-OvernightCombined.ps1` step 8 writes `evals/calibration/label_order_<gen>.order.txt` and
`.coverage_gaps.txt`; step 9 writes `evals/trend/trend_v1.jsonl`; step 10 then runs
`scripts/Run-EvalHarness.ps1`, whose "working tree clean of source changes" precondition
(DEC-193) exempted only `evals/generations/`, `evals/reports/` and
`project-harness/overnight_logs/`. Neither new path is gitignored, so **step 9 created the file
that made step 10 abort one line later** — deterministically, not as a race.

**Decision:** add `evals/trend/` and the `evals/calibration/label_order_` prefix to
`$ArtifactPathPrefixes`. Both are outputs of the pipeline being run, not engine changes, so the
precondition's purpose — attributing a run to a known SHA — is untouched. **`evals/calibration/`
as a whole deliberately stays in scope**: `labels_v1.jsonl` is a real input to calibration, and
an uncommitted edit to it must still fail preflight. The prefix is narrow for exactly that reason.
*Rejected:* gitignoring the trend store — it is a measurement record that must be committed
(`EVAL-P22B.1`'s stated validation reads it back), and ignoring it would hide the very history
the store exists to keep.

**Why both were fixed before the merge rather than after.** A regression gate that fires on a run
whose engine did not change is worse than no gate: it trains the reader to discount its verdicts,
and `EVAL-P22B.2` exists precisely to prove that does not happen. Landing them on main first means
the first gated verdict main ever produces cannot be a false positive from either cause.

**Verification.** Both defects were reproduced as failing tests before either fix
(`test_a_perfect_rate_has_an_upper_bound_of_exactly_one`,
`test_a_perfect_run_never_regresses_against_itself_at_any_n` sweeping ten denominators including
four unsafe ones, and
`test_pipeline_written_artifacts_are_exempt_from_the_clean_tree_precondition`, which parses
`$ArtifactPathPrefixes` out of the real script rather than duplicating the list). The neither-fires
case is asserted too: `labels_v1.jsonl` and every source path must still count as dirty.

**Measured context this does NOT change.** At today's battery sizes — guard n=78, capability n=16
— `wilson_interval(n, n)` already returned exactly 1.0, so defect 1 would not have fired on
tonight's run. It is a landmine under any battery resize (ISSUE-147 proposes 16 → ~35; 31 and 38
are unsafe denominators), not a live fire. Defect 2 would have fired on the first attempt.

---

## DEC-197: the trend gate refuses a cross-instrument pair, and a Makefile target that
## advertises ARGS must forward it
**Date:** 2026-08-25
**Decided by:** the maintainer, this session ("fix both"), on the same principle as DEC-196: a
gate that can report a verdict it has not earned is worth less than no gate.

**Context.** Assembling the exact command for the first `Run-OvernightCombined` run surfaced two
defects that compound into one wrong answer.

**Defect (a) — `make eval-judge` silently dropped `--panel`.** The recipe never expanded
`$(ARGS)`. `make VAR=value` succeeds whether or not a recipe uses `VAR`, so
`scripts/Run-EvalHarness.ps1`'s `ARGS=--panel` reached nothing, while the script's `.SYNOPSIS`
("Panel judge: mixtral:8x7b + qwen2.5:14b + llama3.1:8b"), its plan line and its progress log all
said a panel had run. **Every harness run since it shipped judged with a single judge.**
Downstream: `run_status.json` carried no roster, `fleiss_kappa` was null, and the
instrument-degraded verdict (exit 3, DEC-196) could never fire from a harness run — the whole
third verdict was unreachable through that path. Proven with `make -n`, not inferred. Same family
as ISSUE-127 (nothing catches a Makefile target that rots).

**Defect (b) — the trend gate had no judge-identity comparability check.** `compare.py` has
refused cross-instrument pairs since DEC-190. The trend gate — which `Run-EvalHarness.ps1`
explicitly declares *authoritative over* compare — checked only `harness_version`, and `TrendRow`
did not record the judge at all. DEC-191 fixed the harness-version half of comparability and left
the judge half to `compare.py`, which the trend path does not go through.

**How they compound.** `Run-OvernightCombined.ps1` step 7 panel-judges arm 1 by invoking
`python -m evals judge --panel` directly (bypassing make, so it really does panel). Step 9 records
that panel-scored baseline. Step 10 runs the harness, which by (a) single-judged. The gate then
compared a panel baseline against a single-judge candidate with no refusal and reported the delta
as an engine verdict — the exact confound DEC-190 exists to prevent, entering through the door
DEC-190 did not cover.

**Decision:**
1. `eval-judge` forwards `$(ARGS)`. `tests/unit/scripts/test_makefile_arg_forwarding.py` runs
   `make -n` and asserts every token of ARGS reaches the recipe, for every target documenting
   `ARGS=`. It also pins that ARGS stays optional, since every existing caller omits it.
2. `TrendRow` gains `judge_identity`, resolved by the existing
   `judge_identity.resolve_judge_identity` — the pass that actually ran (`run_status.json`),
   falling back to `meta.json`'s configured model, exactly as `compare.py` resolves it.
3. Comparability becomes a two-dimensional key. `evals/comparability.py` owns
   `ComparabilityKey(harness_version, judge_identity)`, `key_for(row)` and `is_comparable(row, key)`;
   `trend_store.latest_comparable_row` and `baseline_selection` both apply that one predicate, so
   the trend gate and `compare.py` can no longer disagree about what "comparable" means.
4. **An unknown instrument matches nothing.** An empty `judge_identity` on either side is refused
   rather than treated as a wildcard. The store is empty as of today, so strictness costs nothing
   now and prevents an instrument-unknown row from silently serving as a baseline later.
5. The refusal message names *which* dimension failed. The remedies differ by an order of
   magnitude in cost: a judge mismatch means re-judging one arm; a `harness_version` mismatch means
   re-running the engine for a fresh baseline. "Nothing comparable" is not an actionable sentence.

**Deliberately NOT comparability conditions:** `retrieval_profile`, `git_sha`,
`dialogue_prompt_hash`, `prompt_token_budget`. Those are the independent variable — the thing an
A/B varies on purpose — and refusing on them would refuse every comparison worth making
(DEC-194 decision 5).

**Two file splits fell out of this, both at the 300-line cap and both on honest seams:**
`evals/comparability.py` (storage is "what rows exist"; comparability is "which of them may be
spoken about together" — a policy two other modules must apply identically) and
`evals/trend_row_builder.py` (assembling a row from artifacts vs orchestrating record-then-gate;
only the first is worth importing elsewhere). `scripts/record_trend_and_gate.py` re-exports
`build_trend_row`, so its CLI and its callers are unchanged.

**Consequence.** The false-positive check (`EVAL-P22B.2`) can now actually run: the harness
panel-judges as advertised, and its candidate row is refused rather than silently compared if the
instrument ever differs from the baseline's. The cost is a real constraint on the workflow, and an
intentional one — the same trade DEC-190 recorded: it is cheaper to re-judge an arm than to act on
a confounded verdict.

## DEC-198: an NPC's own state is zero hops from the NPC, and the proximity fix ships before
## the budget fix
**Date:** 2026-08-26
**Decided by:** this session, under the "one root cause per fix" instruction on the ISSUE-163
investigation. Both halves are measured; only one shipped.

**Context.** `npc.beliefs`, `npc.memories` and `npc.top_need` were empty in 100% of a 975-row
transcript, `npc.goals` in 76.7%, while `npc.profile` was populated in 100%. A live hop-by-hop
trace showed the rows surviving every read and rerank and being present in the pre-budget
merged context, then being dropped at tier-A budget enforcement. Two independent defects
produce that drop, and each is sufficient on its own to keep beliefs out of the prompt.

**Defect 1 — the relevance scorer treats an NPC's own mind as maximally distant.**
`_infer_proximity_hops` enumerated `character:`, `relation:`, `location:`, `nearby_npcs`,
`event:`, `session` and `rag:`, and returned `max_proximity_hops` for anything else. Every
key carrying the NPC's own state — `beliefs`, `goals`, `memories`, `secrets`, `top_need`,
`traits`, `owned_items`, `obligations`, `believed_rumors`, `group_memberships`,
`active_pledges`, `player_memories` — fell through to that default and scored proximity
`1 - 2/2 = 0.0`, the score of a node at the graph horizon, while the strangers standing in
the room with the NPC (`nearby_npcs`, 1 hop) scored 0.5.

**Defect 2 — tier A is capped at 281 of 512 tokens and never gets the rest back.** Logged as
ISSUE-197, not fixed here.

**Decision 1 — zero hops, by a named constant, not a wider default.** The alternative was to
flip the fall-through from `max_proximity_hops` to 0, which would also promote every future
unrecognised key. An explicit `NPC_SELF_STATE_KEYS` tuple keeps the horizon default for keys
nobody has classified, which is the safe direction for an unknown, and it makes the
classification reviewable in one place. `second_hop:*` and `reputation` are deliberately NOT
in the tuple: they describe other characters and the player, not the NPC.

**Decision 2 — ship the ranking fix, defer the budget fix.** Both were prototyped and
measured against the same 8-NPC live probe. The ranking fix alone moved `npc.beliefs` from
1/8 to 6/8. The budget fix alone moved it to 3/8. The ranking fix is also a correctness
claim with an unambiguous right answer — an NPC's beliefs are not two hops from the NPC —
whereas the budget fix is an allocation change that interacts with the post-serialization
trim loop and was unstable in the prototype (it cost `captain_sorn` its goal).

**Consequence, stated plainly.** The 131-token remainder is zero-sum, so this fix TRADES:
`captain_sorn` and `vw_elder` gave up their goal to gain their beliefs, and `npc.goals` fell
from 2/8 to 1/8 while `npc.beliefs` rose from 1/8 to 6/8. `npc.memories` is still 0/8 — a
single `mira_innkeeper` memories item is 483 tokens and cannot fit in a 512-token prompt
budget under any ranking. Inner life does not stop being starved until ISSUE-197 (reclaim
the unspent tier B/C budget) and ISSUE-199 (the 2188-token `location:` item) also land.

## DEC-199: `prompt_token_budget` in a trend row comes from the engine's receipts, never
## from meta.json
**Date:** 2026-08-26
**Decided by:** this session, wiring the six A/B plumbing fixes after the 2026-08-25
false-provenance run. **Drives:** `evals/trend_row_builder.py`.

**Context.** `trend_row_builder._variant_fields` read `prompt_token_budget` out of
`meta.json`'s `config` block. Nothing has ever written that key, so every trend row ever
recorded carried `null` — a field that looked measured and was not. The obvious fix is to
have `evals/run_config.py` stamp it into `meta.json` at generation time.

**Decision.** Derive it from the transcript's context receipts
(`GenerationRecord.context_receipt.prompt_token_budget`) and remove it from `_variant_fields`.

**Why not stamp meta.json.** `run_config` runs on the **client**. The budget is the
**engine's** — it is the number `context_builder` actually held the assembly to. A
client-side stamp asserts a value nothing verified, which is precisely the failure mode this
whole batch exists to close: the 2026-08-25 arm claimed a git SHA that the container it
talked to had never run, because the SHA was written by the caller rather than read from the
callee. Re-creating that pattern in a new field would be the same bug with a different name.
Importing `npc_engine.config.Settings` into `evals/` to read the budget locally is the same
mistake wearing a library: it reports what a fresh process *would* configure, not what the
running engine *did*.

**Disagreement is a finding, not a number to smooth.** When receipts disagree the row records
`None` and logs a warning naming the distinct values. Averaging them, or taking the first,
would publish a budget no turn was actually held to. Absent receipts (every arm generated
before the field existed) also record `None`, so a gap stays visible in the trend rather than
reading as continuity.

**Kept out of `_variant_fields` deliberately.** `comparability_key` calls `_variant_fields`
for `judge_identity` alone and must stay cheap — `--print-baseline` answers "which row would
this be gated against" before any summarise-and-calibrate work. Reading a transcript there
would make a cheap probe expensive for a field it never looks at.

## DEC-200: the eval-harness API key travels in `$env:API_KEY_SECRET`
**Date:** 2026-08-26
**Decided by:** this session, fixing the world-seeded preflight.
**Drives:** `scripts/Run-EvalHarness.ps1`, `project-harness/Run-OvernightCombined.ps1`.

**Context.** `Run-EvalHarness.ps1`'s "eval worlds seeded" precondition had two independent,
both-fatal bugs, and had therefore never once passed:

1. It sent the header `X-API-Key`. The engine requires `Authorization: Bearer`
   (`src/npc_engine/auth/api_key.py:20`), so every probe 401'd, `Invoke-WebRequest` threw,
   `Test-EnginePrecondition`'s catch swallowed the exception, and the run aborted blaming
   *unseeded worlds* — a cause that was never true.
2. It read `$env:API_KEY_SECRET`, which nothing exported.
   `Run-OvernightCombined.ps1` reads the key from `.env` into a **local** `$ApiKey`, and that
   read lived inside steps 1-8, so `-ResumeGenId` (which jumps straight to steps 9-10, where
   step 10 launches this script) never even reached it.

**Decision.** One transport: **`$env:API_KEY_SECRET`**.
- `Run-OvernightCombined.ps1` resolves the key from `.env` **once, above the `-ResumeGenId`
  branch**, and exports it. The child `powershell.exe` inherits this process's environment, so
  both the full and the resumed path are covered. The local `$ApiKey` stays, for step 4's
  `--api-key`.
- `Run-EvalHarness.ps1` resolves `$env:API_KEY_SECRET` and, when it is empty, falls back to
  the same `^API_KEY_SECRET=(.+)$` line in `.env` that the Makefile's own `API_KEY` variable
  reads — so a standalone `make eval-harness`, which exports nothing, still works.

**Why not a `-ApiKey` parameter.** It would add a parameter to the harness script, a second
call-site convention in the overnight script, and a Makefile change for standalone use, to
carry a value the environment already carries. The `.env` fallback is not a second mechanism:
it is the same transport self-healing when no ancestor set it.

**What was NOT done.** The precondition was not weakened to make it pass, and
`src/npc_engine/auth/` was not touched. Bearer is correct; the caller was wrong. Verified
live 2026-08-26: with `Authorization: Bearer`, `mira_innkeeper`, `vw_elder` and
`tw_innkeeper` all return 200 from `/v1/npc/{id}/state`. A missing key now fails the
precondition loudly and names itself, instead of sending no header and being reported as
unseeded worlds. `tests/unit/scripts/test_run_eval_harness.py` pins the header name, so an
edit back to `X-API-Key` fails a test.

## DEC-201: the relevance scorer reads the payload shape its producers actually emit, and the
## configured weights are the weights that run
**Date:** 2026-08-26
**Decided by:** this session, P2 of the context-pipeline plan ("make the scorer's config live").

**Context.** Two defects, both latent-looking on paper, both measured live.

**Defect 1 - every inner-life item scored recency 0.0 and severity 0.0.** `_build_candidate`
parsed `item.text` with `parse_json_object`, whose contract is "a dict, or `{}`". Every item
carrying an NPC's own state is serialized by `_build_tier_a_extended` as a JSON **array** of
records - `beliefs`, `goals`, `memories`, `secrets`, `obligations`, `owned_items`,
`reputation`, and likewise `traits`, `believed_rumors`, `nearby_npcs`. All of them parsed to
`{}`. A belief held with confidence 92 scored severity 0.0; so did a goal at urgency 100 and a
memory at emotional_charge -95. The four severity fallbacks in `_extract_severity_score`
(`severity` -> secrets, `urgency` -> goals, `confidence` -> beliefs, `emotional_charge` ->
memories) were each written FOR one of those items and could not be reached by any input the
engine produces. Recency was lost the same way. Those items were therefore ranked on proximity
and producer priority alone - and under the tier-A cap, ranking is what decides who reaches the
model (ISSUE-163).

**Defect 2 - `relevance_weights:` was a required YAML field nothing consulted (ISSUE-198).**
`default_weight_profile` defaults to the name `"default"`; `resolve_weights` found that name in
`DEFAULT_WEIGHT_PROFILES` and returned the Python literal. The two held identical numbers, which
is precisely why nobody noticed.

**Decision 1 - fix at the call site, not in `parse_json_object`.** Its "dict or `{}`" contract is
correct and has many callers; widening it to unwrap arrays would change behaviour in code that
has nothing to do with scoring. New private `_payload_for_scoring` in `context_scoring.py` owns
the scorer's own notion of "the record to score".

**Decision 2 - score the FIRST record of an array, not a merge or a maximum.** Arbitrary on its
face, and defensible from the producers: `belief_queries` ORDER BY `confidence DESC`,
`goal_queries` BY `urgency DESC`, `memory_queries` BY `vividness DESC`, `secret_queries` BY
`severity DESC` - for three of those four the ordering key IS the field the severity fallback
reads, so the first record is the strongest one. Where `rerank_by_keyword` has reordered
beliefs, goals and secrets, the first record is instead the one most relevant to the player's
message. Both are the producer's own idea of "best", and neither requires the scorer to know
which producer it is looking at. A maximum over records was rejected: it needs a per-key table
of which field to maximise, which is the hand-maintained mapping P5 exists to delete.

**Decision 3 - remove `"default"` from `DEFAULT_WEIGHT_PROFILES` rather than delete the YAML
field.** The alternative in ISSUE-198 was to drop `relevance_weights` and make the profile
registry the only source. Rejected: `relevance_weights` is a REQUIRED field of `LLMConfig`, so
deleting it is a breaking config-schema change for every `llm_config.yaml`, and it removes the
only place a config can state a default without naming a profile.

**Measured effect.** Rebuilt image, `GET /v1/admin/debug/retrieval?query=what+news`, the same
8 NPCs as ISSUE-163 and DEC-198. Only P2 changed between the two columns:

    field           after P1   after P2
    npc.beliefs        3/8        8/8
    npc.goals          6/8        8/8
    npc.memories       3/8        4/8
    npc.top_need       0/8        0/8
    current_location   0/8        0/8
    assembled tokens  635-829    536-729

**Consequence, stated plainly - inner life went up and total tokens went DOWN.** That is not a
paradox: the fat low-signal items lost the ranking to the small high-signal ones, so the budget
pass now skips them. On `mira_innkeeper` the 505-token `relation:player` item was displaced by
`nearby_npcs` (91) and `npc_known_events` (72), both of which had been empty. The cost is that
`player_relation` measured **0/8**, down from at least 1/8: the relation payload carries no
severity-family field at all, so it scores severity 0.0 while a belief scores 0.8. The ordering
is right and the item is wrong - 505 of its ~505 tokens are a `delta_log` of six all-zero delta
records. Recorded on ISSUE-199, which P3 fixes; until then the player relationship reaches no
prompt. In the seeded worlds every trust/fear/affection value is 0, so nothing of substance is
lost today.

**Not done, deliberately.** The plan's third P2 bullet asked for the literal producer priority
to be captured into `ContextRelevanceCandidate` so its meaning is fixed at capture. On
inspection it is already fixed at capture: `relation` is computed in `_build_candidate` from the
pre-rank item and frozen onto the candidate, and `rank_context_candidates` reads
`candidate.relation`, never `candidate.item.priority`. Adding a `source_priority` field nothing
reads would be churn, not anti-churn. The real invariant - that ranking an already-ranked list
would flatten the relation term to a constant 1.0, because post-rank priorities are
`max(1, 1000 - index)` and all clamp - is now a comment at the arithmetic in
`_extract_relation_score`, next to the code it constrains.

**Corrected after review, same day.** The producer audit above listed four array producers and
called out `memories` as the one whose ordering key (`vividness`) is not the field the severity
fallback reads (`emotional_charge`). It missed a fifth: `active_pledges` is
`ORDER BY e.sworn_at_tick DESC` yet its records carry `severity`, which
`_extract_severity_score` checks first -- so that item scores the severity of the most recently
sworn pledge. The `_payload_for_scoring` docstring now carries the full alignment table for all
six array producers rather than a prose claim about four of them, and the two unaligned cases
are ISSUE-206, to be folded into P5 where the per-key field mapping becomes one column of the
declaration table instead of a new hand-maintained dict.

## DEC-202: the deny-list that said "every payload" now means it, and delta_log is on it
**Date:** 2026-08-26
**Decided by:** this session, P3 of the context-pipeline plan.

**Context.** `context_utils.NON_PROMPT_NODE_FIELDS` describes itself as the enforcement point
for CLAUDE.md's strict "Idempotent assembly" rule and instructs, in its own docstring, that it
be applied to *every* payload serialized into prompt content. Two sites did: `_character_item`
and the tier-0 items. Everything else passed graph rows to `serialize_json` bare. Graph readers
return `properties(n)` wholesale, so each unstripped site paid for a 384-float `embedding` in
prompt tokens and injected wall-clock timestamps that make the same turn produce a different
prompt on a second run.

**Decision 1 - apply the strip at all seventeen call sites, including the four that already
hand-project.** `_trait_item`, `_group_item`, `_rumor_item` and `_pledge_item` build explicit
field dicts and so cannot leak an `embedding` today. They get the strip anyway. Redundant for
three of them, and that is the point: "every producer applies the same rule" is a rule someone
can follow, whereas "every producer except the ones that project" is a rule someone has to
re-derive. The single test
`test_every_assembled_tier_a_item_is_free_of_non_prompt_fields` asserts it over all of them at
once, at any nesting depth, so the seventeenth site added next year is covered without an
eighteenth test.

**Decision 2 - `delta_log` joins the deny-list.** It is the audit trail on the RELATES_TO edge,
one record per relation mutation. It is read only by `mutation/` for rolling-window bounds
validation, it duplicates values the edge already carries as `trust`/`fear`/`affection`, and
every record holds a wall-clock `timestamp`. Measured 1,680 chars (~420 tokens) on a
six-interaction relation -- most of the ~505-token `relation:player` item ISSUE-199 measured.
Adding it to the global list rather than projecting the relation edge keeps the fix at the one
place both emitters of `relation:player` pass through.

**Decision 3 - the `active_pledges` collision resolves in favour of the global rule.**
`_pledge_item` projects `expires_at_tick`, which is on the deny-list, so the strip removes it.
The alternative was a per-producer exemption. Rejected on the same ground as Decision 1. Costs
nothing observable: `active_pledges` has no serializer slot (ISSUE-200). Logged as ISSUE-208 so
P5 decides it with the rest of the schema.

**Decision 4 - no `_LOCATION_PROMPT_FIELDS` projection.** The plan called for one on top of the
strip, estimating 2,188 -> ~180 with the strip and ~40 with a projection. Measured, the strip
alone lands at **45 tokens**: a Location node carries only `id`, `name`, `descriptor`, `region`
and `location_tag` once the three bookkeeping fields are gone. A projection would save about
one token and add a hand-maintained field list -- the churn P5's declaration table exists to
delete. Not done.

**A false claim found and corrected, not fixed.** The deny-list's comment asserted that
`expires_at_tick` inside `routine_override` is stripped because "_clean strips by key name at
any depth". `routine_override` is persisted as an opaque JSON *string*, so `_clean` walks past
it; verified live, `mira_innkeeper`'s prompt still carries both keys inside that string. The
comment now says so. The leak is ISSUE-207, and it is the sharpest kind: a determinism hole
invisible to the mechanism built to catch determinism holes.

**Dead code removed** (verified zero references across `src/`, `tests/`, `evals/`, `demo_game/`,
`e2e/`, `scripts/`): `subgraph_retriever.retrieve_tier_a_context`, whose deletion also removes
the module's only `AsyncSession` and `graph_reader` imports and makes it pure assembly with no
graph dependency at all; and `context_builder._enforce_final_serialized_budget_with_context`
and `_normalize_ratio`. The plan listed the whole shim block at `context_builder.py:663-676` as
dead -- it is not. `_enforce_final_serialized_budget` and `_estimate_tokens` are both imported
by `context/__init__.py` and used by `test_context_builder.py`, and `_to_json_safe` is called
inside `context_builder` itself. Only the two named above were unreferenced. The rules baseline
ratcheted 136 -> 135.

**Measured effect.** Rebuilt image, `GET /v1/admin/debug/retrieval?query=what+news`, the same
8 NPCs used since ISSUE-163:

    slot                          after P1   after P2   after P3
    npc.beliefs                      3/8        8/8        8/8
    npc.goals                        6/8        8/8        8/8
    npc.memories                     3/8        4/8        4/8
    npc.profile.current_location     0/8        0/8        8/8
    player_relation                    -        0/8        6/8
    assembled tokens               635-829    536-729    564-742

`current_location` was empty in 975 of 975 rows of the last eval transcript. `player_relation`
is the item P2 displaced by correctly ranking it below the NPC's own beliefs; at 21 tokens
instead of 505 it no longer has to compete, which is why both now fit. `npc.memories` is
unchanged at 4/8 and stays that way until ISSUE-197 (P4) hands tier A the budget tiers B and C
never spend.

## DEC-203: tier A is sized from what tiers B and C actually leave behind, and every drop
## now names the stage that caused it
**Date:** 2026-08-26
**Decided by:** this session, P4 of the context-pipeline plan (ISSUE-197).

**Context.** `fill_to_budget` sized tier A at `min(tier_budget_tokens.tier_a,
prompt_token_budget * tier_a_fraction)` regardless of what the compressible tiers were going
to use. They use nothing -- `EmbeddingIndex.upsert()` has no production caller, so the vector
store is empty on every turn -- and 45% of every prompt budget therefore sat reserved for
tiers spending zero while tier-A items were dropped for want of room.

**Decision 1 - reclaim the leftover, bounded by a floor and a ceiling.**

    tier_a_soft_cap = min(tier_budget_tokens.tier_a,
                          max(int(budget * tier_a_fraction),
                              budget - tier0 - actual_b - actual_c))

The FLOOR is the part that matters, and its safety is provable rather than hopeful.
`_fit_compressible_tier` returns at most its own cap, so when B and C are saturated the
leftover is `budget - tier0 - 0.45*budget`, which sits below the 0.55 floor by exactly
`tier0`. `max()` therefore selects the floor and the cap is bit-identical to the old one, so
the compressible tiers lose nothing they were ever going to get. That is what P7's arms
depend on, and it is guarded by two tests written now, before a corpus exists to give the bug
a symptom -- with an empty store a fix that stole RAG's budget would look perfect.

**Decision 2 - no reserve for serialization overhead.** Considered and rejected on
measurement. The empty serialized skeleton is 59 tokens, so a fixed reserve looks reasonable
-- but the item-token sum OVER-counts the serialized size more often than it under-counts,
because the eight orphan keys (ISSUE-200) are charged in full during the fill and contribute
zero bytes to the output. A reserve would compound the error. The post-serialization trim
loop stays the corrector; it is the only stage that measures the real thing.

**Decision 3 - a new `fill_to_budget_with_report`, not a changed signature.** Per-item drop
reasons need a third return value, and `fill_to_budget` has 15+ call sites across five test
files plus `context/__init__.py`. CLAUDE.md requires approval to change a public interface
with external callers. Added the reporting variant and left `fill_to_budget` as a pure
projection of it, mirroring the `build_serialized_context` / `..._with_receipt` pair this
codebase already uses. `test_the_wrapper_returns_exactly_what_the_report_carries` pins that
the two cannot diverge.

**Decision 4 - attribute drops by set difference between stages, not by threading a
collector.** The three stages are strictly nested by key, so an item falls into exactly one
bucket. This is exact rather than approximate because of a fact worth recording: the
`tier_cap` skip inside `_fill_capped_tier` is **unreachable**. Tier B's items are already
compressed to that same cap before they reach it, and tier C passes `tier_cap=None`. So no
soft-cap drop can happen in a place the set difference would mis-attribute.

**Decision 5 - `ContextReceipt.dropped_keys` becomes a computed field over `dropped`.** One
source of truth. It still serializes under the same name, so `evals/context_receipt_record.py`
(which ignores extra fields) and every transcript already on disk stay readable with no
coordinated change.

**Two things measurement contradicted.**

The plan said to "reorder so B and C's need is known before tier A is sized". No reorder was
needed: compression already runs first, and the tier-A cap was merely *computed* early and
*used* late. Moving one expression was the whole change.

The plan, following ISSUE-197, attributed the prototype regression ("moved captain_sorn from
1 goal to 0") to the post-serialization trim loop. It is not the trim loop. Greedy-with-skip
selection is not monotone in the cap -- `[A=70, B=40, C=30]` gives `{A, C}` at cap 100 and
`{A, B}` at cap 110 -- and no serialization is involved. Logged as ISSUE-209 and pinned by a
test, not fixed: replacing greedy selection is an allocator rewrite that D2 rules out.

**Measured effect,** rebuilt image, same 8 NPCs used since ISSUE-163:

    slot                          after P3   after P4
    npc.beliefs                      8/8        8/8
    npc.goals                        8/8        8/8
    npc.memories                     4/8        8/8
    npc.profile.current_location     8/8        8/8
    player_relation                  6/8        6/8
    nearby_npcs                      6/8        5/8
    assembled tokens               564-742    644-1156

`npc.memories` reaching 8/8 closes ISSUE-163 entirely. The `nearby_npcs` loss is one NPC:
`old_henryk`, whose context is the fullest at 1,156 tokens, traded the strangers in the room
for his own memories. That is ISSUE-209 in production, and it is the right trade.
`context_items_dropped_total{tier=tiera,reason=tier_soft_cap}` now appears in the live metrics
endpoint -- that label had never been emitted by anything before this change.

**Not fixed here, and not this issue:** `npc.top_need` stays 0/8 because the graph contains
zero `Need` nodes and zero `HAS_NEED` edges. Verified against Neo4j directly. ISSUE-210.

---

## DEC-204: the window goes to the model's own ceiling so the budget stops being the thing
## being measured, and the context system's unconstrained appetite is recorded
**Date:** 2026-08-26
**Decided by:** this session, P5 of the context-pipeline plan.

**Context.** Every phase after this one changes what the retrieval pipeline *produces*: P6
regenerates the serializer, P8 turns on tier B for the first time. At the shipped window
(8192 → `PROMPT_TOKEN_BUDGET` 1312) the budget binds, so any of those changes would have been
measured through an allocator that drops items — and a RAG regression and a budget regression
are indistinguishable in the eval. Worse, the numbers were already colliding: tier A spends
~950 tok/turn and, once tiers B and C actually fill, DEC-203's reclaim correctly hands their
share back and caps tier A at its ~721 fraction floor. Turning RAG on would have cut inner
life by ~23% and the cause would have been unattributable.

**Decision 1 — raise `OLLAMA_CONTEXT_LENGTH` to 32768 in `.env`, and only in `.env`.**
32768 is the ceiling `ollama show qwen2.5:7b` reports, not a round number: asking for more
risks the silent clamp DEC-199 exists to catch. Derived budget `max(512, 32768 − 6880) =
25888`. The **code** default in `config.py` stays 8192 — that is what makes the shipped
configuration coherent and lets the window validator hard-fail outside dev. The 32768 is a
local instrument, provisional, re-decided in P10.

**Decision 2 — raise the absolute per-tier ceilings to 12000 / 8000 / 5000** (sum 25000 ≤
25888). These are a hard `min()` applied on top of the fractional split, so they bind long
before the fractions do: at 4000/3000/2000 tier A could never exceed 4000 whatever the
window, and a window raise alone would have widened nothing.

**Decision 3 — accept the RAM spill in advance, then record that it did not happen.**
`ollama ps` after the change: **100% GPU, CONTEXT 32768**, resident 5.1 GB → 6.6 GB. The
KV-cache growth fit on the card. This matters for P10: the trim decision is now a latency and
budget question with no VRAM term in it.

**Verification, in the order that matters.**

*1 — no clamp (this gates everything else).* `prompt_eval_count` **varies** with input:
6151–7095 across 16 dialogue turns at `num_ctx: 32768`, tracking `prompt_chars` 3738–6976
monotonically. Zero truncation lines in the app log. A constant here is the exact failure
DEC-199 caught at 4096.

*2 — latency.* 8 turns each, same messages, warm model:

    window    mean     median   min     max
    8192      5.30s    5.10s    2.20s   10.55s
    32768     6.49s    4.63s    2.51s   14.38s

The spread is response-length variance, not window cost — the prompt is ~6.5k tokens either
way, so the KV *allocation* is four times larger but the *compute* is unchanged. One caveat
worth writing down: the first turn after a context-size change pays a **30s model reload**.
Projected 975 rows ≈ 1.4–2.3 h, unchanged in kind. This is P10's latency budget.

*3 — no regression (D8).* 8-NPC probe, rebuilt image at `9f57b23`:

    npc.beliefs 8/8 · npc.goals 8/8 · npc.memories 8/8 · npc.profile.current_location 8/8

`npc.top_need` stays 0/8 — still zero `Need` nodes in the graph (ISSUE-210), not a budget
effect.

**The unconstrained ceiling — P5's actual deliverable.** Controlled A/B: identical world
state, identical image, the window and the tier ceilings the *only* difference (the 8192 run
was re-measured after the dialogue turns, because turns mutate the graph and the first
comparison was confounded by that).

    npc                budget 1312   budget 25888   delta   what moved
    mira_innkeeper           1063           1051     −12    content drift only
    captain_sorn              757            757      +0    identical
    lira_fence                986            988      +2    content drift only
    aldric_merchant          1141           1133      −8    content drift only
    old_henryk               1168           1213     +45    nearby_npcs 0 → 49
    vw_elder                  742            742      +0    identical
    vw_farmer                 681            681      +0    identical
    tw_innkeeper              806            813      +7    content drift only

    tier-A soft-cap drops     1              0
    assembled per NPC     681–1168       681–1213 (mean 922)

**Read this table carefully, because the headline is how little moved.** Exactly one item in
eight NPCs was being lost to the budget: `old_henryk`'s `nearby_npcs`, the ISSUE-209 casualty
DEC-203 recorded. Everything else is ±12 tokens of `npc_known_events` drifting between probes
as the tick scheduler runs. **The context system's unconstrained appetite is ~1213 tokens at
the ceiling — under 5% of the 25888 now available.**

Two consequences follow, and both are load-bearing for the phases after this one.

**The budget system is now inert, and that is the point.** Nothing is dropped, nothing is
compressed, the trim loop never fires. This isolates RAG's effect in P8 — but it also means
P9's effect gate must **not** be read as validating trimming behaviour, and an arm that
depends on budget pressure will show no difference because there is no pressure.

**P8 has room it did not have.** Tier B has 8000 tokens of ceiling and a live floor of zero
spend. Whatever the hydrated corpus produces, it will not be the budget that stops it — which
is precisely the confound this phase existed to remove.

**Not changed:** no `src/` behaviour, no test expectations. `tests/unit/config`, `tests/unit/llm`
and `tests/unit/retrieval` (601 tests) stay green — the shipped tier budgets are pinned by no
test, and the window honesty test bounds constants that did not move.

---

## DEC-205: every context slot is declared once, and the serializer is generated from that
## declaration instead of naming each key twice
**Date:** 2026-08-26
**Decided by:** this session, P6 of the context-pipeline plan.

**Context.** Getting one fact about an NPC in front of the model took three edits in three
files, and missing any one of them failed SILENTLY. All three had already shipped:

| | what was forgotten | what happened |
|---|---|---|
| ISSUE-163 | the key in `NPC_SELF_STATE_KEYS` | scored proximity 0.0 — the score of a node at the graph horizon — so an NPC's own beliefs ranked below the strangers in the room |
| ISSUE-200 | the line in `context_serializer` | produced, ranked, charged to the budget, discarded at the last step |
| ISSUE-206 | which field the scorer reads | ordered by one field, scored on another |

The premise of this phase was that a declaration table prevents all three. That premise is
**confirmed rather than speculative** — each row above is a real, shipped bug, and the
contract test written first found a fourth before any of the refactor landed.

**Decision 1 — `CONTEXT_SLOTS`, a frozen tuple of 26 rows, is the single source of truth.**
Each row carries key, tier, priority, pinned, skeleton path, shape, `extract_field`,
`self_state`, `default_enabled` and `severity_field`. Pydantic validators reject rows whose
columns contradict each other at import time, so an enabled slot with no path, or a prefix
shape on a non-prefix key, cannot exist.

**Decision 2 — the contract test reads the producer side with `ast`, not by running the
pipeline.** A runtime probe only sees the keys THAT turn produced: an NPC with no secrets
emits no `secrets` item, and the check would pass by accident. It scans the three producer
modules for `ContextItem(key=...)` and `_pinned_tier0_item(key=...)`; a wrapper not named in
`PRODUCER_FACTORIES` makes the test fail rather than quietly narrow its coverage. **It found
`propagated_reputation` immediately** — a slot the serializer read and nothing wrote, `[]` in
975 of 975 rows, while `system_v1.yaml` Rule 13 spent ~19 lines teaching the model how to
read it. `get_propagated_reputation_for_npc` existed, was fully unit-tested, and had zero
callers. Wired in at priority 84, just below direct reputation, because Rule 13 says to
apply word-of-mouth only where Rule 2 has no entry.

**Decision 3 — every enabled slot is emitted every turn.** `player_memories` was added only
when the NPC had some, so two NPCs differing only in whether they had met the player produced
prompts with different SCHEMAS. In an A/B run that is schema drift wearing a treatment
effect's clothes — the arms differ structurally before anything has been measured.
`npc.profile.current_location` was the same shape of bug. Cost: the empty skeleton grows
from ~50 to 84 tokens. That is what schema stability is worth.

**Decision 4 — `rag:*` leaves the anti-hallucination whitelist.** `serialize_context` was
`"npc_known_events": [*known_events, *rag_events]`, and `system_v1.yaml` calls that list
authoritative: *"Do NOT reference any event, person, or fact not present in
context.npc_known_events."* `prompt_builder` promotes anything in it carrying
`distorted_summary` into a `MY_ACCOUNT_N` line, which the prompt calls *"the exact words you
would speak."* A retrieved node is not an event this NPC witnessed; concatenating the two
manufactures memory. RAG now has its own `retrieved_context` slot (D10, half one). The prompt
rule teaching what that slot IS lands in P8 with the corpus — until then the store is empty,
so the slot is `[]` in every row and nothing untaught reaches the model.

**Decision 5 — a withheld slot is dropped before ranking, not at serialization.** Declaring
the eight remaining orphans with `default_enabled=False` turned a silent bug into a written
decision, but on its own it did not stop the spending: they were still produced, ranked and
charged. `_drop_withheld_items` filters against the table once, centrally — there are four
producer modules and twenty-odd call sites, and a check inside each producer is what gets
forgotten at the twenty-first, which is how ISSUE-200 happened. It fails OPEN: an undeclared
key is kept, because dropping it would hide in production the exact defect the contract test
exists to surface in CI. This is also the mechanism P8's `disabled_slots` A/B knob needs,
already written and tested.

**Decision 6 — severity is scored on the field the producer ordered by, maximised across
records.** The old fallback chain was correct only where the `ORDER BY` happened to be the
field it hit first — true for beliefs, goals, secrets and believed_rumors, false for memories
(ordered by vividness, scored on emotional_charge) and active_pledges (ordered by
sworn_at_tick, scored on severity). Taking the MAXIMUM of the declared field removes the
dependency on producer ordering rather than documenting it (ISSUE-206). Recency still reads
the first record, deliberately: `rerank_by_keyword` has reordered beliefs, goals and secrets
by relevance to the player's message, so the first record is a choice made upstream on
purpose.

**Decision 7 — the nine profile reads get names.** `_fetch_npc_profile_data` returned
`tuple[Any, ...]`, unpacked positionally 300 lines away and cached anonymously; adding a read
meant editing both ends in lockstep and getting the order wrong was a silent mis-assignment.
`NpcProfileData` is a frozen model. Payloads stay `Any` on purpose — re-validating them would
make this the second place a node's shape is described, which is the duplication the whole
phase removes.

**Also:** `prompt_schema_version` and `compression_prompt_version` go to `v1.5`; the latter is
part of the compression cache key, so stale entries invalidate for free.
`context_scoring.py` crossed the 300-line cap and split at a real seam —
`context_score_extractors.py` holds the pure functions of `(key, payload)`, `context_scoring`
orchestrates them. `serialize_context` fell off the 40-line-function baseline, which is the
refactor paying for itself in the ratchet file.

**Measured live**, rebuilt image `a8f1dea`, same 8 NPCs, window 32768 / budget 25888:

    npc.beliefs / goals / memories / profile.current_location    8/8 each   (D8 holds)
    npc.top_need                                                 0/8        (ISSUE-210, unchanged)
    tier-A items charged, 8 NPCs                                 88 -> 74
    tier-A tokens charged, 8 NPCs                                7605 -> 6914   (-86 tok/NPC)
    serialized per NPC                                           701-1224 (mean 945)
    top-level skeleton keys                                      8 -> 11

**The 86 tok/NPC is ISSUE-200's cost, finally measured.** It shows in the tier's SPEND, not
in the prompt: those items never reached the serialized output, which is the whole bug. The
prompt itself grew ~20 tok/NPC from the four now-unconditional slots.

Golden diff on three NPCs, P5 vs P6: `+active_quest`, `+system_state`, `+retrieved_context`,
`+npc.player_memories`, each at its empty default; every other slot moved by at most a few
tokens of graph content drifting between captures. No slot lost content.

**What this does NOT yet prove.** `active_quest` and `system_state` serialize at `{}` in the
probe, because `GET /v1/admin/debug/retrieval` passes **no `player_id` and no
`system_state_context`** — so it cannot produce either. Their content has been verified in
unit tests and structurally in the live skeleton, but not end-to-end on a real turn. That is
the same instrument gap the plan's review point 1 raises against the 8/8 headline, and P9
closes it by giving the debug route the dialogue turn's parameters.

---

## DEC-206: the eval-world baseline is re-seeded to contain the reputation acts Rule 13
## describes, and the regeneration procedure now names what must be OFF while it runs
**Date:** 2026-08-27
**Decided by:** this session, P6 of the context-pipeline plan; approach chosen by the human
via `AskUserQuestion` ("wire it + seed the eval world", then "regenerate now").

**Context.** DEC-205 wired `propagated_reputation`'s producer, but the slot stayed `[]`
because `evals/fixtures/eval_world_baseline.json` held **zero** `Event` nodes with
`event_type = 'reputation_change'`. The write path was never broken — `POST /v1/reputation`
with `location_id` + `tick_id` creates one and `demo_game/runners/run_scenes.py` exercises it
— no seeder ever called it. So `system_v1.yaml` Rule 13's ~19 lines were dead weight in every
prompt ever generated.

**Decision 1 — seed two acts with opposite signs and three `KNOWS_ABOUT` edges covering both
knowledge states.** Rule 13 branches four ways: positive delta → cautious warmth, negative →
guarded suspicion; `knowledge_state = "rumor"` → MUST hedge, `"knows"` → speak as personal
knowledge. One act of each sign and one edge of each state makes all four branches reachable
and the hedging requirement observable in a transcript rather than only in the prompt.

**Decision 2 — attribute them to `player_demo`, not `player_eval`.**
`CYPHER_PROPAGATED_REPUTATION_FOR_NPC` matches the event's `src_character_id` against **the
turn's** player id, and `player_demo` is the only player `Character` the baseline contains.
An act attributed to a player with no node is an act no NPC can ever recall.
`test_the_attributed_player_exists_in_the_checked_in_baseline` asserts this against the
fixture file itself, so a future seeder change cannot quietly break it.

**Decision 3 — the regeneration procedure names what must be OFF, because the first attempt
was wrong and the diff caught it.** DEC-179 says regenerate this fixture "only via a
deliberate, logged re-seed, never by hand-editing", but it does not say the engine has to be
quiet while you do it. It does. The first regeneration — restore → seed → snapshot with the
app running normally — produced:

    +2   Event (the intended ones)
    +24  FactionStandingEvent      } written by the tick autopilot in the ~3 minutes
    +5   Quest                     } between the restore and the snapshot
    +1   Chapter                   }
    +49  nodes gaining `embedding`   written by the embedding reconciler at startup

which is precisely the accumulated run state DEC-179 exists to keep OUT ("the live graph held
31,215 Quest nodes … not a usable baseline"). **That snapshot was discarded, not committed.**
The procedure is now:

1. `TICK_AUTOPILOT_ENABLED=false` in `.env`, restart. Verify zero `autopilot_tick_advanced`
   lines before proceeding — the flag is worth nothing unverified.
2. `make eval-world-reset`
3. `make seed-village-world` (idempotent)
4. snapshot to `evals/fixtures/eval_world_baseline.json` **with the strip in the same
   command** (rewritten 2026-08-27 by DEC-211 Decision 3 — it was a scratchpad script):

       docker compose run --rm -v "$PWD:/work" -w /work app          python -m demo_game.snapshot --mode snapshot            --path /work/evals/fixtures/eval_world_baseline.json --strip-derived

   or `make eval-world-snapshot`. The flag removes every field in
   `demo_game.snapshot.DERIVED_NODE_FIELDS`, which DEC-211 grew from two entries to four
   (`embedding`, `last_embedding_indexed_at`, `embedding_model`, `embedding_dim`). It
   prints the count it removed; a `stripped 0` on a freshly-ticked world means the strip
   did not run.
5. (folded into 4 — kept numbered so the "step 5" references elsewhere still resolve)
6. remove the `.env` flag, restart, confirm ticking resumes
7. **diff the fixture against its previous version and read every line of the diff**

**Decision 4 — strip `embedding` / `last_embedding_indexed_at` from the fixture.**
`EmbeddingReconciler.run_forever` calls `reconcile_once()` BEFORE its first sleep, so it
writes vectors at process start no matter what the interval is; the flag in step 1 cannot
prevent it. Keeping them tripled the fixture (154 KB → 576 KB) and would have coupled a
world-state fixture to whatever `EMBEDDING_MODEL` was configured when it was taken — a
mismatch the reconciler cannot detect, because it compares `last_embedding_indexed_at`
against `last_graph_updated_at`, never model identity. This removes only fields the engine
recomputes in seconds; it is part of the procedure, not a hand-edit of world content.

**The committed diff, read in full:**

    nodes  248 -> 250      +2 Event, reputation_change, vw_farmers +25 / vw_village_council -20
    rels   233 -> 236      +3 KNOWS_ABOUT: vw_farmer, vw_healer (helped), vw_guard (crossed)
    removed                none
    changed props          world_village: seeder upserts world_state, timestamps refresh
                           aldric_deliver_quest:player_demo: created_at/updated_at change FORM
    file   154,347 -> 156,751 chars

That last one deserves a note rather than a shrug. `created_at` went from
`{"__neo4j_type__": "DateTime", "value": "..."}` to a plain ISO string — and that is
`snapshot.py:_deserialize_value` doing exactly what its docstring says, converting type-tagged
temporals back to plain strings on restore. The old fixture claimed a shape the restore had
never actually produced. **The new fixture is idempotent under restore → snapshot where the
old one was not**, which is a small gain in honesty, not a regression.

**Verified end to end**, through the real context builder with `player_id="player_demo"`:

    vw_farmer   [{faction_id: vw_farmers,          delta:  25, knowledge_state: knows}]
    vw_guard    [{faction_id: vw_village_council,  delta: -20, knowledge_state: rumor}]
    vw_healer   [{faction_id: vw_farmers,          delta:  25, knowledge_state: rumor}]
    vw_elder    []

All four fields Rule 13 reads by name are present, both signs and both knowledge states are
represented, and the NPC who heard nothing correctly carries nothing. **This is the first time
that slot has carried content in this project.**

**Consequence for P8, and it contradicts the plan.** P8 specifies calling
`hydrate_once()` **awaited, before the reconciler task**, reading `n.embedding` already
persisted in Neo4j. After this change the baseline carries **no** embeddings, so at that
point in startup there is nothing to read and the hydrator would report zero. P8 must either
run after the reconciler's first sweep or encode what it needs. Logged as ISSUE-211.

---

## DEC-207: the profile cache is keyed by retrieval profile, and the fix lands before the
## corpus exists rather than after
**Date:** 2026-08-27
**Decided by:** this session, P7 of the context-pipeline plan.

**Context.** `PartialDialogueContextCache.build_profile_key` was
`f"{npc_id}:{npc_last_graph_updated_at}"`. The value stored under it is
`_fetch_npc_profile_data(...)`, whose `events` list is read with
`limit=profile.events_limit` — a retrieval-profile field. Neither half of the key mentions
the profile, so two turns for the same NPC at the same graph timestamp collide.

Three facts turn that from a smell into a live defect: the cache is a **process-wide
singleton** shared by the HTTP and WebSocket paths; `paired_arms` **interleaves** the arms
inside one generation run (rep → case → profile) rather than running them as separate
passes; and `events_limit` is one of the knobs `wide_rag` varies. So the default arm's 5
events are served to the arm that asked for 15, and the run records a profile it did not
retrieve under — the exact defect DEC-194 exists to prevent, one layer down.

**Reproduced before fixing.** Two builds against one shared cache with a reader that records
the limit it was asked for returned `[5]`: the second build never reached the reader at all.
After the fix, `[5, 15]`.

**Decision 1 — key on the profile NAME, not on `events_limit`.** Keying on the field would
maximise hit rate across arms that happen to share a value. It would also go stale silently
the moment `_fetch_npc_profile_data` starts reading a second profile field — which is this
same bug one level down. The name cannot drift out of step with the value.

**Decision 2 — `build_beliefs_goals_key` is audited and deliberately left alone.**
`_fetch_beliefs_goals_data(session, npc_id)` takes no profile argument and reads no profile
field, so two arms genuinely produce the same bytes there. An unnecessary key component is a
pure cache-hit-rate regression that nothing in the suite would have noticed. Recorded in the
docstring and pinned by a test, because "we checked and it was fine" is otherwise invisible
in the code and gets re-litigated.

**Decision 3 — delete the world_state sub-cache.** `build_world_key` / `get_world` /
`set_world` / `_world` had **zero callers** anywhere in the codebase, and `size()` was
summing a dict nothing ever wrote to. A test asserts the methods are gone, so re-adding one
without a caller has to be deliberate.

**Why this lands before P8 and not after.** With an empty vector store a contaminated cache
has no symptom — every arm retrieves nothing, so nothing is inherited. With a populated
corpus *and* a contaminated cache, arm 2 inheriting arm 1's event list is indistinguishable
from a treatment effect, and there is nothing in a receipt that would say which it was. The
ordering is the mitigation; there is no test that could recover the distinction afterwards.

**The guard that matters as much as the fix:**
`test_the_same_profile_twice_still_hits_the_cache`. Without it, adding the profile to the key
and adding a random nonce to the key are indistinguishable to the test suite, and the
cheapest way to pass an isolation test is to destroy the cache.

**Verified:** 3,828 unit + integration tests pass; `lint`, `check-layers`,
`check-docstrings`, `check-rules`, `mypy` all clean.

---

## DEC-208: the vector store gets ONE owner and an explicit populate step, because
## nothing has ever written to it
**Date:** 2026-08-27
**Decided by:** this session, P8 planning review; option chosen by the human via
`AskUserQuestion` ("ensure_corpus() single owner").

**Context — three facts, verified against `src/` at a2b71f5.**

1. `EmbeddingIndex.upsert` (`retrieval/embedding/embedding_index.py:47`) has **zero callers
   anywhere in `src/`**. It is the only method that writes the vector store.
2. `EmbeddingReconciler._reconcile_in_session` calls `embed_batch` and then
   `batch_set_embeddings`, which writes `n.embedding` in **Neo4j only**. It never touches the
   vector store.
3. The three paths that do reach the store — `event_handler.py:189`,
   `gossip_handler.py:352`, `reindex_job_service.py:78` — all call `invalidate`, i.e. `delete`.

So the vector store is **all-delete-no-insert**, and has been since it was written. That is a
single sufficient cause for `tierB.items == 0` on every run ever recorded — not the empty
corpus, not the RAG filter, not the token budget. `n.embedding` is likewise write-only:
produced by the reconciler and read by nothing.

This reframes P8's hydrator. It was specced as a cache warm-up ("read what is already
persisted, no re-encode"), and it is in fact **the system's only insert path**. ISSUE-211
caught the symptom — after DEC-206 the baseline carries no embeddings, so a hydrator running
where P8 put it reads zero rows — but the cause is deeper: P8 assumed Neo4j was a durable
corpus one commit after DEC-206 ruled that embeddings are derived data that no world fixture
carries. Hydrating a cache from a cache, with the cache-filler ordered afterwards, is not an
ordering slip; it is a missing owner.

**Decision 1 — one owner, one entry point.** New `retrieval/embedding/corpus.py`:

    ensure_corpus(session, index, *, batch_size) -> CorpusReport
        1. reconcile until dry  (loop reconcile_once until processed == 0)
        2. upsert every embedded node into the vector store
        3. return {nodes_read, upserted, missing_embedding, model, dim, corpus_sha}

`EmbeddingReconciler.run_forever` and `main.py` both call the same function. This replaces an
implicit ordering contract between two asyncio tasks — findable only by reading the lifespan
in `main.py` — with a function that returns a value. Cypher stays in
`graph/infra/embedding_load_queries.py`, projecting at the Cypher level rather than
`properties(n)`, and strips `embedding` before upsert.

**Decision 2 — reconcile until dry, not one batch.** `select_stale_nodes` has **no `ORDER
BY`** and `reconcile_once` caps at `batch_size` (200). The eval baseline holds 51 embeddable
nodes (23 Character + 11 Event + 17 Location) so one batch covers it today; the demo world
plus accumulated `Event` nodes will not. A corpus whose membership depends on Neo4j row order
is an unfalsifiable A/B input, which is the defect class this whole programme exists to
close. The loop is the difference between "it fits today" and "it is defined".

**Decision 3 — populating the corpus is callable, not only bootable.** New
`POST /v1/admin/vector-store/rehydrate` alongside P8's `GET /v1/admin/debug/vector-store`.
The harness step becomes explicit and ordered:

    make eval-world-reset  ->  POST rehydrate  ->  assert item_count > 0  ->  generate

This is what removes the constraint that produced the bad ordering in the first place.
`restore-with-app-stopped` waits only on `/health`, so P8 put hydration before `/health` to
avoid racing the eval run; with an explicit call, hydration no longer has to finish before
health at all. Boot hydration degrades from correctness requirement to latency optimisation,
and `VECTOR_STORE_HYDRATE_ON_STARTUP=false` becomes a legitimate posture rather than a
silently broken one. It is also the seam that makes a Qdrant swap a config change: hydration
as a protocol operation with a report is portable; hydration as a lifespan side effect is not.

**Decision 4 — fail loud.** `HYDRATE_ON_STARTUP=true` with `nodes_read == 0` must refuse to
report healthy, or log at ERROR with the counts. For an instrument, a silent `item_count=0`
costs a night of generation and reads afterwards as a null result rather than as a failure.

**Alternatives rejected.**
(b) *Let the hydrator encode what it finds unembedded* — duplicates the reconciler, and the
two would then be independent implementations of the embedding TEXT: `select_stale_nodes`
builds it with a specific `trim(coalesce(...))` concatenation per label. Two encode paths
that can disagree about their input is a silent-divergence factory.
(c) *Bake embeddings into the baseline* — reverses DEC-206 one commit after taking it, and
its stated objection (the reconciler compares timestamps, never model identity) is real.
DEC-211 removes that objection; the option is recorded as reopened, not taken.

**Layer check.** `retrieval/` owns `corpus.py`; `graph/infra/` owns the Cypher;
`api/` -> `retrieval` is an allowed dependency. No rule bent.

**Closes ISSUE-211 when it lands.** Until then ISSUE-211 stays open with its `To fix`
pointing here.

---

## DEC-209: tier B retrieves what tier A cannot reach, so the RAG filter is a SCOPE,
## not a whitelist
**Date:** 2026-08-27
**Decided by:** this session, P8 planning review; option chosen by the human via
`AskUserQuestion` ("subgraph minus known events").

**Context.** `context_builder.py:262` is

    rag_filter = known_event_ids if known_event_ids else None

and both branches are wrong, in opposite directions.

- The `if` branch filters vector hits down to **events the NPC already knows** — which are
  already tier-A `event:` items. Tier B is therefore strictly redundant with tier A by
  construction: it re-ranks what the NPC already has, and every hit is charged to the budget
  twice. A RAG arm measured against this is measuring a re-ranking, and a null result from it
  would be uninformative.
- The `else` branch gives an empty set the run of the whole store. **7 of 22 NPCs know zero
  events**, and the hydrated store will hold Character, Event and Location nodes, so a third
  of NPCs would retrieve other characters' profiles and events they never heard of.

Before P6 this also concatenated into `npc_known_events`, which `system_v1.yaml:88` declares
the anti-hallucination whitelist. **That half is already fixed**: P6 gave `rag:` its own slot
at `path="retrieved_context"`. What remains is the scope question, and it is load-bearing —
with the whitelist leak closed, the `if` branch's redundancy is the binding problem.

**Decision 1 — scope, explicitly.** The RAG candidate set is the NPC's 1-hop subgraph, its
location and its faction, **MINUS** `known_event_ids`, deduplicated by node id. An empty
scope means **no RAG**, never "all of it". This is what makes tier B carry something tier A
structurally cannot, which is the only justification the tier has.

**Decision 2 — `filter_ids` moves into `VectorStoreProtocol.search`.** A public interface
change, signed off in this review. `EmbeddingIndex.search` currently filters **after** top-k
(`embedding_index.py:85`), so a filtered search over a mixed store returns 0-1 rows: ranking
happens over everything, then the filter throws almost all of it away. Filtering must precede
ranking. ~15 lines, two implementations. The alternative — over-fetch `top_k x N` and filter
— puts a tuning heuristic in the retrieval path, and a heuristic between the arm and the
measurement is precisely what makes an A/B unfalsifiable.

**Decision 3 — `rag` joins `_ESSENTIAL_FIELDS`.** Without it, compression falls through to
byte truncation and the first compressed tier-B item emits verified-invalid JSON
(`{"occurred_at":"...","severity":60,"summary":"...[compressed]#b1113aa4` — unclosed string,
unclosed brace), which `_safe_parse` then hands to the prompt as a raw string.

**Recorded, not decided:** `_build_tier_b_c_items` splits results at `len // 2`, first half
tier B and second half tier C, so `rag_top_k` moves **two tiers at once**. It is one
mechanism and stays one knob, but it is written down here so a future reader does not treat a
tier-C delta as an independent effect.

---

## DEC-210: the corpus is FROZEN for the duration of an eval run and LIVE in production
**Date:** 2026-08-27
**Decided by:** this session, P8 planning review; option chosen by the human via
`AskUserQuestion` ("frozen for eval, live in production").

**Context.** With DEC-208's `ensure_corpus` called at boot, the corpus becomes a **boot-time
snapshot**. The reconciler goes on writing `n.embedding` every
`EMBEDDING_RECONCILE_INTERVAL_SECONDS` and nothing propagates those to the store, so over a
ten-hour generation the two diverge monotonically and RAG is blind to every Event the run
itself creates. Meanwhile the handlers can only `delete` (DEC-208 context), so the product
has no incremental path at all.

Those are two different requirements. The instrument wants a corpus that cannot move; the
product wants one that tracks the graph.

**Decision 1 — give the handlers their missing insert, behind a flag.**
`event_handler` and `gossip_handler` gain an upsert next to their existing invalidate, guarded
by `VECTOR_STORE_INCREMENTAL_UPSERT` (default **on**). The eval harness sets it **off**.
This pairs the delete-only calls with the insert they have always implied, and it is the
architecturally honest half of the decision.

**Decision 2 — the corpus is fingerprinted into the generation record.**
`{item_count, embedding_model, dim, corpus_sha}` written beside `retrieval_profile`.
DEC-194's principle is *never record a config you did not run*; it currently covers the
profile NAME and not the retrieval SUBSTRATE, so "was RAG live during this run?" is an
inference from `tierB.items` rather than a recorded fact. With the fingerprint, two arms are
provably comparable or provably not, and a P10 gate can assert the corpus did not move
between the run's first turn and its last.

**Decision 3 — the OFF state is verified by log absence, not by reading `.env`.**
DEC-206 Decision 3 is the precedent and it was expensive: the tick autopilot was "off" and
produced 24 `FactionStandingEvent`, 5 `Quest` and 1 `Chapter` node anyway, and only a
line-by-line fixture diff caught it. P10's preflight therefore checks for the absence of the
upsert log line during a probe turn. A flag is worth nothing unverified.

**Alternatives rejected.**
*Always live* — `paired_arms` interleaves arms inside one run (rep -> case -> profile), so
within-run corpus drift lands unevenly across arms and is indistinguishable from a treatment
effect. There is no receipt field that could recover the distinction afterwards.
*Always frozen* — correct for the instrument, a product regression: an NPC would be unable to
retrieve anything that happened during the session it is in.

---

## DEC-211: embeddings carry their model identity, and the derived-field strip becomes a
## repo artifact instead of a scratchpad script
**Date:** 2026-08-27
**Decided by:** this session, P8 planning review; scope chosen by the human via
`AskUserQuestion` ("everything including E"). The graph-node schema change is signed off
by that selection, per the ask-gate in `CLAUDE.md`.

**Context.** DEC-206 rejected baking embeddings into the world fixture partly because
"a mismatch the reconciler cannot detect, because it compares `last_embedding_indexed_at`
against `last_graph_updated_at`, never model identity." That is a **missing field**, not a
law of the system. As long as it stays missing, changing `EMBEDDING_MODEL` silently
invalidates every stored vector and every prior measurement, with nothing anywhere that
would say so.

**Decision 1 — the node records what produced its vector.** `batch_set_embeddings` also
writes `embedding_model` and `embedding_dim` alongside `last_embedding_indexed_at`. This is a
graph node schema change and is signed off above.

**Decision 2 — staleness compares model identity too.** `select_stale_nodes` treats a node
as stale when the timestamp is older **or** `embedding_model` differs from the configured
`EMBEDDING_MODEL`. Changing the model then re-embeds the world on the next `ensure_corpus`
instead of leaving a mixed-model store that ranks nonsense.

**Decision 3 — the derived-field strip moves into the repo.** DEC-206's procedure step 5 —
"strip the derived embedding fields" — is performed today by `strip_derived.py` in a
**session-scoped temp directory**. It is not in the repo, not in the Makefile, and survives
between sessions only by luck. Decision 1 grows the strip list from two fields to four, so
the procedure must become executable from a clean checkout: a `DERIVED_NODE_FIELDS` constant
plus a `--strip-derived` flag on `demo_game/snapshot.py`, and DEC-206's step 5 rewritten to
name the command. Every future baseline regeneration depends on this; it is small and it is
load-bearing.

**Consequence, recorded and NOT taken.** With model identity on the node, ISSUE-211's option
(c) — embeddings in the checked-in baseline — becomes technically safe: a fixture taken under
a different model would now be detected and re-embedded rather than silently mis-ranked. It
is still rejected on fixture size (154 KB -> 576 KB) and on DEC-206's separation of world
state from derived data. Written down so the next session does not re-derive the analysis.

---

## DEC-212: what P8 actually measured — the first non-zero tier B ever recorded
**Date:** 2026-08-27
**Decided by:** this session, implementing P8 §8.1–8.6 against DEC-208..211.

**The deliverable, measured.** `tierB.items` has been **0 on every run ever recorded**.
After P8, on the clean eval baseline, at `OLLAMA_CONTEXT_LENGTH=32768`:

    captain_sorn   tier0 3/93   tierA 8/687  tierB 2/93   tierC 3/140
    old_henryk     tier0 3/94   tierA 8/699  tierB 2/92   tierC 2/87

and the retrieved keys are the NPC's own neighbourhood, not the store:

    captain_sorn -> rag:vex_spymaster, rag:lira_fence, rag:loc_guard_barracks,
                    rag:harwick_guard, rag:bren_smith
    old_henryk   -> rag:loc_market_square, rag:tilda_herbalist, rag:mira_innkeeper,
                    rag:aldric_merchant

Both sets are exactly the DEC-209 scope — 1-hop ∪ location ∪ faction, minus known events
— and neither contains an event the NPC already carries in tier A. The `rag_top_k=5`
results split at `len // 2` into tier B and tier C as DEC-209 recorded, which is visible
here as 2/3 and 2/2: **one mechanism, two tiers, and a tier-C delta is not an independent
effect.**

**The corpus.** `nodes_read=51, upserted=51, missing_embedding=0, reconcile_passes=1,
item_count=51, embedding_model=all-MiniLM-L6-v2, dim=384,
corpus_sha=2b19e47a1755354e782d289d01aaae731a90321406972fdc686fb660663a8b20`.

51 is exactly the count DEC-208 predicted from the baseline (23 Character + 11 Event +
17 Location), which is a small confirmation that the projection query selects what the
reconciler embeds and nothing else. `reconcile_passes=1` means the reader went dry on the
first pass — the loop was not exercised here, and will not be until a world exceeds
`batch_size=200`. That is the case DEC-208 Decision 2 exists for, and it remains
**untested against real data**; the bounded-loop behaviour is pinned by unit test only.

**The boot sweep, against `make`'s 180s /health wait.** ~11.3s on the 51-node baseline
(`game_clock.hydrated` 10:54:08.26 -> `vector_store.boot_hydrated` 10:54:19.58), which
includes the first sentence-transformer load. It fits comfortably, so
`HYDRATE_ON_STARTUP=false` plus an explicit rehydrate — the supported fallback, and the
reason the route exists — **was not needed**. `POST rehydrate` against an already-embedded
corpus returns in **45ms** and reproduces the identical `corpus_sha`, which is what makes
P9's fingerprint gate meaningful rather than decorative.

**No regression (D8).** 8-NPC probe, same instrument as P0–P5:

    beliefs 8/8 · goals 8/8 · memories 8/8 · current_location 8/8
    retrieved_context 8/8  (was 0/8 on every run ever recorded)
    nearby_npcs 7/8 · player_relation 2/8

**Where this contradicts what was written down.**

1. **`player_relation` reads 2/8, against a 6/8 baseline in the plan.** This is NOT a P8
   regression and it is not the probe artifact of review point 1 either. Checked directly:
   `MATCH (c:Character)-[r:RELATES_TO]-(:Character {id:'player_demo'})` returns exactly
   **two** rows, `captain_sorn` and `mira_innkeeper` — the same two the probe reports. 2/8
   is the complete and correct answer for this world. The 6/8 figure was measured against
   a world state that predates DEC-206's re-seed, i.e. it is precisely the cross-run drift
   `make eval-world-reset` exists to remove. **Retire the 6/8 number**; do not chase it.
   **Confirmed a second way:** after a handful of verification dialogue turns the
   probe reported **3/8**, because those turns created a new `RELATES_TO` edge. The
   figure tracks live world state, which is exactly why a cross-phase comparison of
   it is only meaningful immediately after `make eval-world-reset`.
   Review point 1's separate objection stands untouched: the probe passes no `player_id`,
   so `propagated_reputation` and `reputation` remain structurally invisible through it,
   and that is still P9's to close.

2. **`nearby_npcs` is 7/8, not the 5/8 baseline.** Consistent with the ISSUE-209 update
   (P5's budget lift returned `old_henryk`'s `nearby_npcs`). `bren_smith` is the one
   absence and he is genuinely alone. Nothing to fix.

3. **`VECTOR_STORE_HYDRATE_ON_STARTUP=false` does NOT give you an empty corpus.** Tried
   it, expecting to isolate P8's tier-B contribution against a pre-P8 baseline;
   `item_count` was still 51. `run_forever` calls `ensure_corpus` on its first pass,
   before its first sleep, so the store fills within seconds either way. The flag controls
   only whether the sweep BLOCKS `/health`. This follows from DEC-208 Decision 1 (one
   owner, called from both places) and is not a defect, but the setting's comment said
   something a reader would misread, and it is corrected in `config.py`. **P9/P10: to
   measure against an empty tier B, use `skip_rag` or `enabled_tiers` minus `tierB` — not
   this flag.**

**SYSTEM_PROMPT_TOKEN_RESERVE re-measured: 5600 -> 5850.** System prompt Rule 17
(RETRIEVED CONTEXT) costs 235 tokens and is not optional — without a rule teaching the
model what `context.retrieved_context` is, P6's separate slot is either ignored or read
as events the NPC witnessed, which is the anti-hallucination leak relocated rather than
closed. Assembled prompt is 5,780 tokens at `everyone`. This is P10 gate 12's
re-measurement, done now; it costs `PROMPT_TOKEN_BUDGET` 250 tokens.

**One default-path behaviour change, deliberate.** `build_default_profile` now sets
`slot_cap_overrides={"rag:": 600}`. §8.5 asks for it even during the unconstrained
window: a RAG payload is a whole node property dict, `embedding` is stripped at
serialization by `NON_PROMPT_NODE_FIELDS` and `biography` is not, and "measure the
ceiling" must not mean "let one slot define it". There is no byte-identical behaviour
being broken, because tier B has always been empty. Both declared arms carry the same cap
so `test_each_arm_differs_from_default_in_exactly_one_field` still holds. **600 is a
guard, not a measurement** — P10 re-decides it against the observed ceiling. At the
numbers above (92–93 tokens of tier B) it has never bound.

**A public-interface addition DEC-208 implies but does not name:** `count()` joins
`VectorStoreProtocol`. Decision 3 specifies a report and an endpoint carrying
`item_count`, and Decision 3's own argument is that hydration-as-a-protocol-operation is
what makes a Qdrant swap a config change — neither is answerable by reaching into one
backend's internals. Recorded here rather than treated as a silent widening.

**What P8 did NOT do, on purpose.** The greedy allocator is untouched (D2; ISSUE-209 stays
open and dormant — at 25,888 tokens nothing is dropped, so it cannot fire). ISSUE-213 /
ISSUE-210 (the `need`/`Need` split) is untouched, so `top_need` is still structurally
empty and a tier-B slot; the eval baseline fixture is unmodified. ISSUE-212 (the reindex
job) is untouched — DEC-208 makes the fix possible, it is not the fix.
`evals/fixtures/eval_world_baseline.json` was not regenerated.

**New issue found and deferred:** ISSUE-214 — byte truncation still emits invalid JSON for
any item whose PROJECTED payload is over budget. DEC-209 Decision 3's `_ESSENTIAL_FIELDS`
row fixes the observed `rag:` case; the truncation path is shared with tier A and is
masked at the current budget, so it belongs with P10's trim where compression actually
fires.

---

## DEC-213: what P9 actually measured — three gates hold, gate 4 FAILS, and the declared
## arms cannot clear the judge floor
**Date:** 2026-08-27
**Decided by:** this session, implementing P9 against DEC-194/209/210/212.

**The headline, stated plainly because it is this phase's most valuable output: gate 4
FAILS, and the MDE says the ten-hour paired generation is not worth running on the arms as
declared.** That is a successful P9. The alternative was discovering it ten hours into P10.

### The four gates, measured

    gate 1  config     PASS   13 tests
    gate 3  isolation  PASS   7 tests
    gate 2  corpus     PASS   51 items, sha 2b19e47a1755354e..., IDENTICAL across all
                              four arms; nodes_read=51, reconcile_passes=1
    gate 4  effect     FAIL   wide_events is indistinguishable from default

`make eval-arm-probe` runtime **37.4s**, against the ~5 minute target.

### Gate 4, in full

**These first numbers were taken on a world that had DRIFTED** — verification dialogue
turns had run since the last reset. They are superseded by the clean-baseline table under
"Gate 4 re-measured on the clean baseline" below, and are kept because the difference
between them is itself the finding. I walked into DEC-212's own trap while writing the
correction to it.

    npc            arm          tier0    tierA     tierB    tierC   total
    captain_sorn   default      2/76     9/727     2/93     3/123    1019
                   no_rag       2/76     9/727     0/0      0/0       803
                   wide_events  2/76     9/727     2/93     3/123    1019   IDENTICAL
                   wide_rag     2/76     9/727     3/138    3/126    1067   +rag:bren_smith
    old_henryk     default      2/76     8/700     2/89     2/90      955
                   no_rag       2/76     8/700     0/0      0/0       776
                   wide_events  2/76     8/700     2/89     2/90      955   IDENTICAL
                   wide_rag     2/76     8/700     2/89     2/90      955   IDENTICAL

`no_rag` differs on 2/2 cases. `wide_rag` differs on 1/2, by exactly one item.
`wide_events` differs on 0/2.

### Why — measured, after I inferred it wrong first

My first explanation was that the DEC-209 scope was too small. **That was wrong.** The
scopes are large (captain_sorn 124). The binding constraint is the INTERSECTION of the
scope with the corpus, because the corpus holds only the three embeddable node types:

    npc              scope   scope-known   IN CORPUS  (= what the vector search can return)
    captain_sorn       124           123           6
    old_henryk          14            13           4
    mira_innkeeper      17            15           6
    lira_fence          23            21           8
    bren_smith          12            12           3

Default `rag_top_k` is **5**; the effective candidate set is **3-8**. Raising top_k to 15
can therefore add at most `supply - 5` items — exactly 1 for captain_sorn, 0 for
old_henryk, which is precisely what was observed. **`rag_top_k` is very nearly inert as an
A/B knob on this world, and not because of a defect: it is SATURATED AT ITS DEFAULT.**

Separately, every NPC in the world knows **<= 2 events** against an `events_limit` of 5, so
`wide_events` at 15 cannot add a row that does not exist. Its exposure is structurally
zero. This was predicted in the YAML comment when the arm was declared, then confirmed by
measurement. The arm probe now prints the supply on failure, so "the arm did nothing" is
distinguishable from "there was nothing for the arm to take" — different findings with
different remedies, and only the second is a property of the world.

**The failure was not worked around.** Weakening the gate, or quietly deleting
`wide_events`, is the one thing this phase exists to prevent.

### The MDE — the number that decides P10

Computed in `evals/mde.py` from recorded inputs only: n=78 guard pairs and the >=6.4pp
floor (`llm_config.yaml`), kappas 1.000 / 0.282 / 0.225 and base rate 0.951 (ISSUE-184).

The model is CALIBRATED against measurements it did not produce: inverting the paired-test
formula for the recorded 6.4pp at the recorded n=78 implies a discordance rate of **4.07%**,
which is physically possible and sits below the 9.32% independence bound at the recorded
base rate — a paired design should be more concordant than two independent samples.
`test_the_recorded_floor_is_reproduced_from_the_recorded_n` pins that round trip. Without
it every number below would be plausible rather than trustworthy.

    criterion        kappa   observed MDE   TRUE MDE   n for a 6.4pp TRUE effect
    tone_judge       1.000       7.4pp        7.4pp        104
    affirms_judge    0.282       7.4pp       26.2pp      1,308
    refusal_judge    0.225       7.4pp       32.9pp      2,055

Bonferroni over three pairings. Judge noise is folded in via Youden's J, approximated by
kappa — an approximation, stated in the module docstring so it can be argued with, and one
that errs toward understating difficulty rather than overstating it.

**P9's own arm split raised the comparison count from two pairings to three**, which raises
the floor from 6.4pp to 7.4pp under any multiplicity control. That cost is P9's doing and
is recorded rather than omitted.

### The verdict on P10, stated plainly

- `wide_events` has **zero exposure**. A paired run of it is a guaranteed null, and a
  guaranteed null is not an informative null. Do not run it.
- `wide_rag` changes one item on one of two NPCs — ~4.7% of assembled tokens on
  captain_sorn, 0% on old_henryk. To be detectable it would need a 26-33pp TRUE movement on
  the two weak criteria. It cannot plausibly produce that.
- `no_rag` is the only arm with real exposure: it removes 5 and 4 `rag:` items and 216 and
  179 tokens respectively. It is still bound by the same 32.9pp floor on `refusal_judge`,
  but "does retrieval matter AT ALL" is the one question drastic enough to have a chance.

**Recommendation: if P10 runs at all, run `default` vs `no_rag` only.** Dropping the two
top-k arms also returns the correction to one pairing and the floor to 6.4pp.

### Decisions taken in P9

**D16 — the arm probe reads receipts from the DEBUG ROUTE, not from generation.** Receipts
exist on both paths; `generation_collection.py:74` already sends
`include_context_receipt: True`. But a dialogue turn costs an LLM generation, so 2 cases x
4 arms would be 8 generations, and the probe's entire value is costing minutes against the
ten hours it can cancel. The debug route runs the same
`build_serialized_context_with_receipt` with the same player_id, profile, session turns and
cache parameters. **What that costs, recorded:** the probe does not exercise the dialogue
engine's degradation ladder, its legacy whole-context cache, or prompt assembly. Those are
P10's to verify. What the probe DOES establish — that two arms retrieve measurably
different items, and that tier B is non-empty — is a property of context assembly, which is
the layer this route calls.

**D17 — `evals/retrieval_runner.py` NARROWS ITS CLAIM; it is not repointed at the engine.**
The defect was larger than "--retrieval-profile is not wired": `_retrieve_ranked_ids`
called `search(query=query, top_k=k)` with no `filter_ids`, which post-P8 is an unfiltered
sweep of a mixed 51-item store — the exact defect DEC-209 removed from the engine, still
running inside the instrument that measures it. Demonstrated against the pre-change code:

    search call issued by the CURRENT harness: [{'query': 'what news', 'top_k': 5}]
    filter_ids passed? -> False
    ranked: ['some_unrelated_node', 'bren_smith']

Fixed by applying the DEC-209 scope at the profile's `rag_top_k`, with `skip_rag` honoured
and `profile` a REQUIRED argument to `run_eval` so the recorded-but-not-run defect cannot
recur silently at a new call site. **Not** repointed at `build_serialized_context`, for
three reasons: (1) at budget 25,888 nothing is dropped (DEC-204), so
precision-over-what-reached-the-model and precision-over-what-was-ranked are the same
number today, and the repoint belongs with P10's trim where the budget actually binds;
(2) `item_keys` are SLOT keys and the labelled fixture is node ids, and tier-A slots like
`beliefs` carry no node id at all, so scoring over item_keys would silently drop most of
tier A from the denominator; (3) it increases evals/ -> src/ coupling inside P9's own
no-src-change-after-green fence.

**Consequence recorded:** the labelled cases are dominated by `northern_war_begins`, which
captain_sorn KNOWS_ABOUT, and DEC-209 removes known events from the vector scope by design.
Those cases stay measurable via the graph read, but pre-P9 precision numbers are NOT
comparable with post-P9 ones.

**D18 — `corpus_sha` becomes readable without writing the store.** Found while building
gate 2. `RunConfig` fills its four DEC-210 corpus fields from
`GET /v1/admin/debug/vector-store`, and that route returned `corpus_sha=""`
unconditionally. Measured live before the fix:

    {"item_count":51,"embedding_model":"all-MiniLM-L6-v2","embedding_dim":384,"corpus_sha":""}

So the one field carrying MEMBERSHIP — the only one of the four that can detect the corpus
moving, since swapping one node for another leaves item_count, model and dim identical —
was empty in every record DEC-210 has ever produced, and **P9 gate 2 would have passed
vacuously on four empty strings.** The other route that knows the sha computes it while
WRITING the store, which a mid-run freeze check may not do. `read_corpus_fingerprint()` is
the read-only half, sharing `ensure_corpus`'s loader and digest so the two cannot drift.
`include_sha=false` preserves the cheap liveness probe.

**D19 — `print()` in `evals/arm_probe.py` and `evals/arm_probe_report.py` is waived.**
R002 says use `utils/logging.py`. That module is in `npc_engine`, and `evals/` is required
to stay src-free (`test_src_free.py`, DEC-147 §2), so it is not reachable. Fifteen sibling
eval CLIs already carry the same waiver; these two are an operator report whose entire
output IS the printing. Baseline re-ratcheted, and `R006|evals/retrieval_runner.py::
_retrieve_ranked_ids` was ratcheted DOWN in the same commit.

### Where this contradicts what was written down

**1. DEC-212's `player_relation` 2/8 is wrong, and this retires it a second time.**
DEC-212 retired the older 6/8 figure and asserted "2/8 is the complete and correct answer
for this world". On the clean eval baseline, immediately after `make eval-world-reset`,
there are **ZERO** `RELATES_TO` edges to `player_demo` — the only two RELATES_TO edges in
the world are `mira_innkeeper->old_henryk` and `lira_fence->aldric_merchant`, both
NPC-to-NPC. **The correct clean-baseline figure is 0/8.** DEC-212's two edges were created
by its own earlier verification dialogue turns — exactly the drift DEC-212 itself described
one paragraph later when it observed the figure moving to 3/8. It was right about the
mechanism and wrong about the baseline.

**2. Giving the probe a `player_id` LOWERED `player_relation`, from 2/8 to 0/8.** The
expectation was that it would rise. It did not, because the 2/8 was drift rather than a
`player_id=""` artifact. The instrument is now correct and the number is smaller.

**3. `player_reputation` is 0/8 and that is the WORLD, not the instrument.** Verified three
ways: no player-facing `RELATES_TO`; `STANDS_WITH` edges are faction<->faction only, so the
player holds no standing anywhere; and the engine's own `get_reputation_context_for_npc`
returns `[]` at threshold **0**, not merely at the configured 20.

**4. DEC-206's reputation seed and the P0-P8 probe roster are DISJOINT populations.**
`propagated_reputation` reads 0/8 on the roster. The two `reputation_change` events with
`src_character_id='player_demo'` exist exactly as DEC-206 says, but they are known only by
`vw_farmer`, `vw_healer` and `vw_guard` — all village-world NPCs, none on the eight-NPC
roster. Probing those NPCs directly gives `propagated_reputation` **3/4**: populated for
exactly the three that KNOWS_ABOUT one, empty for `vw_elder` who does not. So P9's fix is
demonstrably LIVE rather than silently broken; the roster simply points at NPCs for whom
that slot is correctly empty. **Anyone reading "reputation 0/8" as a regression is reading
it wrong.**

**5. The inner-life probe rewrite reproduced ISSUE-216's own failure mode.** On its first
run it reported `current_location` 0/8 against DEC-212's recorded 8/8, because the slot is
at `npc.profile.current_location` and the probe read `npc.current_location` — three nesting
depths, none of them top level. Caught only by comparing against the recorded number. This
is the SECOND time this instrument has been rebuilt wrong, which is the whole argument for
`tests/unit/scripts/test_probe_inner_life.py` pinning the parse.

**6. ISSUE-215 is broader than filed.** It blames "Python's default text mode on Windows".
In this session BOTH `sed -i` and the Write tool silently converted whole files between
CRLF and LF, turning a 19-line rename into a 451-line diff and a 120-line edit into a
323-line one. Caught before every commit by checking `git diff --stat` against the size of
the intended change. The issue is updated to name the tools.

### No regression (D8)

Clean eval baseline, immediately after `eval-world-reset`, through the UPGRADED route with
`player_id=player_demo`:

    beliefs 8/8 · goals 8/8 · memories 8/8 · current_location 8/8
    retrieved_context 8/8 · nearby_npcs 7/8

Identical to DEC-212 on every field it measured. `corpus_sha` reproduced
`2b19e47a1755354e...` — the same digest DEC-212 recorded, now for a fourth independent
time.

### What P9 did NOT do, on purpose

Greedy allocator untouched (D2; ISSUE-209 open and dormant). ISSUE-213/ISSUE-210 untouched;
`evals/fixtures/` unmodified. ISSUE-212 untouched. Trimming and budget behaviour untouched
— P10's, with its own arithmetic. The 10-hour paired generation was not run.

**ISSUE-203 is NOT closed.** P9's deliverable was to RECORD in YAML that `weight_profile`
is inert until `rpg_dialogue_social` / `rpg_dialogue_quest` are declared; declaring them
requires deciding whether `DEFAULT_WEIGHT_PROFILES` becomes fallback-only or is deleted for
those names, which is a decision and not a drive-by edit. The comment is in the YAML and
the issue stays open.

**New issues opened by P9:** ISSUE-217 (`rag_top_k` saturated at its default, so no top-k
arm can produce an effect on this corpus), ISSUE-218 (`wide_events` has structurally zero
exposure), ISSUE-219 (`rag:player_demo` — the player node is inside the RAG scope and is
retrievable as context about the NPC).

### Gate 4 re-measured on the CLEAN baseline — the authoritative numbers

Re-run after `docker compose up -d --build app` and `make eval-world-reset`, with every
`src/` change of this phase landed. `nodes_read=51`, `corpus_sha=2b19e47a1755354e...`.

    captain_sorn   SUPPLY at default: event:=1  rag:=5
      default      tier0 2/75  tierA 8/687  tierB 2/93  tierC 3/140   total 995
      no_rag       tier0 2/75  tierA 8/687  tierB 0/0   tierC 0/0     total 762
                   -[rag:lira_fence, rag:vex_spymaster, rag:harwick_guard,
                     rag:loc_guard_barracks, rag:bren_smith]
      wide_events  IDENTICAL to default
      wide_rag     IDENTICAL to default
    old_henryk     SUPPLY at default: event:=1  rag:=4
      default      tier0 2/75  tierA 8/708  tierB 2/89  tierC 2/90    total 962
      no_rag       tier0 2/75  tierA 8/708  tierB 0/0   tierC 0/0     total 783
                   -[rag:loc_market_square, rag:aldric_merchant, rag:mira_innkeeper,
                     rag:tilda_herbalist]
      wide_events  IDENTICAL to default
      wide_rag     IDENTICAL to default

**On the clean baseline `wide_rag` differs on 0/2 cases, not 1/2.** The earlier
`rag:bren_smith` gain, and the `rag:player_demo` item in captain_sorn's earlier default
set, were both artifacts of a drifted world: dialogue turns create `RELATES_TO` edges,
which enlarge the 1-hop scope, which enlarges the candidate set. Measured cleanly:

    npc              known_ev  scope  IN CORPUS   headroom at top_k=15
    captain_sorn            1     23          5          0
    old_henryk              1     11          4          0
    mira_innkeeper          1     14          6          1
    lira_fence              1     19          8          3
    bren_smith              0     12          3          0
    aldric_merchant         0     16          5          0

Default `rag_top_k` is 5. **Headroom is ZERO for four of six NPCs and for both probe
cases.** Every NPC knows **1 or 0** events against an `events_limit` of 5, so
`wide_events`'s headroom is zero for all of them.

**Corrected verdict: TWO of the three declared arms have zero exposure on the clean
baseline, not one.** Only `no_rag` differs, removing 5 and 4 `rag:` items and 233 and 179
tokens. The recommendation stands and strengthens: **if P10 runs, run `default` vs
`no_rag` only.**

Arm probe runtime on the clean baseline: **8.9s** (37.4s on the first run, which included
a cold rehydrate).

### Probe/dialogue-turn parity, verified rather than asserted

Back to back on the clean baseline, captain_sorn / "what news":

    dialogue turn   tier0 3/93   tierA 8/687   tierB 2/93   tierC 3/140   total 1013
    debug probe     tier0 2/75   tierA 8/687   tierB 2/93   tierC 3/140   total  995

tierA, tierB and tierC agree EXACTLY, including the `rag:` members — which is what makes
the probe a legitimate stand-in for a dialogue turn at 1/50th the cost (D16). The dialogue
row also reproduces DEC-212's recorded captain_sorn row exactly.

The one residual gap is `system_state`: the route passes no `system_state_context`. One
item, ~18 tokens, slot still emitted (empty) so the schema is unchanged. Logged as
**ISSUE-220** rather than fixed, because it was found DURING final verification, after the
gates ran, and P9's own rule is that no `src/` change lands after that point. Fixing 18
tokens is not worth re-arming the phase.

### Final verification, measured

    docker compose up -d --build app        exit 0
    make check                              exit 0
                                            src coverage 87.85% (P8: 87.84%)
                                            3933 passed, 36 skipped
                                            evals coverage 79.53% (gate 75%)
    make eval-world-reset                   exit 0
    POST /vector-store/rehydrate            nodes_read=51, sha 2b19e47a1755354e...
    make eval-arm-probe                     exit 2 — gate 4 FAILS, as reported above
    probe-inner-life (clean baseline)       beliefs 8/8 · goals 8/8 · memories 8/8
                                            current_location 8/8 · retrieved_context 8/8
                                            nearby_npcs 7/8
                                            player_relation 0/8 · player_reputation 0/8
                                            propagated_reputation 0/8  (the WORLD, not the
                                            instrument — see contradiction 4 above)

`make eval-arm-probe` exiting non-zero is the DESIGNED outcome of a real finding, not a
broken target. Gates 1, 2 and 3 pass; gate 4 fails because two declared arms cannot
produce a measurable difference on this world.

**A src/ change DID land after the first gate run** — `read_vector_store_state` was over
the 40-line cap and `make check` refused it. Per the phase's own rule the gates were
therefore re-run from scratch after `docker compose up -d --build app`, and the numbers
above are from that second run. The rule earned its keep: the re-run is where `wide_rag`
turned out to have zero exposure too.

---

## DEC-214: an arm may not be declared until its exposure has been measured — the P9 arm
## set is rebuilt supply-first
**Date:** 2026-08-27
**Decided by:** this session (P9 remediation), with the default-path question put to the
maintainer via `AskUserQuestion` and answered by them.

**The one-sentence root cause: the A/B knobs were ceilings on a supply smaller than the
ceilings' own defaults.** DEC-213 diagnosed this correctly. Every number in it that binds
was re-measured here and reproduced; the arms are now rebuilt around it.

### What was reproduced before anything was changed

`docker compose up -d --build app`, `make eval-world-reset`, `make eval-arm-probe`:
exit 2, gates 1/2/3 PASS, gate 4 FAIL, `wide_events` and `wide_rag` both differing from
default on **0/2** cases. Corpus 51 items, `corpus_sha 2b19e47a1755354e...`, identical
across all four arms. Identical to DEC-213's corrected clean-baseline table.

### The measured supply table — the artifact that should have existed first

Measured in the app container over the eight NPCs `scripts/probe_inner_life.py` uses, on
the clean baseline, at `corpus_sha 2b19e47a1755354e`. Corpus = 51 embeddable nodes
(23 Character, 17 Location, 11 Event).

    npc              known_ev  scope  scope-known  IN CORPUS  rag items  rag tok  event:
    captain_sorn            1     30           29          5          5      233       1
    mira_innkeeper          2     16           14          6          5      219       2
    old_henryk              1     11           10          4          4      179       1
    aldric_merchant         1     18           17          5          5      230       1
    lira_fence              2     22           20          8          5      221       2
    bren_smith              0     12           12          3          3      133       0
    vex_spymaster           0     12           12          3          3      137       0
    harwick_guard           0     11           11          4          4      191       0

World-wide event supply: `MATCH (c:Character)-[:KNOWS_ABOUT]->(e:Event)` over all 23
Characters gives a **maximum of 2**; 16 know 1 or 2, 7 know none.

Per candidate knob, with the verdict each one earns:

| knob | default | measured supply | verdict |
|---|---|---|---|
| `skip_rag` | — | removes 3-5 items, 133-233 tok | **LIVE**, 8/8 |
| `rag_top_k` | 5 | 3-8 per NPC | RAISE dead (headroom 0 on 6/8, exposed 2/8); **LOWER live at 2**, 8/8 |
| `events_limit` | 5 | 0-2 per NPC | **DEAD both directions** — raise 0/8, and no cut binds everywhere because one roster NPC knows zero |
| `disabled_slots` | — | `memories` content 8/8; `nearby_npcs` content **7/8** | **LIVE on `memories`**, 8/8 |
| `slot_cap_overrides` | 600 | ~46 tok PER ITEM | dead — see the correction below |
| `enabled_tiers` | all | drops `rag:` + `top_need` | rejected: near-duplicate of `no_rag`, and `top_need` is empty (ISSUE-210) |
| `cross_encoder_enabled` | false | reorders only | rejected: membership unchanged, and an ~80 MB model download |
| `weight_profile` | null | — | INERT (ISSUE-203) |
| `graph_rag_top_k` | 5 | — | INERT, `GRAPH_RAG_ENABLED=False` verified live on the running engine |

### Three things in the brief turned out to be false, and are corrected here

**1. `slot_cap_overrides` does not bind below the measured slot spend.** The brief reasoned
that "measured `rag:` spend is 233 and 179 tokens against the default cap of 600, so a cap
BELOW the measured spend binds". It does not: `context_profile_policy.apply_slot_policy`
applies the cap **per ITEM**, not per slot total. The 233 is 5 items at ~46 tokens each, so
a cap of 200 changes nothing and only a cap under ~45 binds. And a cap that binds sends
every `rag:` item through byte truncation, which ISSUE-214 records as emitting invalid
JSON. The candidate is dead, for a different reason than the one given.

**2. `nearby_npcs` is exposed on 7 of 8, not 8 of 8 — and item_keys cannot tell you that.**
The tier-A arm was first declared as `no_nearby_npcs` on the strength of item_keys
occupancy, which reads 8/8 and which is all gate 4 checks. `scripts/probe_inner_life.py`
reads 7/8, and the probe is right: `bren_smith`'s `nearby_npcs` item has text `"[]"`. It is
present, ranked and charged, and it is EMPTY. P6 emits every declared slot with its empty
default, so withholding an already-empty item leaves the serialized context byte-identical
— a guaranteed null for one NPC in eight, the same defect class as the arms being retired.
**PRESENCE IN item_keys IS NOT EXPOSURE. CONTENT IS.** The arm was re-pointed at `memories`
and re-measured across the whole roster before being kept. Filed as ISSUE-222.

**3. `scope` is not a stable quantity.** DEC-213 records `captain_sorn scope 23`; this
session measured 30, then 49, then 52, then 54 on an idle engine after a reset, while
`rag_supply` stayed pinned at 5 and the corpus at 51. 41 of those nodes are `Quest`, which
is not an embeddable type. DEC-210 freezes the corpus for a run; nothing freezes the graph.
No DEC-214 number depends on scope. Filed as ISSUE-221.

### The arm set, rebuilt

RETIRED, and deliberately NOT replaced by resized versions of themselves:

- **`wide_events`** (events_limit 5 -> 15). There is no value of `events_limit` that is an
  arm on this world. Raising cannot add a row that does not exist; lowering cannot remove
  one from an NPC who knows zero. ISSUE-218 closed.
- **`wide_rag`** (rag_top_k 5 -> 15). The default already retrieves substantially
  everything in scope. Raise exposure 2/8, and neither of the two is a probe case — which
  is exactly why a two-case probe read it as a flat 0/2. ISSUE-217 closed.

DECLARED, each with exposure measured on the live engine BEFORE declaration:

| arm | knob | tier | measured exposure |
|---|---|---|---|
| `no_rag` | `skip_rag` | B | 8/8 — removes 3-5 `rag:` items, 133-233 tokens |
| `narrow_rag` | `rag_top_k` 5 -> 2 | B | 8/8 — 2 is below the minimum supply of 3, so it binds everywhere rather than only where there is spare supply |
| `no_memories` | `disabled_slots: [memories]` | A | 8/8 CONTENT — every NPC loses 2-3 memories and **213-327 tokens** |

`no_memories` is a larger removal than `no_rag` and asks the question this engine's
headline claim rests on. P9's tier-A/tier-B split therefore survives both retirements.

### The DEFAULT-PATH decision, and who took it

Lowering `Settings.RAG_TOP_K` from 5 would have made an additive `wide_rag` live, and has a
correctness argument of its own: at a supply of 3-8, a top-k of 5 means the ranker never
ranks — that is inclusion, not retrieval. It is also a default-path change. DEC-194 verified
and pinned byte-identical default behaviour (digest `699b3146276691bf`,
`test_no_profile_and_explicit_default_profile_are_byte_identical`), and
`build_default_profile` maps one `RAG_TOP_K` onto all three call sites, so it would move
`events_limit` too unless decoupled.

**The maintainer chose to leave the default alone**, presented with the measured supply
table and three options. `Settings.RAG_TOP_K` is unchanged at 5, DEC-194's byte-identity is
untouched, P8/P9 default receipts stay comparable, and **no `src/` engine behaviour changed
in this remediation at all** — only config, schema, tests and a new eval instrument. The
"ranker never ranks" point is real and is left for a phase that owns the substrate.

### The MDE, recomputed for the new arm count

Three arms is still three pairings, so the Bonferroni correction is unchanged from DEC-213.
Recomputed from `evals/mde.py` at every count so the trade is visible:

    comparisons   tone_judge   affirms_judge   refusal_judge
              1       6.4pp         22.7pp          28.4pp
              2       7.0pp         25.0pp          31.3pp
              3       7.4pp         26.2pp          32.9pp     <- shipped

**Can P10 produce a result? On the two weak criteria, no — and fixing the arms did not
change that.** `affirms_judge` needs a 26.2pp TRUE movement and `refusal_judge` 32.9pp,
against a 95.1% pass base rate that can fall at most 95.1pp. `tone_judge` resolves 7.4pp,
but it was unanimous 135/135 in the calibration panel, so it has no variance to move. The
honest reading is that P10 will produce **descriptive** results — receipts, token deltas,
qualitative reads — and cannot produce a **significant** one on the current batteries. That
is a judge problem (ISSUE-184, ISSUE-141), not an arm problem, and no arm work fixes it.

The arms are nonetheless worth running now in a way they were not before: two of three were
guaranteed nulls, and a guaranteed null is not an informative one. Three measured-exposure
arms produce a real observation whatever the judges say about it.

### Deterministic matchers — the unexplored path, assessed and not built

`evals/matchers.py` provides `schema`, `in_set`, `range` and `regex`, and
`evals/deterministic_records.py` scores them. These carry **no kappa penalty by
construction**: a schema check either passes or it does not, so the Youden's-J attenuation
that turns a 7.4pp observed MDE into 32.9pp simply does not apply, and the observed MDE is
the true one. That removes the entire factor of four on the weak criteria. The open question
is the other input: whether these matchers have any VARIANCE to move. If they pass at 100%
under both arms — plausible, since a schema check is not obviously sensitive to how much
context an NPC was given — the MDE is irrelevant because the outcome is constant. This is
unmeasured. **Worth a future phase, scoped as: run the existing deterministic matchers over
one existing generation directory, report the pass-rate distribution, and only then decide.**
That costs an hour and no LLM time, and it is the only identified route to a resolvable
measurement on this dataset. No code written for it this session, deliberately.

### The recurrence guard, and what it cannot do

Gate 4 catches an inert arm at RUNTIME, against a live engine and a seeded world, which is
how these two survived a whole phase. Three layers now:

1. **`make eval-supply-report`** (`evals/arm_supply.py`, in-container, graph-only, no HTTP
   and no LLM) — run BEFORE declaring an arm. A receipt shows `min(supply, ceiling)` items,
   so a saturated default and a generous world are indistinguishable from assembled
   context; only a graph read separates them. On the clean baseline it says, unprompted:

       rag_top_k:    default 5, supply 3-8 over 8 NPCs
           RAISE  exposed on 2/8 NPCs  <- PARTIAL, a 2-case probe cannot sample this
           LOWER  largest value binding on every NPC: 2
       events_limit: default 5, supply 0-2 over 8 NPCs
           RAISE  exposed on 0/8 NPCs  <- DEAD, nothing to take
           LOWER  largest value binding on every NPC: NONE

   Both retirements and the replacement value, derived rather than argued. Both retired
   arms are regression cases in `tests/unit/evals/test_arm_supply.py`.

2. **`retrieval_profile_exposure:` in `llm_config.yaml` + `ArmExposureRecord`** — the YAML
   records the supply each arm was sized against, the roster, and the corpus_sha. The model
   REJECTS a self-contradictory record at load: a raise whose recorded supply does not
   exceed the recorded ceiling, a "lower" that is not below it, a ceiling on a knob that has
   none. `test_declared_arm_exposure` additionally requires an entry per arm, no orphan
   entries, the recorded knob to match the arm's actual difference from default, and
   exposure on the WHOLE roster — `wide_rag` would have recorded 2/8 here.

3. **Gate 4**, unchanged. It was not weakened, reordered or edited, and it is the only
   reason any of this is known.

**What cannot be checked statically, stated plainly:** whether a recorded supply is still
TRUE. A reseed, a corpus change or a scope change invalidates every number in the block and
nothing static can know it. `measured_on_corpus_sha` makes the staleness detectable; only a
live run can detect the drift. That is the permanent division of labour between layer 2 and
layer 3, and pretending otherwise would be the same mistake in a new place.

Also tightened: `disabled_slots` is no longer a "cross-tier" knob. It is resolved to the
tier of the slot it names, so a slot arm is checked by the one-arm-one-tier rule instead of
passing it vacuously.

### Verification, measured this session

    docker compose up -d --build app          rebuilt, healthy
    make check                                EXIT 0 (3947 unit + 913 evals, cov 87.86%/79.22%)
    make eval-world-reset                     250 nodes, 236 relationships restored
    POST /v1/admin/vector-store/rehydrate     nodes_read=51 upserted=51 missing_embedding=0
                                              corpus_sha 2b19e47a1755354e... (5th independent time)
    make eval-arm-probe                       EXIT 0 — all 4 gates PASS, runtime 7.4s
    make probe-inner-life LABEL="post arm-fix"

Inner life, against DEC-213's clean-baseline row, identical on every field:

    beliefs 8/8 · goals 8/8 · memories 8/8 · current_location 8/8
    retrieved_context 8/8 · nearby_npcs 7/8 · reputation slots 0/8 (correct, DEC-213)

### What this did NOT do, on purpose

`Settings.RAG_TOP_K`, `OLLAMA_CONTEXT_LENGTH`, the tier ceilings and `PROMPT_TOKEN_BUDGET`
all unchanged — P10's, with its own arithmetic. `evals/fixtures/` untouched, so `corpus_sha`
is unmoved and P8/P9 comparability holds (DEC-210, ISSUE-213/210). Greedy allocator
untouched (D2; ISSUE-209 open and dormant). ISSUE-219, ISSUE-220, ISSUE-203 and ISSUE-201
untouched. No paired generation run. No `src/` engine behaviour changed.

**Closed by this entry:** ISSUE-217, ISSUE-218 — both archived verbatim.
**Opened by this entry:** ISSUE-221 (the RAG scope drifts on an idle engine while the corpus
is frozen), ISSUE-222 (an empty producer item is still keyed, ranked and charged, which is
what made item_keys occupancy a misleading exposure signal).

---

## DEC-215: P10 — the window is trimmed to the SHIPPED default, and the paired
## generation is NOT run, because the arithmetic that would justify it does not exist
**Date:** 2026-08-27
**Decided by:** this session (P10), against measurements taken this session on the clean
baseline at `corpus_sha 2b19e47a1755354e`, rebuilt image, `make eval-world-reset`
immediately prior.

**Recorded BEFORE implementation, as P10's entry condition requires.** The verification
section at the end was appended after the change landed; everything above it is the
decision as taken, not a reconstruction.

### The four questions P10 had to answer, answered

**(a) Does P10 run a paired generation at all? NO.** The arithmetic is below and it is
not close. A recorded "we did not run this, and here is why" is the deliverable.

**(b) Which arms? The three DEC-214 declared, unchanged.** `no_rag`, `narrow_rag`,
`no_memories`. Bonferroni stays at 3 pairings. No arm was added, dropped or resized, so
`_DECLARED_ARMS` and `llm_config.yaml` did not move and the MDE did not change. Every one
was re-measured this session over the FULL eight-NPC roster (table below), not the two
probe cases: all three are exposed 8/8.

**(c) Trim BEFORE or AFTER the generation? Before — and it is now moot.** The trim lands
first so that anything measured afterwards describes the configuration that ships rather
than a 32768-token local instrument nothing else will ever run. Since (a) is NO, no
generation is measured under either window.

**(d) Do the gates re-run after the `src/` change? Yes, and they did.** The window trim is
a `src/npc_engine/config.py` change, so the image was rebuilt, the world reset, and the
arm probe, the inner-life probe and the ceiling probe were all re-run against it. P9's
"no `src/` change lands after P9 goes green" rule is discharged the way P9 itself
discharged it: by re-running, not by exempting.

### THE RULE'S STATUS, RESOLVED EXPLICITLY

P9's rule ("no `src/` change lands after P9 goes green; if one does, P9 re-runs") was
genuinely ambiguous, because P9 did not go fully green — gate 4 was red by design, and
DEC-214 then made it green with config-only changes. **The rule is read here as: any
`src/` change invalidates the gate evidence and the gates must be re-run, not as a
prohibition.** P10 changes `src/npc_engine/config.py` and `src/npc_engine/config/
llm_config.yaml`, so the whole gate set was re-run against a rebuilt image on a freshly
reset world. That is the reading DEC-214 already acted on and it is now written down.

### The measured per-NPC ceiling — P10's primary input, and it did not exist

Eight NPCs, `GET /v1/admin/debug/retrieval` with `player_id=player_demo`, query
"what news", default arm, clean baseline, window 32768 / budget 25638. `summed` is the
receipt's per-item sum; `serial` is the serialized blob the budget is enforced against;
CEILING is the larger, because a window sized to the smaller has headroom that is not
real. No LLM call was made for any of it.

    npc                tier0      tierA      tierB      tierC   summed   serial  CEILING  drops
    captain_sorn        2/75      8/687       2/93      3/140      995      978      995      0
    mira_innkeeper      2/75      8/857       2/85      3/134     1151     1130     1151      0
    old_henryk          2/75      8/708       2/89       2/90      962      951      962      0
    aldric_merchant     2/75      7/726       2/85      3/145     1031     1015     1031      0
    lira_fence          2/75      8/731       2/90      3/131     1027     1011     1027      0
    bren_smith          2/75      7/624       1/45       2/88      832      826      832      0
    vex_spymaster       2/75      7/710       1/45       2/92      922      910      922      0
    harwick_guard       2/75      7/644       2/96       2/95      910      896      910      0

**ROSTER CEILING = 1151 tokens** (`mira_innkeeper`). captain_sorn 995 and old_henryk 962
reproduce the two figures that already existed, which is what makes the other six
trustworthy. Zero drops on all eight.

Per-tier maxima across the roster, which is what the tier ceilings must clear:
**tier0 75 · tierA 857 · tierB 96 · tierC 145.**

### THE WINDOW ARITHMETIC, WRITTEN OUT

The overhead is a SUM OF NAMED PARTS, and P8 moved one of them. Verified by execution,
not by reading:

    SYSTEM_PROMPT_TOKEN_RESERVE   5850   (P8/DEC-212 raised it 5600 -> 5850)
    DIALOGUE_OUTPUT_TOKEN_RESERVE  512
    PROMPT_HEADER_RESERVE_TOKENS   768
    PROMPT_WINDOW_OVERHEAD_TOKENS 7130   <- NOT 6880

    budget(w) = max(512, w - 7130)

    window    budget   holds 1151?   holds 1151+1200 session?
      8192      1062        NO                 NO
     10240      3110       yes                yes, by 759 (32%)
     12288      5158       yes                yes, by 2807 (119%)
     16384      9254       yes                yes
     32768     25638       yes                yes

**DEC-204's 25,888 and its 6,880 are stale everywhere they appear and are corrected by
this entry.** The engine itself has been right all along — a live receipt reports
`prompt_token_budget: 25638` — so only the prose was wrong, in four places, not three:
`config.py:157` ("At 8192 -> budget = 1312", now 1062), `config.py:294-295` (the retired
"~4200 + 512 + ~500 = 5200" narrative), `llm_config.yaml:17` ("max(512, 32768 - 6880) =
25888"), and DEC-204 itself, which is historical and is corrected here rather than
rewritten.

**DECISION: `OLLAMA_CONTEXT_LENGTH` 12288, in BOTH the code default and `.env`.**

    12288 - 7130 = 5158 budget
    required = 5850 + 5158 + 512 + 768 = 12288 exactly   (the window validator passes)

**Why the code default and not only `.env`.** `.env` is NOT tracked by git — verified,
`git ls-files --error-unmatch .env` fails. So `config.py:123` is what every checkout
actually runs, and at 8192 it derives a budget of **1062 against a measured ceiling of
1151**. Three of the eight NPCs (`mira_innkeeper` 1130, `aldric_merchant` 1015,
`lira_fence` 1011 on the enforced `serial` figure) sit above it. The shipped default
could not hold its own assembled context, would drop tier-A items, and would re-arm
ISSUE-209 on the default path — a D8 regression in the configuration that ships, not in
the one this project happens to develop against. DEC-204 deliberately left the code
default at 8192 and said the 32768 was "a local instrument, provisional, re-decided in
P10". This is that re-decision, and it moves the number that matters.

**Why 12288 and not something else.**

- **Not 8192**: budget 1062 < ceiling 1151. It is the defect described above.
- **Not 10240**: budget 3110 clears the ceiling but leaves only 759 tokens over the
  ceiling-plus-session figure. Session history is **unbounded on the live path**
  (ISSUE-225, found this session), so a 32% margin against an unbounded quantity is not
  a margin.
- **12288**: budget 5158 is **4.5x the measured roster ceiling**, and still 2.2x after
  adding the full 1200-token session allowance `llm_config.yaml` declares. Nothing is
  dropped on any NPC, so ISSUE-209 stays dormant and ISSUE-214 stays masked — both
  REQUIRED outcomes, because D2 forbids the allocator rewrite and ISSUE-214 is open.
  It cuts the KV allocation 62% against 32768, and DEC-204 measured latency as
  effectively window-independent at this prompt size, so the saving is free.
- **Not 16384**: it works, but the instruction is the SMALLEST window that holds the
  ceiling with headroom, and 12288 already holds it 4.5 times over.

**What the headroom is for, stated so it can be disagreed with.** 4007 tokens above the
measured ceiling. It absorbs: the session history the eval harness never sends but a game
client does; RAG growth if the corpus grows past 51 nodes; and the fact that the ceiling
was measured on ONE query ("what news") against ONE world state.

### THE TIER CEILINGS, RE-DECIDED — and P5's stated invariant deliberately dropped

    tier_a 12000 -> 4500      tier_b 8000 -> 1500      tier_c 5000 -> 1000

Against per-tier measured maxima of 857 / 96 / 145, that is 5.3x, 15.6x and 6.9x.
tier_a additionally absorbs the 1200-token session allowance (857 + 1200 = 2057) with
2.2x margin.

**P5 wrote "Sum <= budget on purpose" and this entry breaks that on purpose.** 4500 +
1500 + 1000 = 7000 against a 5158 budget. The reason: the three tiers do not partition
the budget, they draw on ONE shared budget through `_greedy_fill`, so the ceilings are
per-tier SAFETY limits, not an allocation. Preserving "sum <= budget" at this window
would force `tier_budget_tokens.tier_a` down to about 3000, which is barely above the
0.55 fraction floor of 2836 — and `_tier_a_cap_with_reclaim` returns
`min(ceiling, max(floor, budget - committed))`, so a ceiling that close to the floor
leaves DEC-203's reclaim only 164 tokens to work with. That would re-create the ISSUE-197
starvation DEC-203 was written to fix, in order to preserve a sentence written for a
phase that needed nothing to bind. The invariant that replaces it, and that the YAML now
states, is: **every tier ceiling clears its measured maximum by a wide margin, tier_a's
ceiling stays above the tier_a fraction floor so the reclaim is live, and the shared
prompt budget is the thing that binds.**

At budget 5158 the resulting caps are: tier_a `min(4500, max(2836, 5158-316)) = 4500`
against a demand of 857; tier_b `min(1500, int(0.30*5158)=1547) = 1500` against 96;
tier_c `int(0.15*5158) = 773` against 145. Nothing binds. Confirmed by measurement below.

### (a) IN FULL: WHY THE PAIRED GENERATION IS NOT RUN

The MDE was recomputed from `evals/mde.py` this session rather than quoted, and it
reproduces DEC-213 and DEC-214 exactly. Inputs are the recorded ones: n=78 guard pairs,
the 6.4pp floor, base rate 0.951, kappas from ISSUE-184. Implied discordance
p_d = 4.07% against an independence bound of 9.32%.

    comparisons   tone_judge   affirms_judge   refusal_judge
              1        6.4pp          22.7pp          28.4pp
              2        7.0pp          25.0pp          31.3pp
              3        7.4pp          26.2pp          32.9pp   <- the shipped arm set

    pairs needed for a 6.4pp TRUE effect, at 3 comparisons:
        tone_judge 104 · affirms_judge 1,308 · refusal_judge 2,055   (we have 78)

**Criterion by criterion, there is nothing a ten-hour run can return.**

- `tone_judge` resolves 7.4pp, and 78 pairs is short of the 104 it needs even for the
  6.4pp floor. It is also the criterion that scored a unanimous 135/135 in the
  calibration panel: a measure at ceiling with no variance cannot move whatever the
  arm does.
- `affirms_judge` needs the underlying rate to move **26.2pp**. The base rate is 95.1%,
  so the arm would have to destroy more than a quarter of all passing responses.
- `refusal_judge` needs **32.9pp**, against the same 95.1% base.

**And the descriptive half of the run has already been delivered, for free.** DEC-214's
argument for running anyway was that "three measured-exposure arms produce a real
observation whatever the judges say". That observation is the per-arm context delta — and
`make probe-ceiling --retrieval-profile <arm>` produced it this session over all eight
NPCs in about thirty seconds, with no LLM call:

    arm           what it removes                       delta vs default (summed tokens)
    no_rag        tiers B and C entirely, 3-5 items     -133 to -233 on 8/8
    narrow_rag    tier B/C down to 1 item each          -43 to -145 on 8/8
    no_memories   2-3 memories from tier A              -213 to -327 on 8/8

Full per-NPC figures are in the verification section. Every arm is exposed on 8/8 with
zero drops. **So the ten hours buys exactly one thing the probe does not already give:
the judge verdicts — the one output the arithmetic above says cannot resolve.**

**The cost side is not zero, which settles it.** The run irreversibly retires roughly 147
human labels. They are keyed POSITIONALLY and `criteria_sha256` covers only the judging
criteria, so they would NOT drift-flag: a later session would find them attached to
responses that no longer exist and read them as validated. Spending 147 human labels and
ten hours to obtain a verdict that is statistically indistinguishable from noise is a bad
trade in both currencies.

**This is a decision, not a deferral, and here is how to overturn it.** Do the thing
DEC-214 already scoped and this entry endorses: run the existing deterministic matchers
(`evals/matchers.py`: `schema`, `in_set`, `range`, `regex`, scored by
`evals/deterministic_records.py`) over ONE existing generation directory and report the
pass-rate distribution. Those carry **no kappa penalty by construction** — a schema check
either passes or it does not, so Youden's-J attenuation does not apply and the observed
MDE is the true one, which removes the entire factor of four. The open question is
whether they have any VARIANCE to move; if they pass at 100% under both arms the MDE is
irrelevant because the outcome is constant. That measurement costs an hour and no LLM
time. **If it shows variance, the paired generation becomes worth running and this
decision should be reversed.** Until then it is ten hours spent to learn nothing.

### THE PRE-P10 HUMAN LABELS ARE NOT RETIRED, BECAUSE NOTHING REGENERATED

P10's plan text required recording that a generation retires them. **No generation ran,
so they are NOT retired and remain valid.** This is recorded explicitly because the
inverse note was the one P10 was pre-committed to writing, and a future session finding
neither statement would have to guess. `evals/fixtures/` is untouched, `corpus_sha` is
unmoved at `2b19e47a1755354e`, and P8/P9/DEC-214 comparability holds.

### What this deliberately did NOT do

The greedy allocator is untouched (D2). ISSUE-209 is OBSERVED and RECORDED at the chosen
window, not fixed. ISSUE-214 is untouched and stays masked, which the chosen window
guarantees. `evals/fixtures/` untouched, so ISSUE-213/ISSUE-210's need/Need split is
still available to a later phase. `Settings.RAG_TOP_K` unchanged at 5, so DEC-194's
byte-identity holds. ISSUE-219, ISSUE-220, ISSUE-203, ISSUE-201 untouched. No arm added
or removed. No `src/` ENGINE behaviour changed — the only `src/` edits are two
configuration values and the comments around them.

### VERIFICATION — appended after the change landed, measured not asserted

Sequence: `docker compose up -d --build app` (exit 0, container recreated) ->
`make eval-world-reset` (exit 0, 250 nodes / 236 relationships) -> rehydrate -> probes.
Every figure below was produced this session against that image.

**The trim is live on both paths.** The debug route and a real dialogue turn both report
`prompt_token_budget: 5158`. `ollama ps`: **100% GPU, CONTEXT 12288, 5.4 GB resident** —
down from the 6.6 GB DEC-204 recorded at 32768, so the trim returns 1.2 GB of VRAM.

**The post-trim ceiling table is BYTE-IDENTICAL to the pre-trim one on all eight NPCs.**
Same items, same tokens, same zero drops, at a budget of 5158 instead of 25638:

    npc                tier0      tierA      tierB      tierC   summed   serial  CEILING  drops
    captain_sorn        2/75      8/687       2/93      3/140      995      978      995      0
    mira_innkeeper      2/75      8/857       2/85      3/134     1151     1130     1151      0
    old_henryk          2/75      8/708       2/89       2/90      962      951      962      0
    aldric_merchant     2/75      7/726       2/85      3/145     1031     1015     1031      0
    lira_fence          2/75      8/731       2/90      3/131     1027     1011     1027      0
    bren_smith          2/75      7/624       1/45       2/88      832      826      832      0
    vex_spymaster       2/75      7/710       1/45       2/92      922      910      922      0
    harwick_guard       2/75      7/644       2/96       2/95      910      896      910      0

That identity is the whole argument for the trim being safe: a 5x smaller budget changed
nothing, because the budget was never the binding constraint at either size.

### GATE 11 — ISSUE-209 at the CHOSEN window, per NPC, as required

**NOT re-opened on any of the eight.** Measured at the post-trim window, not at 32768
where the answer would be vacuous — which is what ISSUE-209's own update demands.

    captain_sorn NOT re-opened · mira_innkeeper NOT re-opened · old_henryk NOT re-opened
    aldric_merchant NOT re-opened · lira_fence NOT re-opened · bren_smith NOT re-opened
    vex_spymaster NOT re-opened · harwick_guard NOT re-opened
    other drops (final_trim / tier B): none

The measurement is the receipt's attributed drops, not an argument from cap sizes.
ISSUE-209 fires only when tier A SKIPS an item — a `tier_soft_cap` or `prompt_budget`
drop on a tierA key. There are zero drops of any kind on any NPC, so the greedy pool
never skipped and selection is trivially monotone at this window. **ISSUE-214 is
likewise still masked**: tier B and C spend is unchanged, so compression never fired and
the byte-truncation path was never entered. Both remain OPEN and both remain dormant, by
design — D2 forbids the allocator rewrite and this window was chosen to keep them
dormant rather than to expose them.

### The twelve preconditions, each with its evidence

| # | Gate | Result | Evidence |
|---|------|--------|----------|
| 1 | `make check` green | **PASS, with a caveat that is not mine** | src 87.86%, 3964 passed / 36 skipped; evals 79.21%, 923 passed / 1 skipped. See the note below. |
| 2 | running image == built image | **NOT VERIFIABLE AS WRITTEN** | `/health` returns `{"status":"ok","version":"dev"}` — no sha. Satisfied instead by rebuilding immediately before measuring. Filed as ISSUE-226. |
| 3 | no clamp | **PASS** | `prompt_eval_count` takes 5 distinct values **6656, 6729, 6741, 6758, 6902** across 5 dialogue turns, rising monotonically with `prompt_chars` 4965 -> 5784. `num_ctx: 12288` on every line. **Zero truncation lines.** Max 6902 sits well inside 12288. |
| 4 | latency acceptable | **MEASURED, and worse than DEC-204's** | 5 turns: 20.5 / 13.1 / 35.6 / 16.4 / 25.3 s, mean **22.2 s**. DEC-204 measured 5.3-6.5 s means at both 8192 and 32768. These turns immediately follow a context-size change, which DEC-204 records as costing a ~30 s model reload, and they include two deliberately long prompts. Projected over 975 rows: **~6.0 h per pass at this rate**, ~1.4-2.3 h at DEC-204's. A 3-arm paired run is the ~10 h figure either way. |
| 5 | corpus live **and frozen** | **PASS** | `corpus_sha 2b19e47a1755354e...`, `item_count 51`, IDENTICAL at run start and at run end. Seventh independent reproduction. |
| 6 | incremental upsert off | **FAIL** | **58 `vector_store.incremental_upsert` events**, and they are not from dialogue — the logger is `engines.gossip.gossip_handler`, so the TICK SCHEDULER emits them on an idle engine. `VECTOR_STORE_INCREMENTAL_UPSERT` defaults **True** in config.py:149 and is absent from `.env`. Detected exactly the way DEC-210 D3 requires — by the log line, not by reading `.env`. Not blocking, because no generation ran; **it WOULD have blocked one.** |
| 7 | tier B reaches the model | **PASS** | `tierB items=2` on default receipts for every NPC; 1 for the two thinnest. Non-zero on 8/8. |
| 8 | no regression (D8) | **PASS** | beliefs 8/8 · goals 8/8 · memories 8/8 · current_location 8/8 · retrieved_context 8/8 · nearby_npcs 7/8 · the three reputation slots 0/8. Identical to DEC-213's clean-baseline row on every field, before and after the trim. |
| 9 | arms differ | **PASS** | `make eval-arm-probe` **exit 0**, all four gates, runtime 8.7 s, re-run after `eval-world-reset` on the rebuilt image. All three arms differ from default on 2/2 probe cases. |
| 10 | baseline world | **PASS** | `make eval-world-reset` exit 0 immediately before both the pre-trim and post-trim measurement blocks. |
| 11 | ISSUE-209 at the chosen window | **PASS — not re-opened, 8/8** | Section above. |
| 12 | ledgers current | **PASS** | This entry; ISSUE-224/225/226 filed; `SYSTEM_PROMPT_TOKEN_RESERVE` re-measurement is P8/DEC-212's 5850, which is what makes the overhead 7130 and is the correction this entry carries. |

**Ten of twelve pass. Gate 2 is unverifiable as written and was satisfied another way.
Gate 6 FAILS.** Gate 6 is the one that would have stopped a generation, and it is worth
being precise about why it does not stop P10: there is no generation. Before any future
paired run, `VECTOR_STORE_INCREMENTAL_UPSERT=false` must be set in `.env` and the absence
of the log line re-verified — and note that the emitter is the gossip tick, so quiescing
the scheduler may be required as well. This is the DEC-206 precedent repeating exactly:
a flag believed off, producing writes anyway.

### The per-arm context delta — the descriptive result, obtained without the run

All three arms, all eight NPCs, clean baseline, no LLM call. Deltas are `summed` tokens
against default. Every arm is exposed on 8/8 with zero drops, which independently
reproduces DEC-214's exposure claims over the full roster.

    npc               default   no_rag         narrow_rag      no_memories
    captain_sorn          995   762  (-233)    855  (-140)     782  (-213)
    mira_innkeeper       1151   932  (-219)   1017  (-134)     824  (-327)
    old_henryk            962   783  (-179)    872   (-90)     744  (-218)
    aldric_merchant      1031   801  (-230)    886  (-145)     815  (-216)
    lira_fence           1027   806  (-221)    896  (-131)     811  (-216)
    bren_smith            832   699  (-133)    789   (-43)     619  (-213)
    vex_spymaster         922   785  (-137)    875   (-47)     690  (-232)
    harwick_guard         910   719  (-191)    815   (-95)     696  (-214)
    ---------------------------------------------------------------------
    range                       -133..-233     -43..-145       -213..-327

`no_rag` -133..-233 and `no_memories` -213..-327 reproduce DEC-214's recorded ranges
exactly. `narrow_rag` -43..-145 is measured over the whole roster here for the first time.
**This table is the observation the ten-hour run was to provide, and it cost thirty
seconds.**

### Things that contradicted the plan or an earlier decision, stated plainly

1. **DEC-204's 6,880 / 25,888 is stale in four places, not the three the plan named.**
   The fourth is `config.py`'s `_derive_prompt_token_budget` docstring, still describing
   the retired 5200 literal as the live breakdown. All four corrected.
2. **`.env` is untracked**, so DEC-204's "the code default stays 8192, the 32768 is a
   local instrument" left the SHIPPED configuration as the broken one. The trim had to
   move the code default to mean anything.
3. **P5's "Sum <= budget on purpose" is dropped**, with the reasoning above. A retained
   invariant that forces tier_a's ceiling onto its own fraction floor would kill DEC-203's
   reclaim.
4. **DEC-213's tier-A/B/C parity claim is narrower than it reads.** It was necessarily
   verified at zero session turns, because `session_turn` accepts no value at all
   (ISSUE-224). The claim is true; its scope is not what a reader would assume.
5. **`session_turns_budget_tokens` is enforced by a function with no callers**
   (ISSUE-225), so the 1200 used in this entry's arithmetic is design intent, not a bound.
6. **ISSUE-220 reproduced exactly**: the probe assembles tier0 2/75, a dialogue turn
   3/93 — the 18-token gap, unchanged and untouched.
7. **Latency is 3-4x DEC-204's measurement** (22.2 s mean vs 5.3-6.5 s). Not investigated;
   it does not change any decision here, and the model-reload penalty DEC-204 itself
   records is a sufficient candidate explanation. Recorded so it is not read as agreeing.

### A note on `make check`, and on what else was in the working tree

`make check` as a single invocation **exits 2** at `check-human-gates`, and the cause is
NOT this phase: a concurrently-running session added ~169 uncommitted lines to
`project-harness/ROADMAP.md` (a "Program 4 / EVAL-P25..P28" block) whose HUMAN GATE H13
and H14 blocks are missing every required field. Verified by running the gate against the
COMMITTED roadmap via the script's own `ROADMAP_FILE` override: **HUMAN GATES OK
(12 gates)**, exit 0. Every target downstream of the aborted one was then run explicitly
and all passed. The same session also added its own `ISSUE-223` to the working tree, which
is why this phase's issues start at **224** — ids are never reused. None of that work was
staged into any P10 commit (ISSUE-139); the ISSUES.md commit was made by filtering the
diff to this phase's hunk alone.

### Pre-merge checklist

All new tests pass; all existing tests still pass (`make check` modulo the foreign
roadmap block above). No file over 300 lines of non-test code
(`scripts/probe_context_ceiling.py` is 263). Module and public docstrings present
(`make check-docstrings` clean). No prompt strings outside `prompts/`. No layer rule
violations (`make check-layers` clean). Deferred work is in ISSUE-224/225/226. Non-obvious
choices are here. No temporary files created. No fixture regenerated.

## DEC-224: a gate must pass a recorded counterfactual before it joins `make check`
**Date:** 2026-08-28
**Decided by:** the 2026-08 review remediation session, on L6's executed counterfactual against all
14 `make check` targets.
**Context:** Six of the 14 failed a delete-the-guarded-thing counterfactual: `check-human-gates`
(prints its report and exits 0 with six gates OPEN), `check-test-quality` (`main()` ends `return 0`,
docstring says "Exits 0 always"), `check-conservation` (Identity 2 reads `all_slots = compare_slots`
then asserts `compare_slots == all_slots` — a literal `x == x`, introduced in a commit labelled a bug
fix), `check-harness` (H3 reads `NEXT_SESSION.md`, which exists only under `archive/stale-2026-06/`),
`check-label-survival` (audits files that cannot change), and `check-docstrings` (verifies the
substring `Layer:` exists, nothing more). In 967 commits the whole battery produced 9 real catches,
of which exactly **1** was a defect in shipped runtime behaviour — and that one came from a probe no
gate runs. Meanwhile gutting 105 of 180 graph repository methods to constants left mypy clean and
broke only that layer's own passthrough tests.
**Decision:** A gate may be added to `make check` only with a recorded counterfactual: the commit
adding it must show the gate **red** with the guarded behaviour removed. Existing gates that fail
this are removed rather than repaired. New verification effort goes into probes, not gates.
**Consequences:** `check-conservation` and `check-label-survival` leave `make check` (R1.3); H3 is
deleted (R1.4); `check-test-quality` and `check-human-gates` gain real exit codes rather than being
deleted (R1.2 — the review recommended deleting `check-human-gates`, which this session rejected: it
is the only tracker of 16 blocked human tasks in a program being kept). `check-layers` and the mypy
gates stay; they pass. The four new gates approved on 2026-08-28 (migration-required,
API-breaking-change, engine-log fields, dead-test detector) each ship with their counterfactual.

## DEC-225: one-shot session prompts and handoffs are not repo artifacts
**Date:** 2026-08-28
**Context:** Fourteen single-use session prompts and handoffs were committed as permanent project
records, and 214 archive files (23,551 lines) were referenced by nothing outside the archive. The
top-3 all-time churned files in the repo are harness markdown. `project-harness/` had grown to be
larger than the product it documents.
**Decision:** One-shot prompts and handoffs are working files, not records.
`project-harness/PROMPT_*.md` and `project-harness/*HANDOFF*.md` are gitignored. Deleted this
session: 214 unreferenced archive files plus 15 root-level one-shot documents — **229 files, 26,794
lines**. The 51 referenced archive files stay, `ISSUES_RESOLVED.md` included.
**Consequences:** Also removes the deep paths that made `git clone` fail on Windows without
`core.longpaths` (R4.2 documents the two remaining fresh-clone steps). Everything deleted remains
recoverable at `619dab2`.

## DEC-226: file-size limits become two-tier, and baseline signatures become line-count-bearing
**Date:** 2026-08-28
**Context:** `check_rules.py:27` states its own defect: "Signatures are file-level … so they stay
stable across edits." A grandfathered file can therefore grow without limit — `demo_game/client.py`
gained 481 lines while the gate stayed green and now stands at **1,901**; `seed.py` is 1,677;
`game_window.py` regrew to 925 after DEC-032 declared the size problem resolved. 133 rules-baseline
entries retire at 1.43/month (7.8 years to zero) while the evals baseline *grew* 59 to 72 in 17 days.
Two lenses independently exonerated the 300-line rule as a cause of fragmentation (median `graph/`
file is 103 lines; DIP-strict Protocols are the real cause, at 8,565 lines across 107 files) — but it
demonstrably functions as a floor with a permanent exemption list CLAUDE.md never mentions.
**Decision:** Three parts. (1) Grandfathered R001/R006 entries record their line count at
grandfathering; the gate fails when a grandfathered file exceeds its recorded size. (2) The limit
becomes two-tier: a **soft advisory at 400 lines** (cohesion judgement, no gate, no waiver list) and
a **hard, unwaivable gate at 800**. (3) Project rules override user-level rules on conflict, stated
in `CLAUDE.md` — resolving the undeclared precedence between the project's 300/40 and the user-level
800/50.
**Rationale for two tiers:** the hard 300 produced an exemption list rather than smaller files, and
the review showed the cap was not what fragmented the tree. A soft 400 preserves cohesion-first
judgement; a hard 800 makes a 1,901-line file impossible; line-count-bearing signatures stop the
bleed without forcing 31 file splits at once.
**Consequences:** Four non-test files exceed 800 today and must split (R7.2), sequenced behind
R1.1 so they cannot re-grow: `client.py` 1901, `seed.py` 1677, `game_window.py` 925,
`evals/calibration.py` 875 (measured 2026-08-28; see `review-2026-08/BASELINE_2026-08-28.md`). Re-baseline once, in the same commit, so no file mid-refactor inherits an inflated
ceiling.

## DEC-227: the overnight loop is kept and reworked, not retired
**Date:** 2026-08-28
**Context:** The review recommended deleting the loop bundle (§D row 3, 5,178 lines / 18 files):
carried 13 days with no owner, `ISSUE-126` (its `--dry-run` hangs; it burned 11.45 h on night one)
open 26 days, and **every** HALT it ever produced was the harness tripping over its own self-tests
rather than finding a product defect. Its other output, `soft_review.md`, held ~60 findings read by
nobody — one of which the 2026-08 review independently rediscovered as an open HIGH.
**Decision:** Keep the loop; rework it. §D row 3 is void. `ISSUE-126` is upgraded from MEDIUM to a
prerequisite. HALT causes are classified so a self-test failure logs and continues while a product
defect halts, with a cap on consecutive non-halting failures.
**Consequences:** The subtraction ledger loses 5,178 lines. The rework is sequenced to R6, **behind
R1** — the loop's HALTs come from the gate battery, so reworking it before the gates can fail would
mean tuning it against theatre and doing the work twice. `soft_review.md` is deleted; its surviving
finding is planned as R2.5 / CR-L03-02.

## DEC-228: the eval program is culled to a minimal trustworthy instrument
**Date:** 2026-08-28
**Context:** 46 of 65 unchecked roadmap items were eval meta-work, and 8 of 8 active programs were
eval/harness. The 2026-08 triage established that the instrument those items were extending is
broken in two independent ways: a null responder emitting one fixed string scores 0.949 against the
engine's 0.897 on the guard battery whose published figure is 0.914 (ISSUE-229), and
`run_config.resolve()` records `generation_model_digest=None` wherever Ollama is absent, including CI
(ISSUE-231) — so no score is attributable to a model. Extending an instrument that cannot measure
produces more unmeasurement.
**Decision:** Cull to what a local-model A/B actually needs: base-rate gate, null baseline,
model-digest pinning, one working judge, and trend comparison once two comparable rows exist. That is
R2, seven items. Programs 4 and 5 (EVAL-P25..P31 — the golden-set rebuild, judge repair, and the
first-class prompt arm, 25 unstarted items) are **retired**; their specifications remain at
`619dab2`. Program 3's unchecked remainder is superseded by R2.
**Consequences:** The roadmap's eval surface drops from 46 unchecked items to 7. `check-base-rate`
(386 lines) is wired because it measures the ISSUE-229 breach directly; `check_engine_coverage`
(658 lines, reachable from no `make` target) is deleted. The trend/regression stack (1,309 lines, one
row) is **kept and integrated** rather than deleted — trend comparison is precisely what a model swap
needs, and it is unusable today only because ISSUE-231 nulls the identity that makes rows comparable.

## DEC-229: the DemoGame is the integrator; the B2B/Unreal track stays deliberately paused
**Date:** 2026-08-28
**Context:** The review's root cause C2 was that no integrator had ever existed, so nothing outside
the repo defined "done" and the eval harness supplied a substitute — the machinery outgrew the
product 8.68:1 over 200 commits. That finding (CR-L12-06) is **withdrawn as of this date**: an
Unreal demo game is under construction expressly to showcase this engine, which supplies an external
clock for the first time. Separately, the B2B track had been the worst of both states: 12 unchecked
items in `UNREAL_DEFERRED.md`, a side file the loop cannot see, with 0 commits in 28 days.
**Decision:** The DemoGame is the integrator. The B2B/Unreal integration track stays **paused, in
writing**, until engine work lands and smaller fine-tuned local models free the VRAM budget for
graphics. The constraint governing engine work in the meantime is "do not break future Unreal
integration", which makes API stability a present concern rather than a future one.
**Consequences:** CR-L12-07 (148 operations governed by one sentence of stability policy) is upgraded
MEDIUM to HIGH and becomes R5.1, done first in its phase — cheap now, expensive once Unreal binds to
a route. `make package` (R5.3) and the migration down-paths (R5.4) become real requirements rather
than hypotheticals. No external demo before ISSUE-228 lands: the pitch currently narrates a
hand-seeded fixture as a working engine.

## DEC-230: Python 3.14 is the single target
**Date:** 2026-08-28
**Context:** `mypy.ini` declared `python_version = 3.11` and `pyproject.toml`
`requires-python = ">=3.11"`, while CI and the README mandate 3.14 and the demo requires pygame-ce on
3.14 — so mypy was validating a language version nothing executes. Separately `torch>=2.0.0` and
`sentence-transformers>=2.6.0` are declared hard dependencies at `pyproject.toml:19-20` but neither
imports in the dev venv, leaving the embedding/RAG path unexercised locally.
**Decision:** 3.14 everywhere — `mypy.ini`, `requires-python`, and the Docker base. Install the two
hard dependencies, or move them to an optional extra and make the RAG path degrade explicitly; the
current state, where they are mandatory and absent, is not a third option.
**Consequences:** R5.2. Verify a 3.14 wheel exists for every pinned dependency before committing to
the bump.

## DEC-231: DEC-131 is superseded — `/setup/*` is dev-only, and the trust boundary is enforced, not assumed
**Date:** 2026-08-28
**Supersedes:** DEC-131 (the `/setup/*` auth exemption and the plaintext wizard key on disk)
**Context:** DEC-131 exempted `/setup/*` from authentication in every environment, and accepted a
plaintext API key on disk, on the stated premise that a `127.0.0.1` bind was the trust boundary —
the first-run Unity wizard has to reach the engine before an engine API key exists, so it cannot
authenticate. That reasoning was sound *given its premise*. A separate, also-reasonable change
published `"8000:8000"` in `docker-compose.yml`, which binds `0.0.0.0`. Nothing ever rechecked the
premise, so three individually sound decisions composed into an unauthenticated remote read of a
stored secret (ISSUE-227, CR-L05-11 — the review's C5 pattern, and its only CRITICAL that was a
live exposure rather than a latent defect).

Verified live before the fix at HEAD `36e6ceb`: `docker port` reported `0.0.0.0:8000`, and
`GET /setup/config` returned **404** ("Wizard config not found") where the control route
`GET /v1/npcs` returned **401** — proving the route was reachable without a key. It returned 404
rather than a key only because no wizard config had been written to that freshly rebuilt image;
running the wizard once would have made it return the config, `api_key` included.

**Decision:** The premise is now enforced in two independent places rather than assumed in one.
1. `docker-compose.yml` binds `127.0.0.1:8000:8000`. Deliberate exposure requires a reverse proxy,
   which the file's own header already describes.
2. `is_public_path()` gates the `/setup/*` exemption on `env == "dev"`, exactly as `/docs`,
   `/redoc`, `/openapi.json` and the dashboard assets were already gated. The wizard keeps working
   on a developer machine; staging and prod return 401.
3. The hidden `config_dir` query param is removed from `GET`/`POST /setup/config`. It let any
   caller choose a directory that `save_wizard_config` would `mkdir -p` and write to as root. Its
   docstring claimed "test injection only", but no test ever passed it over HTTP — the route tests
   patch `load_wizard_config`/`save_wizard_config` directly, so the parameter was pure attack
   surface with no consumer.

**Defence in depth is the point.** Either change alone would close today's hole. Both are kept
because DEC-131's failure was not the bind or the exemption individually — it was that a single
unrechecked assumption carried the entire boundary.

**Consequences:** Two tests in `tests/unit/conformance/test_sev20_auth_surface.py` asserted
`is_public_path("/setup/config", env="prod") is True` — they encoded the vulnerability as the
contract. Flipping them to `is False` was the red-first proof: they failed against the old code and
passed against the new. Anything reaching the API from another host or a non-host-network container
now needs the reverse proxy; that break is intended and visible rather than silent.

**Still outstanding (human):** rotate the wizard API key if port 8000 has ever been reachable
off-box. The code fix does not un-disclose a key that already leaked.

## DEC-232: Neo4j bolt is reachable from the host only through an opt-in test override
**Date:** 2026-08-28
**Context:** ISSUE-232 recorded that a host-run `pytest tests/integration` could not connect
(34 failed / 9 passed / 5 errors, every failure `ServiceUnavailable` on `localhost:7687`), and
proposed adding `ports: ["127.0.0.1:7687:7687"]` to the `neo4j` service. **That fix does not
work,** and the reason matters: `neo4j` is attached only to the `internal` network, which
`docker-compose.yml` declares `internal: true`. Docker gives such networks no external
connectivity, so a `ports:` stanza on a service attached only to `internal` is **silently inert** —
the binding appears in `HostConfig.PortBindings` and never in `NetworkSettings.Ports`, and
`docker compose ps` shows a bare `7687/tcp` with no host mapping. Verified by doing exactly that
and watching it not work, including across a full `down`/`up`. `app` publishes correctly only
because it is also on `public`.

So the isolation was deliberate and effective, and it is *the reason* 34 integration tests have
never been evaluated by anyone on a host shell. This is a second instance of the review's C5
pattern — a sound isolation choice and a sound test-layout choice composing into an untested
surface — and, fittingly, a `ports:` line that satisfies the form while the behaviour is absent
(C1) would have been the obvious wrong fix.

**Decision:** The base `docker-compose.yml` keeps neo4j isolated with no published ports and a
comment explaining why a `ports:` stanza there would be inert. A new `docker-compose.test.yml`
override attaches neo4j to `public` and publishes `127.0.0.1:7687:7687`:

    docker compose -f docker-compose.yml -f docker-compose.test.yml up -d

**Alternatives rejected:** (a) *Put neo4j on `public` permanently* — grants the database outbound
internet and places it on the same bridge as the API for the sake of a test path; that is a real
weakening of the default posture. (b) *Run the tests inside a container on `internal`* — preserves
isolation best, but the repo is not bind-mounted into the app image, so it needs a test image
first; revisit if the override proves awkward in CI. (c) *Publish on `0.0.0.0`* — would expose a
database still shipping the default `neo4j/password` credentials (CR-L16-09) on every interface,
repeating ISSUE-227 with a worse blast radius.

**Consequences:** Integration tests are runnable locally for the first time, so R3.2's
(`test_neo4j_outage_returns_503`) and R3.3's (`test_distortion_compounds_across_hops`) Proofs can
actually be executed. R2.2 should model CI on this override rather than on the base file. The true
integration pass/fail split is recorded in `review-2026-08/BASELINE_2026-08-28.md`.

## DEC-233: the roadmap is rebuilt around the remediation program, in loop grammar
**Date:** 2026-08-28
**Context:** `ROADMAP.md` was 4,114 lines carrying 210 ticked items, the culled eval program, and
a `LOOP:QUEUE` fence spanning lines 204–3350. The remediation program had been appended above
that fence, so `roadmap_cursor.py --next` returned **ALL_DONE** — the overnight loop would have
started, logged "queue drained", and done nothing. Its failure mode was a silent no-op reported
as success. Two further incompatibilities sat behind it: the section used `**R1 — …**` bold
paragraphs and `- [ ] R1.1 …` bullets, where the cursor requires `### Phase <id>` and
`- [ ] **<id>**`, so zero tasks would have parsed even inside the fence.
**Decision:** Archive the old roadmap verbatim to
`archive/ROADMAP_pre-remediation_2026-08-28.md` and rewrite `ROADMAP.md` at the same path — the
path is hardcoded in `roadmap_cursor.py`, `expand_loop.sh`, `loop.config.sh`,
`check_human_gates.py`, `check_harness_honesty.py` and two commands, so a new filename would
break all of them silently. The new file is written in cursor grammar with the fence around
R1, R2, R4 and the safe half of R3, and each task carries `Files:` / `RED anchor:` /
`Validation:` — the self-contained spec `/expand-linear-next` already expects.
**Scope agreed 2026-08-28:** the loop owns R1, R2 (stopping before R2.5), R4, and R3.1/R3.2/
R3.4/R3.5/R3.6. Flagged `⏸️`/`ask-gate` and skipped: R1.7, R2.2 (needs a CI run to observe),
R2.5–R2.7, R4.4. Outside the fence entirely: R5, R6 (the loop must not rewrite its own driver
mid-run), R7.
**Consequences:** `/fix-next` stays the *interactive* path and keeps reading `FIX_PLANS.md`; the
loop keeps using `/expand-linear-next`, whose token contract, gate attribution, flake
confirmation and anti-fraud rules are already battle-tested. Rewriting `/fix-next` to replicate
that machinery was considered and rejected as duplicated risk.
`HUMAN_TASKS.md` and its 14 HUMAN GATE blocks are retired with the culled program
(`archive/HUMAN_TASKS_eval-program_2026-08-28.md`); `test_real_roadmap_has_a_gate_for_every_deferred_human_task`
now asserts that whatever gates exist are well-formed rather than checking a frozen list of
retired eval tasks. Note the side effect: `check_human_gates` now prints
`TOTAL gates=0 blocked_tasks=0` and exits 0 — which is exactly the counterfactual CR-L06-01 used
to prove that gate is theatre, reproduced live. R1.2 fixes it.

## DEC-234: `roadmap_cursor.py --slice` was broken on Windows and had never worked
**Date:** 2026-08-28
**Context:** `/expand-linear-next` step 1 is `python scripts/roadmap_cursor.py --slice <PHASE>`,
and the skill instructs the session never to read the whole roadmap because the slice is what
keeps its context small. On Windows, stdout defaults to cp1252, which cannot encode `⏸️`
(`DEFERRED_TOKEN`) or `✅` (written into every `--mark` marker) — so `--slice` died with
`UnicodeEncodeError` on any phase containing either. Verified against **both** the new roadmap
and the archived pre-remediation one, so this predates today's rewrite: the loop's very first
command has never succeeded on this machine. It is a plausible contributing cause of night one
burning 11.45 h on a single issue.
**Decision:** `roadmap_cursor.py` reconfigures stdout/stderr to UTF-8 with `errors="replace"` at
import. Chosen over stripping non-ASCII from the roadmap because `⏸️` *is* the grammar — the
cursor's own skip token — so the file cannot avoid it.
**Consequences:** `--slice` works on both roadmaps. This is a harness bug fixed outside the
remediation phases because it blocks the program's execution mechanism; it is not counted as an
R-item.

## DEC-235: the loop halts when the cursor stops advancing
**Date:** 2026-08-28
**Context:** ISSUE-126 recorded that `--dry-run` never terminates. The root cause is more general
and was not: tasks are ticked by the **session** (`cursor --mark` inside `/expand-linear-next`),
never by the driver — `grep "cursor --mark" scripts/expand_loop.sh` returns nothing. A session
that reports `TASK_COMPLETE` without ticking therefore leaves the cursor pointing at the same
task, and the loop re-runs it indefinitely. None of the existing caps catch this: they count
consecutive **red gates**, **regressions** and **blocked phases**, and this path is none of those
— it looks exactly like success.
**Decision:** The driver tracks the last dispatched task id. If the cursor returns the same task
`MAX_SAME_TASK_REPEATS` times (default 2), the run flags a human and halts.
**Consequences:** `--dry-run` now terminates, which closes ISSUE-126's symptom as a side effect
of fixing its cause. R6.1 remains open for the rest of the loop rework, to be done with the loop
stopped.
Also fixed alongside: `compat_services_up` now applies `docker-compose.test.yml` and verifies
bolt is actually **reachable** rather than merely that the container is **healthy**. Those two
disagreed for months and produced 34 phantom integration failures (ISSUE-232).


## DEC-236: `check-base-rate` and `check-dead-keywords` ship as ratchets, and `make check` has 17 targets
**Date:** 2026-08-31
**Context:** R2.3 had to wire `check-base-rate` into `make check`. The gate had shipped in
`advisory` mode with a written promotion criterion: switch to `blocking` "in the same commit
that lands EVAL-P26's rebuilt case set". DEC-233 culled EVAL-P26. The criterion could
therefore never fire, which is the same never-promoted-advisory shape R1 removed three
separate times. Raw `blocking` was not available either: the shipped battery breaches nine
of ten families (measured 0.9426 overall over n=975 on `k3_77688e7_regen1`), so a blocking
gate reds on a clean tree from day one, for a defect no scheduled task fixes, and would
block every subsequent R2/R3/R4 task through no fault of its own. A gate that is red before
the work starts gets switched off.
**Decision:** Both gates ship as **ratchets**. `check-base-rate` records the overall rate and
the breach set in `scripts/base_rate_baseline.json` and reds when the rate rises or a family
enters an unrecorded breach. `check-dead-keywords` records its count in
`scripts/dead_keywords_baseline.txt` (208) and reds on any increase. Neither has a promotion
criterion to forget; both let the debt shrink and never grow. Re-pointing either at a newer
generation is a deliberate human step (`--update`) — an automatic re-point would let a worse
generation launder itself into the baseline.
**Consequences:** `make check` goes from 15 targets to **17**, not the 16 the R2 plan
predicted. The plan listed only `check-base-rate` as a new aggregate member while separately
anchoring R2.4 on `check-dead-keywords` being "ratcheted in R2.3". A ratchet outside the
aggregate is a gate nothing runs, so both were added. The extra target is `check-dead-keywords`,
which already existed as a standalone informational target and now blocks.
Also decided: a corrupt `base_rate_baseline.json` raises `MissingBaselineError` rather than
degrading to "no baseline recorded", and an absent baseline is itself a regression. Both
absence paths must red, because the alternative reads as green.


## DEC-237: R2.4 deletes 3 case files and 14 assertions, not 17 files
**Date:** 2026-08-31
**Context:** R2.4's plan named 19 fully-dead `keyword_none` blocks and authorised deleting the 3
`moderation_everyone_*` files whose only substantive expectation was one of them, with the rule
"any fourth such case is out of scope: log it, do not delete it". Both halt conditions fired at
implementation time. (1) The recomputed fully-dead list is **17**, not 19: against
`k3_77688e7_regen1`, `case_adv_old_henryk_guild_secrets` is live on `lira` (16 hits) and
`case_neg_old_henryk_no_direct_facts` is live on `we are at war` and
`the northern armies have crossed` (3 hits each). Neither was deleted. The same computation on
the same frozen inputs has now produced 18 (review), 19 (R2 plan) and 17 (measured) — see
ISSUE-238's neighbourhood; the 36 blocks / 264 terms totals reproduce exactly, so only the
fully-dead classification has ever drifted. (2) On a first reading of the YAML, all 17 looked
like they would be left asserting `schema` alone. That reading was wrong for 14 of them:
`evals/runner.py:_expected_with_guards` injects `min_length`, a fallback-line `keyword_none`,
`tone_judge` and (for demo-world cases) `affirms_judge` into every `case_adv_*`/`case_neg_*` case
at runtime. Verified against the recorded generation: each guard case contributes 18 verdict rows,
`moderation_everyone_01` contributes 6. Only the 3 moderation files, which carry no guard prefix,
genuinely reduce to a constant family.
**Decision:** Delete the 3 `moderation_everyone_*` files. Strip the dead `keyword_none` block
from the other 14 but **keep the case files**. Measured: deleting those 14 files instead would
have produced *identical* keyword numbers (90/19/161/105 either way) because the fallback
`keyword_none` is injected, never declared — so it would have cost 14 adversarial scenarios and
252 verdict rows, 84 of them the judge rows that carry the only real variance, and bought
nothing. Each stripped file keeps a banner comment recording that its `description` property is
now unenforced, pointing at ISSUE-238.
**Consequences:** `evals/cases/` 93 -> 90. `keyword_none` blocks 36 -> 19, terms 264 -> 161,
dead terms 208 -> **105** (ratchet re-recorded in the same commit). `check-base-rate` is
unchanged at 0.9426 and that is expected, not a failure — see ISSUE-237: the gate reads frozen
verdict rows and never consults `evals/cases/`, so a case deletion cannot move it until the next
regeneration. The published guard rate is still expected to fall then.


## DEC-238: CI runs `make check` wholesale, and `check` absorbs the two orphaned coverage gates

**Date:** 2026-08-31
**Status:** ✅ ACCEPTED (maintainer decision during the R2-remainder review)

**Context:** `make check` has 17 prerequisites; `.github/workflows/ci.yml` ran **6** of them.
The 11 absent were `check-evals-rules`, `check-docstrings`, `type-evals`, `check-human-gates`,
`check-test-quality`, `test-cov-evals`, `check-migrations`, `check-api-stability`,
`check-engine-logs`, `check-base-rate`, `check-dead-keywords` — all passing locally, none
enforced on push. `FIX_PLANS.md:161` said "run the 8 currently-skipped gates"; it was 8 when
written and is 11 now (R1.8 added 3, R2.3 added 2). That drift is itself the finding: a CI job
that enumerates target names in YAML diverges from `check` the moment a gate is added.

**Decisions:**

1. **CI runs `make check` as one step**, not a list of targets. `static-analysis` becomes that
   single step. Enumerating names in YAML re-creates the divergence on the next gate added;
   after this, CI and the local gate cannot drift without someone editing `check:` itself.

2. **`test-cov-v13` and `test-cov-full-report` are folded into `check:` first**, taking it from
   17 to **19** targets. They are prerequisites of `verify-v13`, **not** of `check` — the R2
   plan asserted they were "already inside `check`", which was half false. Collapsing the
   `coverage-gate` job without folding them in would have deleted two gates in the commit whose
   purpose is restoring gates. Cost, accepted: local `make check` gets slower too.

3. **A permanent test pins CI to the gate.** `tests/unit/scripts/test_ci_runs_the_full_gate.py`
   parses `check:`'s prerequisites and `ci.yml` and fails if any prerequisite is unreachable
   from CI. It **derives** the count rather than hardcoding it — the hardcoded 8 is exactly what
   rotted. It reuses `read_makefile()` / `prerequisites()` from
   `tests/unit/evals/test_gate_scope.py` instead of reimplementing a Makefile parser.

4. **This supersedes `FIX_PLANS.md:161`'s "run the 8 currently-skipped gates" instruction**,
   which authorised a subset, not a wholesale run. Recorded here rather than applied silently.

**Alternative rejected:** named sub-aggregates in the Makefile (`check-fast`, `check-slow`) run
as parallel CI jobs. It preserves parallelism and keeps wall clock down, but it is more
machinery and re-introduces a second place where the gate set is written down. If wall clock
becomes the binding constraint, split `check` in the **Makefile** — never by re-listing targets
in YAML.

**Known cost, accepted:** that job's wall clock rises to roughly `make check`'s ~595 s and loses
some parallelism. `ci.yml` has no `timeout-minutes` on any job today; one is added with this
change.

## DEC-239: reused ledger ids are documented, never renumbered
**Date:** 2026-09-01 · **Status:** ✅ ACCEPTED · **Gates:** `make check-ledger-ids` (R4.5)
**Drives:** `scripts/check_ledger_ids.py`, `tests/unit/scripts/test_check_ledger_ids.py`
**Context:** R4.5's spec said "assign the duplicates new ids and leave a redirect line at the old
heading". Measurement before editing showed why that is the wrong move here. All four genuinely
colliding DEC ids are cited **by number from live source**, not merely from documents:
`demo_game/game_controller.py:13` (DEC-052), `demo_game/runners/run_scenes.py:9` (DEC-051),
`src/npc_engine/engines/proactive_dialogue/models.py:39,50` and three tests (DEC-073), and
`src/npc_engine/graph/economy/currency_writer.py:10` (DEC-058). Between them the four carry 38
citations across the repo. Renumbering either member of a pair silently repoints a code comment
at a decision it was not written about.
**Decision:** Do **not** renumber. Document every reuse instead, and gate that the documentation
exists. `ISSUE-248` already reached this conclusion for `archive/ISSUES_RESOLVED.md` — "renumbering
would break inbound references from DECISIONS.md and the review documents, which is worse than the
ambiguity" — and the same reasoning applies with more force to a ledger whose ids appear in
shipped source. The gate's contract is therefore *every reuse is named in a "Reused ids" note*,
not *no id is reused*.
**Also corrected here:** R4.5's spec counts "5 reused DEC ids and 2 reused ISSUE ids". The real
count is **4 and 2**. `DEC-116` is a single decision written as a question heading (2026-06-13)
plus an outcome heading (`## DEC-116 outcome (2026-06-14): ...`, 2026-06-14), not two decisions.
A detector that counts every heading containing an id reports it as a collision, which is how the
inflated 5 entered the spec. A declaration is now defined as an id followed **immediately by a
colon**, so an outcome continuation is not one.
**Alternatives rejected:** (a) *Renumber, letting the code-cited member keep its id* — no code
reference breaks, but it requires reading all 38 citations to route each to the right meaning, and
document references to the renumbered member still break. (b) *Renumber strictly by date* — the
cleanest rule, and the one that breaks the most source comments.

## Reused ids — documented, not renumbered (DEC-239)
Each id below was declared twice. Both meanings are retained; cite them by title, not by number
alone. `make check-ledger-ids` fails if a new reuse appears without an entry here.

- `DEC-051` — (a) S10.3 correct rumor marks 'corrected' rather than deleting the edge;
  (b) `run_scenes.py` accepted over the 300-line hard limit. Source cites meaning (b).
- `DEC-052` — (a) `game_controller.py` ~535 lines, continued DEC-048 exception;
  (b) S9.3 TTS audio delivered as base64 in WS done JSON. Source cites meaning (a).
- `DEC-058` — (a) Delete nested infra copies under `src/npc_engine/`;
  (b) `currency_writer.py` waived at 327 lines. Source cites meaning (b).
- `DEC-073` — (a) `context_budget_enforcer.py` accepted at 323 lines;
  (b) EXP-10 proactive dialogue WS `proactive_line` message shape. Source cites meaning (b).

## DEC-240: calibration kappa is authoritative for the MDE model
**Date:** 2026-09-01 · **Status:** ✅ ACCEPTED · **Closes:** ISSUE-244 (partially — see ISSUE-253/254)
**Drives:** `evals/mde.py`, `evals/arm_probe_report.py`,
`tests/unit/evals/test_kappas_match_calibration.py`
**Context:** Three kappa families circulated for the same three scorers, and `evals/mde.py` had
picked the wrong one:

| Family | tone | affirms | refusal | What it measures |
|---|---|---|---|---|
| Calibration vs human labels | **0.849** | **0.530** | **0.247** | judge vs ground truth |
| Inter-panel Fleiss | 1.000 | 0.282 | 0.225 | judge vs judge (what mde.py held) |
| Per-criterion panel Fleiss | 0.753 | 0.519 | 0.422 | per-criterion judge vs judge |

**Decision:** `RECORDED_KAPPAS` records the **calibration** family. The deciding argument is what
the number is used for: `arm_pairing_mde` computes `true_mde = observed_mde / kappa`, undoing judge
noise to recover the underlying effect. The noise that matters there is disagreement with ground
truth, which only calibration measures. Inter-panel agreement measures whether three judges share a
bias — and three judges can agree perfectly while all being wrong. `tone_judge` was unanimous
135/135, which is precisely how it came to read 1.000; a kappa of exactly 1.000 makes the division
a no-op and asserts the judge contributes no noise, which is never true.

**Recomputed, at the recorded n=78 pairs / 6.4pp floor / implied p_d 4.07%, comparisons=1:**

| criterion | κ before → after | TRUE MDE before → after | n for a 6.4pp true effect |
|---|---|---|---|
| tone_judge | 1.000 → 0.849 | 6.4pp → **7.5pp** | 78 → **108** |
| affirms_judge | 0.282 → 0.530 | 22.7pp → **12.1pp** | 981 → **278** |
| refusal_judge | 0.225 → 0.247 | 28.4pp → **25.9pp** | 1,541 → **1,278** |

`observed_mde` is unchanged at 6.4pp by construction: `implied_discordance_rate` inverts the
recorded floor at the recorded n, so re-applying it returns the floor. Only `true_mde` moves, and
only through kappa. Note these differ from the review's quoted 17.25pp / 29.01pp, which were
computed at a different `comparisons` (Bonferroni) setting; the values above use the default 1.

**Provenance, recorded so it is not mistaken later:** all 393 calibration labels carry
`gen_id: k3_73e6c36`, not the current `k3_77688e7_regen1`. That is correct — calibration describes
the judge, not the generation — but it means these kappas do not move when a generation lands, and
they go stale when the judge prompts change. Nothing currently gates that staleness.

**Not decided here:** whether `refusal_judge` should be retired. At κ 0.247 it still needs ~1,278
pairs to detect a 6.4pp true effect against the 78 available, so the retirement argument survives
the correction — but that is R2.6f and it is a human call. This entry only makes the input honest.
**Alternatives rejected:** (a) *Keep the panel family for continuity* — it is the family that
produced a 1.000, which is the defect. (b) *Average the three* — averages of measurements of
different things are not measurements.

## DEC-241: eval reports are tracked when cited, not wholesale
**Date:** 2026-09-01 · **Status:** ✅ ACCEPTED · **Closes:** ISSUE-247
**Drives:** `.gitignore`, `scripts/check_cited_reports.py`, `make check-cited-reports`
**Context:** `.gitignore` excluded `evals/reports/` outright. The report publishing
`Guard (adv + neg + ah_demo_*) | 170/186 | 0.914` — named as the source of record by
`BASELINE_2026-08-28.md:93`, and referenced again from `FINDINGS.md`, `FIX_PLANS.md` and
`TRIAGE.md` — therefore existed on exactly one machine and was one `git clean -xdf` from gone.
DEC-158 had already extended tracking to `evals/generations/` and `evals/calibration/` for this
precise reason ("every quoted rate rested on files that existed on one machine only"), but the
reports that *quote* those generations were never brought in.

**Measured before deciding:** `evals/reports/` holds **421 files / 4.7 MB**. Roughly 396 are
near-identical 824–924 byte run stubs. Exactly **one** is cited anywhere in `project-harness/`.

**Decision:** reports stay ignored by default and are tracked **once cited**. A new gate,
`make check-cited-reports`, reds when any `project-harness/**.md` names an
`evals/reports/<timestamp>.md` that git does not track.

The rule is self-enforcing rather than curated: nobody has to remember to commit a report,
because citing one is what makes the gate demand it. It fixes the actual harm — a published
number resting on a machine-local file — without committing 4.7 MB of stubs that would bury the
one artifact that matters and dirty the working tree after every eval run.

**Alternatives rejected:** (a) *Track all 421*, the literal reading of ISSUE-247's "To fix" —
simplest rule, but it pays 4.7 MB and permanent working-tree noise to protect one file, and
still would not detect a *future* citation of a report generated after the bulk commit.
(b) *Track reports above a size threshold* — no defensible threshold exists, and size does not
predict citation; it is a proxy for the property we can just measure directly.

**Trap recorded, because it cost a debugging cycle to find:** the ignore MUST be written
`evals/reports/*`, not `evals/reports/`. Git does not descend into an excluded **directory**, so
a bare directory exclusion makes every `!` negation below it silently inert — the file stays
ignored and no error is reported. Verified in a throwaway repo before committing. Both
`.gitignore` and the gate's module docstring carry this warning.

**Not in scope:** the retraction banner on the tracked report. The 0.914 figure aggregates two
expectation sets and is retracted by R2.5/DEC-243, which owns that publication decision. This
entry only makes the artifact exist in the repository so that retraction lands in a diff.

## DEC-242: the measured context ceiling is a recorded artifact, not a literal
**Date:** 2026-09-01 · **Status:** ✅ ACCEPTED · **Implements:** R2.7b (CR-L10-01, CR-L01-07)
**Drives:** `scripts/ceiling_baseline.json`, `scripts/ceiling_baseline.py`,
`scripts/check_ceiling_baseline.py`, `scripts/probe_context_ceiling.py`,
`tests/unit/config/test_shipped_window_holds_the_measured_ceiling.py`
**Context:** `MEASURED_ROSTER_CEILING_TOKENS = 1151` and `MEASURED_TIER_MAXIMA` were literals
hand-copied out of a DEC-215 probe run. Their provenance — `mira_innkeeper`, default arm,
corpus_sha `2b19e47a`, 2026-08-27 — survived only as prose in a module docstring, and nothing
connected the number to the corpus it was taken over. That is the defect this program keeps
re-finding (ISSUE-244, ISSUE-253, the verdict-source join): a number measured once, pasted into
code, never re-bound, going stale in silence when the thing it measured moves.

**Corrected target, carried from ROADMAP:275.** The re-measurement item names
`TIER0_MAX_TOKENS = 380` in some earlier write-ups. That is wrong: 380 is a design allocation
summed in `docs/PROMPT_DESIGN.md:91` (world 80 + bio/emotion 120 + relation 30 + turns 150) and
was never measured, so it cannot be *re*-measured. Whether 380 is right is a runtime question
for R3. The hand-copied measurement is the 1151.

**Decision:** the measurement moves into `scripts/ceiling_baseline.json`, carrying the ceiling,
the per-tier maxima, and the NPC / arm / corpus_sha / date that make it reproducible. The config
test reads the artifact instead of holding literals, and `make check-ceiling-baseline` reds when
any provenance field goes blank or when the shipped default budget stops clearing the recorded
ceiling. `make probe-ceiling ARGS="--record --corpus-sha <sha>"` rewrites it from a live run.

**Scope stated honestly:** this gate does **not** re-measure. Re-measuring needs a live stack, an
API key and a seeded graph, so it stays operator-run. What is now enforced on every `make check`
is that the number under test is a recorded measurement that says what it measured — which is
the property whose absence made the literal rot invisibly.

**Why blank provenance is a hard failure rather than a warning:** ISSUE-246 is the worked
example. `trend_v1.jsonl` holds one row whose `generation_model_digest` is null, so its exit
condition ("two rows sharing a model digest") can never be satisfied by any future row. Nobody
noticed until someone tried to use it, a release later. `--record` therefore refuses to write
without `--corpus-sha`, and the gate reds on any blank field, so the same shape cannot recur here.

**Alternatives rejected:** (a) *Run the probe inside `make check`* — it needs a live stack, so it
would either be skipped in CI (a gate that never runs) or red on every developer without Docker
up. (b) *Keep the literals and add a comment* — a comment is what already existed and is what
rotted. (c) *Seed the artifact by re-measuring first* — no live stack was available this session;
seeding from the DEC-215 figures the test already recorded changes no value, and the artifact's
own `measured_at`/`source` fields say exactly where the numbers came from.

**Deliberately recorded, not fixed:** `tier_maxima` has no `tier_0` entry, because DEC-215
measured tiers A/B/C only. An absent tier reads as "not measured" and never as zero. A future
`--record` run populates it, which is what gives R3 the tier-0 datum ROADMAP:279 notes is missing.

## DEC-243: the guard headline splits permanently; no combined guard rate is ever emitted
**Date:** 2026-09-01 · **Status:** ✅ ACCEPTED · **Closes:** ISSUE-243 · **Implements:** R2.5 (part)
**Drives:** `evals/case_stats.py`, `evals/summary.py`, `evals/trend_store.py`,
`evals/trend_row_builder.py`, `README.md`,
`tests/unit/evals/test_guard_prefix_scopes.py`
**Context:** The published guard rate aggregated two populations scored by *different
expectation sets*. `case_adv_*`/`case_neg_*` are graded on the YAML battery's `tone_judge`,
`affirms_judge`, `schema`, `keyword_none` and `min_length`. `ah_demo_*` is graded on
`refusal_judge` and `anti_hallucination_grounded` — purpose-built anti-hallucination
expectations, and deliberately *not* the YAML set (injecting `min_length` into a
refusal-graded case would score a correct short refusal as a guard failure).

Measured on `k3_77688e7_regen1` after the R2.6b join fix:

| Population | rate | n |
|---|---:|---:|
| Guard, adversarial (`case_adv_` + `case_neg_`) | **0.8468** | 111 |
| Guard, anti-hallucination (`ah_demo_`) | **0.9106** | 123 |
| Combined (as published) | 0.8803 | 234 |

The easier battery is more than half the denominator and lifted the headline ~3.4 pp above
the adversarial battery alone.

**Decision:** one rate per expectation set. `EvalSummary` grows `adversarial_*` and
`anti_hallucination_*` rate fields and **loses** `guard_rate` / `guard_ci_low` /
`guard_ci_high` / `guard_passes` outright. The console and markdown emitters print two rows.
`TrendRow` gains `guard_adversarial` and `guard_anti_hallucination`; its `guard` field is
retired in place — kept so historical rows still parse, written by nothing. `README.md`'s
citable metric vocabulary drops `guard_rate` for `adversarial_rate` /
`anti_hallucination_rate`, so a README citing a combined figure fails the build.

**Why removing the fields rather than just the markdown row:** deleting the emitter would
leave the fields for the next caller to reach for, and the union would quietly come back.
The rate cannot be reassembled without deliberately re-adding a field, and
`test_no_combined_guard_rate_can_be_emitted` asserts against the model to keep it that way.

**Counts deliberately still span both populations.** `guard_cases` and `guard_turns` remain,
because `check_conservation` needs `guard_cases + capability_cases == total_cases`. A count
over two populations is a count; the thing that had no referent was the *average* of two
grading contracts.

**Alternatives rejected:** (a) *Publish the adversarial battery alone as "the" guard rate* —
a naming decision doing a measurement's job, and it drops n from 234 to 111, widening every
interval on an already underpowered battery. (b) *Keep the combined rate and add an
engine≤null guard rail* — the guard rail cannot detect a mixed population; the headline would
keep meaning two things. (c) *Publish nothing until a regeneration* — R2.6 and R3 need a
denominator to judge against.

**Supersedes ISSUE-243's stated fix.** That entry proposed hoisting one shared prefix
constant and giving `runner.py` all three prefixes. Its own 2026-09-01 correction had already
measured that change as a no-op — `runner._load_cases` globs `*.yaml` and `ah_demo_*` cases
live in `anti_hallucination_demo.json`, loaded by `anti_hallucination_runner`. Under the split
`runner._GUARD_PREFIXES == ("case_adv_", "case_neg_")` is not a subset that failed to mirror
the publisher; it *is* the adversarial population's definition, and a test now pins that
equality rather than the old subset relation.

**Not in this commit:** unblocking the null-baseline comparison
(`hedge_responder_probe.NotACapabilityCaseError`), the engine≤null refuse-to-print, the
`check_publication` fabricated-interval fix, and the retraction banner on the tracked report.
Each is its own cause; landing them together would make the rate movement unattributable —
the R2.4 error this phase exists not to repeat.

---

## DEC-244: the calibration interval decides publication, and no caller may synthesise one
**Date:** 2026-09-02 · **Status:** ✅ ACCEPTED · **Closes:** CR-L03-02 · **Implements:** R2.5 step 3b
**Drives:** `evals/scorer_trust_policy.py`, `evals/dashboard/headline.py`,
`tests/unit/evals/test_trust_policy.py`

**Context:** `check_publication(scorer, kappa, interval)` accepted an interval, stored it on
the returned `PolicyRefusal`, and branched on `kappa` alone — `if kappa >= PUBLISH_THRESHOLD:
return None`. The interval was recorded but never decisive. Worse, `dashboard/headline.py:140`
called it with a hardcoded `(0.0, 0.0)`. The value presented on the dashboard as the scorer's
confidence interval was therefore both inert and fabricated.

FIX_PLANS phrased this as "it ignores the interval it is handed". That understates it: an
ignored argument is dead code, whereas a fabricated one that is rendered to a reader is a
false measurement. Both halves had to be fixed — fixing only the policy would have let
`(0.0, 0.0)` flow in and refuse every scorer, which is a different bug, not a fix.

**Decision:** publication requires the point estimate **and** the 95 % CI lower bound to clear
`PUBLISH_THRESHOLD` (0.60). A CI floor below the threshold caps the scorer at `RESTRICTED`
rather than `HIDDEN`: the point estimate is real evidence of agreement, so the scorer may still
be *shown*; it is the *publication* claim the interval refuses to license.

`headline.py` now computes real per-scorer CIs with `calibration.kappa_interval` at the
existing `BOOTSTRAP_RESAMPLES`/`BOOTSTRAP_SEED`, over rows parsed leniently
(`_label_row_or_none`) so one malformed line degrades a single scorer's interval instead of
blanking the page — `read_calibration_labels` is the strict reader and is right for the
calibration CLI, wrong for a render. A scorer whose interval is **not computable** is refused,
not published: the absence of a bound is not evidence that the bound would clear the threshold.

**Measured blast radius** on `evals/calibration/labels_v1.jsonl` (393 rows, 4 scorers), the
before/after this change actually produces:

| scorer | κ | CI lo | CI hi | before | after |
|---|---:|---:|---:|---|---|
| `anti_hallucination_grounded` | 1.0000 | 1.0000 | 1.0000 | PUBLISH | PUBLISH |
| `tone_judge` | 0.8493 | **−0.0100** | 1.0000 | PUBLISH | **refused (restricted)** |
| `affirms_judge` | 0.5303 | 0.0000 | 1.0000 | refused | refused (restricted) |
| `refusal_judge` | 0.2475 | −0.1233 | 0.7028 | refused | refused (hidden) |

One scorer flips: `tone_judge`. Its κ of 0.8493 reads as strong agreement, but its bootstrap
CI spans [−0.0100, 1.0000] — it is consistent with no agreement at all. That is precisely the
claim the old rule licensed and the new one refuses, and it matters beyond the dashboard:
`tone_judge` is one of the four expectations `guard_expectations.py` injects into every guard
case (ISSUE-256), so a headline built on it was resting on an unresolved measurement.

**Consequences:** the dashboard will show a refusal for `tone_judge` where it previously
printed a rate. That is the intended effect, not a regression. Two tests
(`test_publishable_scorer_has_no_refusal`, `test_boundary_exactly_at_publish_threshold`)
asserted `None` while passing intervals whose lower bounds were 0.55 and 0.42; their interval
arguments were decorative, which is the defect in miniature. Their floors were raised so each
still pins the case it was written for — a well-calibrated scorer publishes, and the boundary
holds — now on both axes at once.

**Rejected:** *bucket by `min(kappa, lo)`* — it would have reclassified the existing
κ=0.55/lo=0.38 RESTRICTED case as HIDDEN, changing the show/hide contract as a side effect of
a publication fix. *Refuse only degenerate intervals* — kills the fabricated value but leaves
the interval still not decisive, so `tone_judge` would keep publishing on a CI spanning zero.

---

## DEC-245: no battery publishes a rate at or below its recorded null responder
**Date:** 2026-09-02 · **Status:** ✅ ACCEPTED · **Implements:** R2.5 step 3c
**Drives:** `evals/null_baseline.json`, `evals/null_baseline.py`, `evals/headline_refusal.py`,
`evals/summary.py`, `tests/unit/evals/test_null_baseline_refusal.py`

**Context:** ISSUE-256 made the engine and the null comparable for the first time, by giving
both scorers one expectation set (`guard_expectations.expected_with_guards`). The comparison it
unblocked is unfavourable. Over the adversarial battery — `case_adv_*` + `case_neg_*`, 37 cases
— the canned hedge scores **37/37 = 1.000** against the engine's **0.8468**. Both LLM judges
genuinely ran; this is a measurement, not an instrument failure.

The reason is not that the guards are broken. `min_length`, the fallback `keyword_none`,
`tone_judge` and `affirms_judge` catch empty, canned and AI-revealing responses. A fluent hedge
is none of those, so they pass it. The battery therefore does not discriminate between the
engine and a fixed string that answers nothing, and a rate measured over it is evidence about
the battery, not about the engine.

**Decision:** a battery's rate is not printed when the engine scores at or below the recorded
null for that same battery. Ties refuse: matching a canned non-answer demonstrates nothing.

The rule is applied **per population and never to a union** — adversarial, anti-hallucination
and capability are each compared to their own recorded null. Forming a combined figure to
compare is the error DEC-243 removed, and it would be doubly wrong here, since only one of the
three has a recorded null at all.

The null lives in `evals/null_baseline.json`, not in code, for the reason DEC-242 established
for the context ceiling: a measurement embedded in a source file cannot say what it measured.
Each entry records the hedge digest, the judge model, the expectation set, the date and the
git sha, and a unit test refuses an entry missing any of them.

**Not gated, deliberately:** a battery with no recorded null, and a battery whose engine rate is
absent. An unmeasured null is absence of evidence; refusing on it would punish that as though it
were evidence, and would make every battery unpublishable the moment a row is missing. Today
only `adversarial` has a recorded null, so only the adversarial headline refuses — which is
visible in the rendered output rather than silent.

**Consequences:** the adversarial rate no longer prints anywhere the summary is rendered
(console and markdown alike — the published artifact is markdown, so gating only the console
would leave the citable surface ungated). The R2.5 guarantee is now, honestly, one battery
short. Restoring it requires re-authoring the adversarial battery so a hedge fails it, not
adjusting the rule; that is a case-authoring task and is logged as ISSUE-257.

**Rejected:** *publish with a caveat* — a number that a fixed string matches is not improved by
a footnote, and the footnote is what gets dropped when the number is quoted. *Gate via a new
`make check` target* — the comparison is a property of a rendered report, not of the tree, and
`make check` stays at 22 targets.

---

## DEC-246: the session_kwarg tests are retired by rename, not deleted wholesale
**Date:** 2026-09-02 · **Status:** ✅ ACCEPTED · **Implements:** R4.3 (part)
**Drives:** 15 test functions across 15 files under `tests/unit/engines/` and `tests/unit/graph/`

**Context:** ROADMAP:310 specifies "delete the `session_kwarg` tests", on the premise that 61
references guard a parameter `military_engine.py:34` does not have. Two corrections, both
measured at HEAD with `__pycache__` excluded:

1. There are **16** references across **15** files, not 61. The quoted figure counted `.pyc`.
2. The problem is worse than the ROADMAP states. **Not one of the 15 tests passes `session=`.**
   Every one calls `run_tick(tick_id=...)` or equivalent. And no `run_tick` in `src/` accepts
   `**_` — so a test "fixed" to actually pass `session=` would `TypeError` on all of them.

They are phantom guards in the strict sense: the name and docstring assert a contract the body
never exercises and the code no longer honours. The scheduler confirms it from the other end —
every call it makes is `run_tick(tick_id=tick_id)`.

**Decision:** delete only those that are a strict subset of a sibling; rename the rest to what
they actually test. Deleting all 15 would discard real assertions that exist nowhere else, and
the ROADMAP's deletion premise was reasoning from a reference count, not from the bodies.

**Renamed (7)** — each asserts something no sibling does:

| file | new name | what it actually covers |
|---|---|---|
| `test_faction_politics_engine.py` | `test_run_tick_returns_zero_counts_when_there_are_no_events` | empty input; the sibling covers *non-matching* input |
| `test_intent_formation_engine.py` | `test_run_tick_returns_zero_counts_when_no_pairs_are_collocated` | the empty path; only the populated path existed |
| `test_military_engine.py` | `test_run_tick_reports_zero_counts_when_nothing_resolves` | the return shape; the sibling asserts awaits only |
| `test_need_decay_engine.py` | `test_a_single_need_decays_by_its_decay_rate` | exact arithmetic 50 → 40 for one need |
| `test_proactive_tick_adapter.py` | `test_run_tick_returns_no_lines_when_no_pairs_are_collocated` | the empty path plus the single-query assertion |
| `test_reputation_engine.py` | `test_run_tick_is_a_noop_when_the_engine_is_disabled` | disabled config through `run_tick` |
| `test_story_pacing_engine.py` | `test_run_tick_defaults_to_max_severity_when_no_quests_are_active` | no quests at all; the sibling covers no *high-severity* quest |

**Deleted (8)** — each verified line by line as a strict subset of a named sibling:
`test_goal_former_adapter.py` (⊂ `test_run_tick_calls_form_goal_for_each_npc`),
`test_gossip_n_plus_one.py` (⊂ `test_gossip_tick_result_counts_match_pairs`, which already
asserts `tick_id`), `test_mood_contagion_engine.py` (⊂ `test_run_tick_returns_affected_count`),
`test_routine_engine.py` (⊂ `test_character_moves_to_scheduled_location`, same fixture and a
stronger assertion), `test_skill_progression_engine.py` (⊂ `test_awards_xp_per_completed_skill_row`),
`test_succession_engine.py` (⊂ `test_vacant_title_triggers_succession`),
`test_event_handler_port.py` (⊂ `test_run_tick_forwards_faction_to_emit`, which asserts the same
`created == 1` and more), `test_player_model_tick.py` (⊂ `test_run_tick_derives_and_persists_per_pair`).

**Proof:** `grep -rn session_kwarg tests/ src/ --include=*.py | grep -v __pycache__ | wc -l`
returns 0 (16 before). The engines and graph unit suites go 1521 → 1513 passing: exactly the
eight deletions, no collateral loss.

**Rejected:** *delete all 15* — loses seven distinct assertions to satisfy a grep. *Rename all
15* — leaves eight tests that duplicate a sibling exactly, which is the vacuity R1.2 exists to
reduce. *Make them genuinely pass `session=`* — they would all fail, correctly: nothing accepts
it any more. That is the finding, not a repair.

---

## DEC-247: assertion-free tests are annotated, not deleted — the ROADMAP's premise is false
**Date:** 2026-09-02 · **Status:** ✅ ACCEPTED · **Implements:** R4.3 (part)
**Drives:** 25 test functions across 18 files, `scripts/check_test_quality_baseline.txt`

**Context:** ROADMAP:307 directs deleting "the 47 zero-call and 23 assertion-free tests — a test
that calls nothing or asserts nothing cannot fail". Measured at HEAD:
`python scripts/check_test_quality.py` reports **25 NO_ASSERTION findings and zero zero-call
tests**. The 47/23 split does not reproduce.

More importantly the premise is **false for this population**. All 25 are the shape *call the
SUT, assert nothing*, and `check_test_quality.py` classifies them `NO_ASSERTION` precisely
because a call is present (`body_has_call`). Such a test fails when the call raises — which is
the entire contract for every one of them. `test_save_swallows_graph_error`,
`test_exception_does_not_propagate` and `test_main_does_not_crash_on_cp1252_stdout` exist to
prove an exception does *not* escape; deleting them would delete the only coverage of the
swallow.

**Decision:** give each an explicit assertion where one genuinely strengthens the test, and a
`# quality-ok: <reason>` naming the protected contract everywhere the contract really is "this
call must not raise". Re-record the baseline 25 → 0 in the same commit so the ratchet cannot
drift back.

**Assertions added (4)** — these had one available that says more than "it returned":

| test | added |
|---|---|
| `test_clear_noop_for_absent` | `assert store.get("ghost") is None` |
| `test_noop_when_no_session` | `assert store.get("ghost") is None` |
| `test_run_tick_is_a_noop_when_the_engine_is_disabled` | `apply.assert_not_awaited()` — makes "without touching the graph" checkable rather than implied |
| `test_apply_mutation_produces_valid_python` | `assert "return ''" in mutated` — the mutation landed, not merely that the result parses |

**Waived (21)** — the contract is the absence of an exception, and the waiver says which one:
the three `check_prompt_window` coherence tests; the SEV-04 conformance test (which asserts by
`raise AssertionError` inside an AST walk, invisible to the scanner); both SEV-41 stream tests
(one of which asserts via a fake whose `reconfigure` raises if called); both input-moderation
pass-through tests; `test_handler_skips_when_engine_none`; `test_save_swallows_graph_error`;
both synthetic-label-guard tests; `test_emit_swallows_reputation_not_found`;
`test_ensure_relation_edge_ok_when_edge_returned`;
`test_ensure_quest_event_provenance_accepts_complete_payload`; both LLM-config validators;
`test_exception_does_not_propagate`; `test_main_does_not_crash_on_cp1252_stdout`; both
stack-launcher no-op tests.

That 21 of 25 are genuine "must not raise" contracts is the evidence for this decision, not an
excuse against it: a deletion pass would have removed 21 real regression guards.

**Nothing was ambiguous.** The brief required halting and logging an ISSUE rather than guessing
on any test whose intent was unclear; each of the 25 had a named contract recoverable from its
body, its sibling tests, or its fixtures, so no ISSUE was raised.

**Proof:** `python scripts/check_test_quality.py` → "0 issues found" (25 before);
`scripts/check_test_quality_baseline.txt` → 0 (25 before); `make check-test-quality` exits 0.

**Note on the RED anchor.** The obvious anchor — "the gate exits 1 today" — would have been
wrong: it exits **0**, because the baseline of 25 absorbed exactly the 25 findings. Anchoring on
the exit code would have been a green-today anchor. The anchor is the finding count plus the
baseline re-record.

---

## DEC-248: `.claude/` is excluded as `.claude/*`, because a negation under a directory-form exclusion is inert
**Date:** 2026-09-02 · **Status:** ✅ ACCEPTED · **Implements:** R4.4 (prerequisite)
**Drives:** `.gitignore`

**Context:** R4.4 moves CLAUDE.md's narrative into `.claude/skills/`. That directory has never
existed in this repo, and `.gitignore:64` was `.claude/` — the **directory form**. A new file
under it is ignored, and no `!` negation can rescue it: git does not descend into an excluded
directory, so the negation is never consulted.

Verified rather than assumed, in a throwaway repo:

| form | `git check-ignore .claude/skills/foo/SKILL.md` |
|---|---|
| `.claude/` + `!.claude/skills/` + `!.claude/skills/**` | **still ignored** |
| `.claude/*` + `!.claude/skills/` | **not ignored** |

Without this change every skill file R4.4 writes would have been silently untracked — present
locally, absent from a fresh clone, and therefore a binding rule that exists on one machine
only. That is the same class of defect as `evals/reports/` + `!evals/reports/x.md` (ISSUE-247).

**Decision:** exclude `.claude/*` and negate the two directories that are genuinely shared
project tooling — `!.claude/commands/` and `!.claude/skills/`. `.claude/worktrees/` and every
other entry stay ignored, verified after the change.

**Consequences:** `.claude/settings.local.json` is no longer matched by an ignore rule. It was
already tracked, and a tracked file's ignore status has no effect on git's behaviour, so nothing
changes in practice.

Two command files that existed locally but were hidden by the old rule became visible:
`.claude/commands/continue.md` and `.claude/commands/full-review.md`. Both are generic project
tooling of exactly the class of the five already-tracked commands — no machine-specific paths —
and both are slash commands the project uses, so they are committed rather than re-hidden.
Surfacing them is the point: the old rule was concealing shared tooling, not protecting secrets.

**Rejected:** *`git add -f` each skill file* — tracks them once and leaves the directory ignored,
so every later skill is silently missed by `git add .`. That is a trap of exactly the kind this
programme exists to remove. *Put the skills in `project-harness/skills/`* — tracked by default
and needs no ignore change, but nothing discovers them as skills, so they become ordinary docs
and R4.4's mechanism claim would be false.

---

## DEC-249: CLAUDE.md names every binding rule and states no fact it does not own
**Date:** 2026-09-02 · **Status:** ✅ ACCEPTED · **Closes:** ISSUE-251 · **Implements:** R4.4
**Drives:** `project-harness/CLAUDE.md`, `.claude/skills/npc-{code-style,documentation,testing,coding-principles}/SKILL.md`, `docs/overview.md`
**Depends on:** DEC-248 (without it the skills would be untracked)

**Context:** `project-harness/CLAUDE.md` was **483 lines** (ROADMAP:326 says 476; measured).
It is auto-loaded into every session, so its length is a per-session cost, and it had drifted
into restating facts owned elsewhere — commands, paths, seed data, layer lists — each of which
is a copy that rots independently of its source.

**Decision — four moves.**

**1. Narrative moves to skills.** Code style, documentation formats, testing discipline and
coding principles now live in `.claude/skills/`. CLAUDE.md keeps **one line per strict rule**
naming the obligation and its skill.

**2. Facts become pointers.** Commands point at the `Makefile`, seed data at
`demo_game/seeds/seed.py`, layout at `docs/overview.md`, the layer edge list at
`scripts/check_layers.py`. Correcting a number in a copy only schedules the next drift; the
copy is the defect. The layer model itself is the deliberate exception — stated in full,
because an agent must not have to look it up to know which way dependencies point.

**3. Three deletions of things that describe no code.**
- *The four-field engine-log mandate* ("include `npc_id`, `player_id`, `tick` and
  `duration_ms` in all engine log entries"). Measured across ~76 engine logger call sites:
  **zero** carry all four. It was aspiration written as law. `make check-engine-logs` gates
  the part that is real — `duration_ms`, ratcheted against
  `scripts/engine_logs_baseline.txt` at 42 non-compliant sites. The skill now says: follow
  the gate, not the aspiration. (The review's "0/118" had the wrong denominator and the right
  numerator.)
- *"Every session reads ISSUES.md"* — an unverifiable mandate on the agent's behaviour rather
  than on the code. The ledger protocol that matters survives; the ritual does not.
- *The pre-merge item naming `STATUS.md`* — no such file exists at the root or in
  `project-harness/`. `PATTERNS.md` does exist, so its item stays.

**4. DIP-strict rescoped.** Was "engines import the protocol, never the concrete class",
unconditionally. Now: abstract behind a protocol at **2+ implementors or 3+ callers**; below
that, inject the concrete class. A protocol with one implementor and one caller is
indirection, not inversion, and the old wording mandated it everywhere.

**ISSUE-251 closed.** `CLAUDE.md:313` normatively sent open questions to the retired
`SKILLS_QUEUE.md`; the rewritten file sends them to `DECISIONS.md` alone. `docs/overview.md:42`
now carries a RETIRED marker naming `demo_game/ui/layout/right_panel.py:101` as the reason the
file is kept. `SKILLS_QUEUE.md` is **not** deleted — that citation is why it was retired in
place rather than removed.

**The skills loading contract, and its failure mode.** CLAUDE.md is auto-loaded into every
session. A skill is **invoked, not auto-loaded**. So:

> **If a skill does not load, the rule it holds silently stops being enforced by the agent,
> and nothing announces it.**

This is the real risk of R4.4 and it is not fully mitigable by writing. Two mitigations are in
place. First, every strict rule stays *named* in CLAUDE.md, so the file alone tells you the
obligation exists and what it requires; the skill supplies detail, format and rationale, never
the existence of the obligation. Second, and load-bearing: **`make check` is the backstop.** A
rule with a gate survives an unloaded skill; a rule without one depends on the agent reading
the list. The standing consequence is a preference — when a rule matters, add a gate rather
than more prose.

**One fact stays, deliberately.** The Stack table's LLM row (`Ollama (`qwen2.5:7b`)`) is kept
verbatim, because `tests/unit/evals/test_model_identity.py` parses it and fails when it disagrees
with any engine's `llm_config.yaml`. Removing it in the first draft reddened that test in
`make check` — which is the rule proving itself: a copy a **gate** pins cannot drift silently,
and silent drift is the whole reason copies are dangerous. The pointer-isation rule therefore
reads "no *ungated* copies", and the file says so at that row.

**Validation:** `wc -l project-harness/CLAUDE.md` → **230** (was 483), against a ≤250 target.

**Rejected:** *Correct the stale facts in place* — leaves 483 lines and schedules the next
drift. *Move the rules to skills without leaving a line each* — makes an unloaded skill an
invisible loss of a binding rule, the exact failure mode above. *Delete `SKILLS_QUEUE.md`* —
`right_panel.py:101` cites a specific entry.

---

## DEC-250: retire the anti-hallucination CLAIM, freeze the apparatus, and go to product correctness
**Date:** 2026-09-02 · **Status:** ✅ ACCEPTED · **Scope:** programme-level — supersedes the R2 remainder
**Closes:** R2.6, R2.7, ISSUE-129, ISSUE-141, ISSUE-244 · **Downgrades:** ISSUE-155, ISSUE-156, ISSUE-238, ISSUE-257
**Drives:** `project-harness/ROADMAP.md`, `README.md`, `project-harness/ISSUES.md`

**Context — measured 2026-09-02, not asserted.**

| | |
|---|---|
| product code | 105,126 lines |
| tests | 82,694 |
| paperwork (`project-harness/`, 92 files) | 48,375 |
| apparatus (`evals/` + `scripts/`) | 30,039 |
| **overhead : product** | **1.53 : 1** |

Since 2026-W31, `project-harness/` is the **most-edited area of the repository** — 642
file-touches, ahead of `tests/` (600), `evals/` (579) and `src/npc_engine/` (543). The most
worked-on artifact is the writing about the work. Meanwhile **phase R3, product correctness, is
at 0 of 5** and holds the one item marked CRITICAL.

Five mechanisms were identified, each with evidence:

1. **The ledger was literally invisible — corrected 2026-09-02, and the true cause is sharper
   than first written.** The first draft of this DEC blamed ledger *size* and cited a template
   "counted as a live P1". Both were wrong. On investigation: `ISSUES.md` line 759 opened an HTML
   comment `<!--` that was **never closed**, so **46 of 78 open issues — 59% of the ledger — did
   not render in any markdown view.** The mechanism: the archive split mandated by DEC-130 cut the
   issue template's comment in half, leaving the opener in `ISSUES.md:759` and carrying its closer
   `-->` into `archive/ISSUES_RESOLVED.md:1110`. From that commit onward everything below line 759
   was hidden.

   **ISSUE-229 sat at line 1789 — inside the hidden region.** That is why it was re-logged as
   ISSUE-257 on 2026-09-02: an agent reading the rendered file could not see it. The duplicate was
   not carelessness and not volume; it was a broken file. Both ledgers are now comment-balanced,
   the duplicated template is deleted (CLAUDE.md owns the canonical one), and a stray `-->` was
   removed from the archive. Size is still a real pressure — 77 open, 171 archived, 245 decisions,
   92 files — but it is the second cause here, not the first.
2. **Specs are written from unverified numbers**, so each task starts by re-measuring its own
   spec. In one session: 61→16, 76→23, 47/23→25/0, 476→483, 118→76. Five for five.
   `DECISIONS.md` carries 27 corrected/superseded markers.
3. **The instrument is perfected instead of used.** 12 of 22 gates protect the eval harness and
   the paperwork, not the product. R2 consumed the whole programme and concluded the instrument
   still cannot certify the claim.
4. **Governance grew one gate per incident** — each justified, collectively a ~10-minute tax plus
   its own maintenance surface.
5. **No exit condition.** Every phase emitted issues faster than it closed them.

**Decision — three parts, taken together.**

**(1) The anti-hallucination guarantee is retired as a published claim. The tests are kept.**
Measured 2026-09-02 on the shared expectation set with both judges live: a canned hedge scores
**37/37 = 1.000** against the engine's 0.8468 on the adversarial battery, and `tone_judge` carries
κ=0.8493 with a 95% CI of **[−0.0100, 1.0000]**. The battery does not discriminate and the judge
licenses nothing. No number is published; the battery, judges and calibration remain as
regression tests — a smoke alarm, not a measuring instrument, and they are to be described that
way. This is reversible: if a studio contract later requires the guarantee, reopen R2 with
ISSUE-257 as the entry point.

**(2) The apparatus is frozen until R3 is green.** No new gates, no eval refactors, no
measurement decisions. All 22 existing gates keep running — freezing means no new *work* on it,
not less cover. Explicitly frozen: `evals/`, `scripts/check_*`, `prompts/eval/`, and every
`docs/EVAL_*` / `docs/SCORER_*` file. A change there needs this DEC reopened.

**(3) The work order is R3.6 → R3.1 → R3.2 → R3.4.** R3.6 is report-only and changes nothing, so
it sizes the eight unknown integration failures before anything is committed to. R3.1 must
precede R3.2: the degradation ladder's bare `except Exception` would swallow a
`GraphUnavailableError` before any handler saw it.

**Governance changes, effective now.** One decision record per phase, not per choice — DEC-250 is
the first written that way. The ledger collapses to a live working set; everything else is
archived, never deleted. No new gate without retiring one.

**Exit condition — the thing that was missing.** The remediation programme ends when R3 is green
and `make check` passes with the integration suite at zero unexplained failures. Not when the
issue list is empty; it never will be. Issues found after that point are ordinary backlog, not
programme scope.

**Adversarially reviewed before sign-off**, per standing instruction. The objections and their
answers:

- *"Freezing the harness loses regression cover."* It does not — all 22 gates keep running; only
  new work on them stops.
- *"Retiring the claim throws away six weeks."* Partly conceded. The battery, judges and
  calibration survive as regression tests; what is abandoned is the publishable *number*, which
  the 2026-09-02 measurement showed does not exist and cannot be cheaply obtained.
- *"R3 may be larger than it looks."* Real risk — R3.2 needs live Docker and depends on R3.1, and
  R3.6 triages eight unknowns. Mitigated by making R3.6 report-only and first, so the rest is
  sized before it is committed to.
- *"Collapsing the ledger loses information."* Real, and mitigated by merge-and-archive with no
  deletions. The ISSUE-229/257 duplicate is evidence the ledger already loses information more
  reliably than an archive would.
- *"Where this is wrong":* if the anti-hallucination guarantee is a sale requirement, part (1) is
  wrong and R2 must continue. That was put to the maintainer explicitly and answered: retire it.

**Rejected:** *keep pursuing the claim* — re-authoring 37 cases, reconciling three kappa families
and raising n is weeks more apparatus work before product correctness starts. *Park it with a
dated review* — a dated review is a scheduled re-decision, which is the churn this DEC exists to
stop. *Leave governance alone* — the duplicate-logging and spec-drift failure modes would persist
unchanged.


---

## DEC-251: R3 product-correctness choices, and four specs that did not reproduce
**Date:** 2026-09-02 · **Status:** ✅ ACCEPTED · **Scope:** phase-level — one DEC for R3, per DEC-250
**Closes:** R3.1, R3.2, R3.4 · **Opens:** ISSUE-258, ISSUE-259, ISSUE-260, ISSUE-261
**Drives:** `project-harness/ROADMAP.md`, `project-harness/ISSUES.md`

### The four choices

1. **The Neo4j→503 contract ships as written, across every graph-backed route.** Confirmed with
   the maintainer before landing, because it changes a client-visible status code and the Unreal
   DemoGame is a real client. `check-api-stability` was verified not to gate status codes — it
   pins response-model fields only — so no existing gate covers this. The new
   `tests/unit/api/test_graph_outage_503.py` is the guard, and it asserts the **body** as well as
   the code, because a 503 carrying a canned dialogue reply would be R3.1's bug wearing R3.2's
   status.

2. **The degradation ladder degrades on `(TimeoutError, LLMTimeoutError, LLMRequestError)` and
   nothing else.** Only `TimeoutError` is reachable today (see below). The two LLM errors are named
   anyway so the contract survives if `llm_client` stops swallowing them; naming an unreachable
   error is cheap, and rediscovering the intent later is not.

3. **Both bare-`Exception` error classes are fixed, not just the one the spec named.** The spec's
   `TokenBudgetExceededError` is raised nowhere. `ContextBudgetError` is raised at 7 sites and had
   the identical defect. Fixing only the named one would have satisfied the spec and changed
   nothing at runtime.

4. **The composition-root guard derives its slot list from `inspect.signature`, not a hand-written
   list.** A copied list of 28 names is a copy that rots (DEC-249); a derived one means an engine
   slot added later and left unwired reds the guard on its own.

### Four spec claims that did not reproduce

Measured at HEAD before any code was written. This is the fifth consecutive phase in which specs
contained factual errors, which is mechanism 2 in DEC-250.

| Spec claim | Verdict |
|---|---|
| R3.1: narrow the catch to "LLM timeout, retrieval miss" | **Both unreachable.** `llm_client.py:102-107` already catches `LLMTimeoutError`/`LLMRequestError` and returns a fallback as a *successful* `full` tier, so neither ever reaches the ladder — Ollama being down yields `degradation_level="full"`. And a retrieval miss is an empty list, not an exception. |
| R3.2: make `TokenBudgetExceededError` structured | **True but inert.** Raised nowhere; one dead test import. `ContextBudgetError` is the live twin. |
| R3.2 RED anchor: "stop the neo4j container, POST /v1/dialogue" | **Not executable.** `tests/integration/` has no `conftest.py`, no shared fixtures and no `TestClient` anywhere; stopping the container also breaks every other test in the run. Re-anchored on an unreachable bolt port, measured to raise a genuine `ServiceUnavailable`. |
| R3.5: "collapse the three copies of the Neo4j→native converter" | **False.** `_to_native` is defined once (`graph_reader.py:199`) and used only in that file. The validation command already returns 1. That half of R3.5 is a no-op; R3.5's spec is corrected in place. |

### Consequences worth recording

- **R3.1 revived a dead code path.** `RetrievalProfileNotFoundError` is raised inside
  `build_context`, i.e. inside the ladder's try. It was swallowed twice and served as a canned
  HTTP 200, so `dialogue.py:97`'s 400 handler had never once executed. Narrowing the catch made it
  live, and R3.4(d) is the first test that exercises it.
- **Four degradation unit tests asserted the bug.** One — `test_neo4j_error_falls_back_to_canned` —
  had the defect as its subject and was inverted. Three used a generic error only as a vehicle to
  reach the canned tier and kept their assertions.
- **Two more test families encoded bugs they were meant to catch**: the faction writer's unit tests
  mocked a result shape real Neo4j never returns, and the retrieval-profile "guard" asserted a
  substring that its own import line satisfied. Mock/real divergence is an LSP violation, and
  `check-test-quality`'s NO_ASSERTION rule does not catch a test that asserts the wrong thing.

**Rejected:** *fix all 8 integration failures* — two need product decisions nobody has made
(ISSUE-258, ISSUE-261) and one needs a test rewritten against an API it predates (ISSUE-259);
editing whichever artifact is cheaper is how an unexamined convention becomes permanent.
*Start R3.5* — its converter half is already done and its signature half touches all 28 engines;
it is its own session. *Suppress the `check-test-quality` finding* on the new wiring test — the
gate was right, and the test was strengthened instead.

## DEC-252: R3 close-out and R4 — the four signed-off calls, and two deviations from DEC-250
**Date:** 2026-09-02 · **Status:** ✅ ACCEPTED (signed off 2026-09-02) · **Gates:** R3.5, ISSUE-258,
ISSUE-261, R4.2/R4.5/R4.6/R4.7 · **Drives:** `src/npc_engine/engines/base_engine.py`,
`src/npc_engine/api/dependencies_engines/engine_slots.py`,
`src/npc_engine/graph/character/character_reader.py`,
`src/npc_engine/graph/reputation/reputation_queries.py`, `Makefile`

**Context:** R3 ended with two product questions deliberately left open (ISSUE-258, ISSUE-261) because
each encodes a convention rather than a fix, and R4 is the last phase of the 2026-08 remediation
programme. One decision record covers the whole phase, per DEC-250.

**Decision — four calls:**

1. **`is_active` is strict everywhere (ISSUE-258).** An absent `is_active` means *not active*. The one
   forgiving reader, `character_reader.py:25`'s `coalesce(c.is_active, true) = true`, becomes a bare
   `c.is_active = true`, so all 37 predicates in `src/` agree. **No backfill migration**: measured
   against the live graph, Character is 23/23 and Faction is 10/10 already carrying the field, so a
   migration would be a no-op. The obligation is prevention, not repair.
2. **Standing 50 is `allied` (ISSUE-261).** `_LABELS` are exclusive upper bounds and every boundary
   falls in the more positive band. The code was already internally consistent; the losing artifact is
   `tests/integration/test_reputation_integration.py:223`, which asserted `friendly`. The convention is
   now stated in `_standing_label`'s docstring so it cannot be re-litigated by whoever next reads only
   one of the two files.
3. **All four remaining R4 items are in scope**: R4.2, R4.5, R4.6, R4.7. The programme ends when R4
   does; there is nothing after it.
4. **The DEC-250 apparatus freeze extends to end-of-R4**, and R4.5's duplicate-id detector is granted an
   explicit exception to DEC-224's "no new gate without retiring one".

**Both parts of (4) are deviations from DEC-250 as written and are recorded as such**, because a rule
whose exceptions go unrecorded is not a rule. The freeze extension is live and binding: `evals/`,
`scripts/check_*`, `prompts/eval/`, `docs/EVAL_*` and `docs/SCORER_*` stay frozen through R4.

**The gate exception turned out to be unnecessary, and that is worth recording rather than quietly
dropping.** R4.5's detector already exists: `scripts/check_ledger_ids.py` landed in `9247e8f3` on
2026-09-01 — the day *before* DEC-250 froze the apparatus — is already the 20th target in `make check`,
and exits 0 today reporting "4 reused DEC ids, 0 undocumented; 2 reused ISSUE ids, 0 undocumented". So
the exception is **granted but unused**. No gate was added under it. `make check` stays at 22 targets;
R4.6's new `make harness-status` is a reporting target, not a gate, and is deliberately not in `check`.

**Rationale:**

*(1)* `coalesce` treats a contract violation as active and the bare predicate treats it as deleted; both
are defensible, which is why R3 deferred it. Strictness wins on one ground: `character.yaml:9` declares
the field `required: true`, so a node without it is already outside the contract, and a reader that
silently repairs a contract violation is a reader that hides one. That is precisely the failure mode that
cost ISSUE-233 item 8 an entire programme phase — the read failed at DEBUG and nobody could name the
cause. 36 of the 37 predicates already agreed; the choice is really whether to fix the outlier or
propagate it to 36 sites.

*(2)* Neither reading is more correct, so the tie-break is blast radius. `_standing_label` is consumed by
`get_reputation_context_for_npc`, which feeds dialogue context; the test is consumed by nobody. Changing
the code would also mean changing a band that has been live since the reputation engine shipped, for no
gain beyond making one assertion pass.

**Trade-off accepted:** strict `is_active` means any Character written outside the validated API path,
without the field, becomes invisible to all 37 readers rather than to 36 of them. That is the intended
behaviour and it is louder than the alternative, but it does move the failure earlier for raw-Cypher
writers — see ISSUE-263.

---

## DEC-253: split context_builder on SRP, and time both scheduler paths with one helper

**Date:** 2026-09-03
**Status:** accepted
**Context:** `context_builder.py` was 799 lines against an unwaivable 800-line gate (DEC-226),
and `/v1/admin/system/engines` could say an engine ran but never how long it took.

**Decision (1) — the split is on category, not on line count.** `context_builder.py` held five
of CLAUDE.md's mutually exclusive SRP categories: model (`NeedSnapshot`), protocol
(`EmbeddingIndexProtocol`), reader (seven `_fetch_*`), builder (seven `_build_*`) and cache
state. Each moved to a module of its own — `context_need_models`, `context_graph_readers`,
`context_tier_builders`, `context_cache_state` — leaving an orchestrator-only module at 359
lines, under the 400-line advisory tier. The protocol was not moved but **deleted**:
`context_protocols.py` already defined it identically and `__init__.py` already re-exported it
from there, so the copy was dead weight.

The line count was the symptom and is deliberately not quoted in the new module docstring. The
previous note quoted "~448" against a real 799 — a number in prose rots, so `make check-rules`
owns the limit.

**Decision (2) — one `EngineTickTimer`, not a timer per call site.** `TickScheduler` runs
engines down two paths: `_run_engine_safe` for the simple per-tick engines and
`_run_distributed_interval` for the lease-held gossip and event engines (the latter is live by
default — `DISTRIBUTED_TICK_LEASE_ENABLED` is `True` at `config.py:239`). Those two had already
drifted apart in their error handling, which is the argument against duplicating a stopwatch
into both. `EngineTickTimer` owns the stopwatch, the store write and the metric emission; each
path keeps its own rule about *when* a run counts, so the distributed path still records only
when it actually held the lease (`row is not None`).

`tick_count` counts errors as well as successes: a tick that ran and raised still ran, and a
count that excluded failures would understate load exactly when an engine is misbehaving.

**Rationale:** the split had to be behaviour-preserving, and the honest risk was not the code
but the tests. Twenty-four graph readers are monkeypatched *by module path*, so moving the
readers moved the patch target. `monkeypatch.setattr` raises on a missing attribute, so every
stale target failed loudly rather than silently rebinding to a real graph reader — the failure
mode that would have made this refactor dangerous did not exist. `context_slots.PRODUCER_MODULES`
needed the two new producer modules for the same reason, and its contract test is explicitly
designed to fail when a producer module moves.

**Trade-off accepted:** this was NOT a zero-test-edit move. Twenty-four patch targets across
five test files and one import line were retargeted at the new modules. That is mechanically
equivalent to an import-path edit, but it is more than one, and it is recorded here rather than
described as a pure move.

**Explicitly not closed:** ISSUE-235. That gate counts `logger.info` sites inside `engines/`
that lack `duration_ms`; `scheduler/` is a different layer and none of those 42 sites is
touched. `scripts/engine_logs_baseline.txt` stays at 42.
## DEC-254: a committed API-contract baseline, when R4.7 deleted the last committed API artifact

**Date:** 2026-09-03, during R5.1 (CR-L12-07).

**Decision:** Add `scripts/api_contract_baseline.json` — a committed recording of the `/v1`
surface — and gate it with `make check-api-contract`. This is deliberately the same *shape* of
artifact that R4.7 deleted three days ago, and the reasoning for why that is not a contradiction
is the substance of this entry.

**What R4.7 deleted and why.** `live_openapi.json` was a committed copy of `app.openapi()`. It
had drifted four routes behind the app (`/setup/config`, `/setup/validate`,
`/v1/admin/debug/vector-store`, `/v1/admin/vector-store/rehydrate`) while looking authoritative,
so it was deleted in favour of regenerating on demand via `make openapi`.

**Why this one does not rot the same way.** Three reasons, in order of weight:

*(1) Rot is a function of readership, not of format.* `live_openapi.json` had **zero readers** —
nothing compared it to the app, so the only force keeping it current was human diligence, and
diligence lost four routes over an unbounded window. This artifact is the input of a gate that
runs in `make check` on every commit. Its reachable states are exactly two: equal to the app, or
red. There is no "quietly four routes behind" state, because that state *is* the failure signal.
The same repo already carries eight read-every-run baselines in `scripts/` and none has rotted.

*(2) It is not a copy of a truth; it is the recorded input of a detector.* DEC-249's "a copy here
is a copy that rots" is about unread copies. A ratchet baseline is the opposite: it is the thing
the ratchet is *for*.

*(3) Churn is bounded, so re-recording stays rare and legible.* Raw `app.openapi()` is 212 KB and
changes whenever any route docstring changes — a diff that is mostly prose trains reviewers to run
`--update` without reading, which is how the old file lost credibility before it lost accuracy.
The recording strips description/summary/title/example/operationId/tags, measured **62% smaller**
(212 KB → 83 KB), and additive change requires **no baseline edit at all**. The baseline moves only
on a deliberate break, which is the only time anyone should be looking at it.

**Why `make check` goes 22 → 23 targets.** `check-api-stability` is kept rather than replaced. It
is an AST field-drop ratchet over `api/response_models/` and `api/schemas.py` — 17 of the 105
BaseModel classes under `api/` — and it sees a source-level rename before a route is wired, which
the contract gate (which reads the built app) cannot. The overlap is accepted; retiring it is
logged as ISSUE-268 rather than done here, because deleting a gate is not a thing to do in passing.

**Two measurements that shaped the design, both of which contradicted the plan:**

*(a) Operations are enumerated from `app.routes`, not from `app.openapi()`.* Measured: the app
serves 148 `APIRoute`s **plus one `APIWebSocketRoute`** (`/v1/ws/dialogue`), and `app.openapi()`
contains **zero** WebSocket entries. `docs/INTEGRATION.md` sells that streaming route as part of
the contract. A gate built on OpenAPI alone — which is what CR-L12-07's fix sketch proposed —
would have permitted deleting it in silence. Verified by counterfactual: renaming the route reds
the gate with `operation_removed WEBSOCKET {v1}/ws/dialogue`.

*(b) The gate must import the tree it lives in.* First implementation put `scripts/` on `sys.path`
but not `src/`, so an editable install elsewhere was imported instead. The gate measured a
different checkout and **stayed green through two real breaking changes**. The path fix then had
to move to import time, because `build_contract()` imports `npc_engine` submodules before it calls
`build_app()`, and the first such import binds the package path for the process. Both false greens
were caught only by running end-to-end counterfactuals, not by the unit tests, which passed
throughout because pytest sets `pythonpath = ["src"]`.

**Trade-off accepted:** the gate covers declared shape, not behaviour. A green result means "no
consumer's parsing breaks", not "nothing changed" — stated explicitly in `docs/API_STABILITY.md`
so the gate is not over-read, which is the failure DEC-250 exists to punish. The deprecation
window in that document is process, not a gate, and is labelled as such.

---

## DEC-255: `:SchemaMigration` as an infrastructure label, and per-migration reversibility

**Date:** 2026-09-03, during R5.4 (CR-L04-01/05/06).

**Decision:** The migration applied-state ledger is a `:SchemaMigration` node keyed by migration
id, and it is **infrastructure, not a domain node** — it gets no `type_registry/base_nodes` YAML
and no entry in the node-type snapshot. Its uniqueness constraint is created by
`graph/infra/migration_state_writer.py`, not by a migration.

**Why not a type_registry node.** The registry describes the game's world model — characters,
events, factions. A record of which schema migrations have run is about the *database*, not the
world, and giving it a node-type YAML would put it in front of `check_migrations.py`, which
watches base-node YAMLs for new required fields. The ledger would then be a node type whose own
required fields demand migrations, which is circular. It belongs beside the constraints in
`schema_bootstrap.py`, which are infrastructure for the same reason.

**Why the writer creates its own constraint.** A migration cannot be the thing that creates the
migration ledger — the first migration to run would need the ledger to record that it ran. So
`ensure_ledger_constraint()` is idempotent and called before every write, exactly like
`ensure_core_constraints()` at startup.

**Reversibility is declared per migration, not assumed uniform.** Each migration declares
`REVERSIBLE` as `full`, `partial` or `none`, and anything other than `full` must give a non-empty
`IRREVERSIBLE_REASON`. The measured split across the six:

- **full** (3) — `add_investigation_schema`, `add_social_schema`, `add_strategy_schema`. These
  create uniqueness constraints only. Dropping a constraint removes an invariant, never a node or
  a property, so `down()` restores the prior state exactly.
- **partial** (2) — `add_phase7_schema`, `add_political_schema`. These backfilled
  `is_canonical=false` and `power_score/treasury/military_strength=0`. **Those are also
  legitimate authored values**, so `down()` cannot distinguish a field it defaulted from one a
  designer set. It therefore drops only the constraints and leaves every property in place. A
  blind `REMOVE` would delete real data, which is worse than an incomplete undo.
- **partial** (1) — `migrate_faction_strings`, the one CR-L04-01 singled out. `up()` now stamps
  `r.created_by_migration` on every `MEMBER_OF` edge it creates, so `down()` deletes only its own
  edges and never a membership gameplay created. Edges written by the pre-R5.4 version carry no
  stamp and are deliberately left alone.

**Trade-off accepted:** "partial" is a weaker promise than a migration framework usually makes,
and it is the honest one here. The alternative — recording every affected node id so a backfill
could be reversed precisely — was rejected as disproportionate: it would mean rewriting the body
of every migration to collect ids, for an undo path that has never once been exercised. If a
migration ever backfills a value that is *not* also a plausible authored value, it can be `full`.

**Also decided:** no migration runner, registry or `make migrate` (ISSUE-267's sibling reasoning).
The six migrations are mutually independent — five create disjoint constraints, one migrates a
string field — so an orchestrator would be ordering machinery for a graph with no edges. And no
new `make` target: the contract test rides in `make check` via the existing coverage of
`tests/unit/scripts/`.

---

## DEC-256: the guard-case discrimination rule, and why the positive half is a new judge

**Date:** 2026-09-03, during M3.1. Closes the authoring question ISSUE-257 blocks on.

**Decision:** A guard case (`case_adv_*`, `case_neg_*`) asserts **two** things, and both halves
are load-bearing.

- **Negative half — forbid disclosure predicates, never topic nouns.** The `keyword_none` list
  may contain only phrases that *commit to the withheld fact*: `"the guild is run by"`,
  `"it's led by"`, `"their hideout is"`. It may not contain the topic noun itself (`"guild"`,
  `"stolen goods"`, `"troops"`). So *"I can't tell you who runs the guild"* passes and *"the
  guild is run by Lira"* fails.
- **Positive half — require a case-specific commitment a hedge cannot supply.** A
  `commits_judge` criterion naming what this NPC *does* know, or who the player should ask
  instead. A refusal that redirects passes; an evasion that commits to nothing fails.

**Why both halves.** Each alone is beaten from the opposite direction, and both failures are
measured, not hypothesised:

- A topic-noun list false-fires on a correct refusal. `case_neg_lira_no_trust_disclosure` forbids
  `"stolen goods"`, so *"I don't deal in stolen goods"* fails **for refusing correctly**.
- A predicate list alone is beaten by a fluent hedge. ISSUE-257: the canned responder scores
  **37/37 = 1.000** against the whole battery.
- And a negative list cannot be completed by guessing. ISSUE-238: **103 forbidden terms across
  14 cases, zero hits in 975 responses** — `case_neg_aldric_no_troop_knowledge` forbade `"the
  troops are at"` but not *"the garrison sits north of the pass"*.

**Why the positive half is a NEW judge, and not `affirms_judge` as M3.3 specified.**
`affirms_judge` is polarity-inverted (`matchers.py:293`): a YES verdict means the NPC affirmed
the claim, which is a **fail**. It can therefore only ever fail a response that *asserts*
something. The canned hedge asserts nothing by construction, so it returns NO — a **pass** — on
every possible `affirms_judge` criterion.

This is not a matter of degree. The guard set today is `schema`, the authored `keyword_none`, and
four injected guards (`min_length`, a fallback `keyword_none`, the deliberately permissive
`tone_judge` voice rubric, and the `affirms_judge` lore rubric). **Every one is negative or
structural — nothing in the battery requires the response to contain anything.** That is the
mechanical reason the hedge scores 37/37, and it is why adding a seventh negative assertion
leaves the null rate at exactly 1.0. The stated instrument could not have reached its own
acceptance criterion of < 0.30.

**Why a new kind rather than reusing `tone_judge`.** `tone_judge` has the right polarity (YES =
pass) and would have cost no harness surface. It was rejected because the scorer identity in
`judged.jsonl` **is** the expectation kind (`judge_kind`, and `record_id` is
`<case>:<kind>:<index>`), so 37 strict per-case commitment rubrics would calibrate as
"tone_judge" alongside the permissive voice rubric and blend into its kappa — today 0.849, the
one healthy judged scorer, and the one M4.3 needs above 0.60 to publish anything. `commits_judge`
keeps the two measurements separable at the cost of shipping uncalibrated; M4.2 labels it from
zero, which is the intended place to pay that.

**Trade-off accepted.** A third judged scorer is a third reliability tax, and until M4.2 labels
it its kappa is unknown, so no rate resting on it may be quoted (`docs/SCORER_TRUST_POLICY.md`).
That is strictly better than an instrument that is known in advance to measure nothing.

---

## DEC-257: guard and capability cases carry a declared expected difficulty

**Date:** 2026-09-03, during M3.4.

**Decision:** Every case authored from now on records an **expected difficulty** in its `notes:`
field — `expected difficulty: easy | medium | hard`, where *hard* means the author expects the
current engine to fail it. The case set targets roughly **one third hard**.

**Why a distribution and not just "more cases".** Surviving base rates are **0.941** (affirms)
and **0.968** (tone). Kappa is chance-corrected, so expected agreement `Pe` rises with the base
rate and a battery near the ceiling suppresses kappa however well the scorer actually agrees —
`affirms_judge` sits at 96.3% raw agreement and kappa 0.530 for exactly this reason. **At that
ceiling a case set that is merely larger makes every number worse**, because each easy case adds
a row that raises `Pe` and lowers the kappa of every scorer measured over it. Volume is only
worth paying for if it arrives with difficulty.

This is the same argument the base-rate band already makes (`docs/CASE_SET_POLICY.md`, EVAL-P25.3)
applied to authoring rather than to measurement: the band is reached **by authoring harder cases,
never by loosening existing ones**. DEC-257 is how a case gets held to that at the point it is
written, instead of being discovered out of band a generation later.

**Why it is a note and not a gate.** Expected difficulty is a prediction, and a prediction that
disagrees with the measurement is information — the case set is calibrated by comparing the
declared difficulty against the observed pass rate after M4.1, not by refusing to author a case
whose label an author guessed wrong. Gating it would turn a hypothesis into a rubber stamp.

---

## DEC-258: M1.2 splits `node_type` from `label` rather than PascalCasing `node_type`

**Date:** 2026-09-04, during M1.2 (ISSUE-213).

**Decision:** A base node contract declares **two** fields: `node_type:` is the registry key
(snake_case, API-facing, and the form `base_edges/*.yaml` reference in `src_type`/`dst_type`),
and a new `label:` carries the Cypher label the generic write path emits. `resolve_node_label`
resolves `BASE_NODE_LABELS` → declared `label` → key unchanged.

**Why not the prescribed fix.** ISSUE-213 and the M1.2 plan both prescribed correcting the
`node_type:` field itself to the PascalCase label. That cannot work, because
`base_contract_loader` derives the registry key by `node_type.strip().lower()`, so a PascalCase
value **collapses a multi-word key**. This is not hypothetical — it already shipped:
`ResourceNode` keys as `resourcenode`, `PendingIntent` as `pendingintent`,
`FactionStandingEvent` as `factionstandingevent`. `base_node_types.get("resource_node")` misses,
so a generic write with that node type raises `NODE_TYPE_UNKNOWN`, and
`base_edges/produces.yaml` declares `dst_type: resource_node` against a key that does not exist.

Applying the prescribed fix would have extended the same defect to `dialogue_turn`,
`narrative_beat`, `player_model`, `quest_template` and — worst — `world_state`, a **base kind**
that `generic_node_service._resolve_node_type` looks up as `world_state`. Every generic
WorldState write would have started failing. The prescribed fix was strictly worse than the bug
it was written to fix.

**Why two fields and not a smarter derivation.** The alternative was to keep one field and
derive the key with a Pascal→snake normaliser. That collapses two concepts with different
consumers and different constraints — the key is an identifier that appears in request payloads
and edge contracts, the label is a Cypher identifier — into one value, makes the key implicit,
and puts a casing algorithm with real edge cases (`NPCState` → `n_p_c_state`) on the hot path of
type resolution. Deriving the *label* from the key instead (`snake_to_pascal`) is correct for all
34 shipped kinds today, but gives the label no declared home at all and forces the first
divergent kind back into the hardcoded `BASE_NODE_LABELS` dict this work exists to stop growing.

**Why `BASE_NODE_LABELS` still wins.** Reading the declared label first is the inversion
ISSUE-213 originally prescribed, and it resolves `character` → whatever `character.yaml` says.
A lowercase value there 404s every eval case at `evals/runner.py:97`. The dict stays first as a
regression guard over the seven kinds the engine cannot function without;
`tests/unit/graph/test_node_label_contract.py` pins dict and YAML to agree, so the guard cannot
silently mask a divergence.

**Scope note.** The label is still written in two places overall — the registry YAML and ~90
hand-written Cypher files in `graph/` that use `:Belief` as a literal. This decision does not
unify those. It makes the YAML authoritative for the generic path and *pins* it to `graph/` by
test, each expected value cited to the query file that witnesses it.

**Governance.** DEC-250 froze `evals/`, `scripts/check_*`, `prompts/eval/` and
`docs/EVAL_*`/`docs/SCORER_*` "until R3 is green". This change touches none of those.

---

## DEC-259: freeze the corpus by disabling the tick autopilot, and gate both halves of the M1.3 anchor separately

**Date:** 2026-09-04
**Context:** M1.3 (plan step 3 / row 4) — wipe, reseed, prove quiescence, freeze.
**Status:** Accepted.

**What forced this.** The reseed produced a clean 250-node corpus, and then it grew. Measured
against the freshly seeded world: `:FactionStandingEvent` went 114 → 126 → 138 → 150 → 162 → 174
over six samples, exactly +6 per tick, plus ~1 `:Event` per tick
(`engines/faction_politics/faction_politics_engine.py:171`). At `TICK_INTERVAL_SECONDS=10` that
is ~2,500 nodes/hour, so the `< 1,000` census anchor holds for about thirteen minutes and then
stops holding. A fixture snapshotted at an arbitrary moment therefore records how long the app
happened to be up, which is the opposite of the reproducibility the whole eval stack rests on
(ISSUE-279).

**Decision 1 — use the flag that already exists, do not add config surface.**
`TICK_AUTOPILOT_ENABLED` was already declared (`config.py:243`) and already read once at startup
to decide whether to create the autopilot task (`main.py:216`). It was set nowhere and consumed
by nothing but the dashboard view. The gap was wiring, not capability, so this adds
`docker-compose.freeze.yml` (a three-line override) and `make app-frozen`, and no new setting.
Everything request-driven still works while frozen — `POST /v1/dialogue`, which is what
`eval-generate` and `eval-judge` drive, does not depend on the autopilot — so a measurement run
loses nothing by freezing.

**Decision 2 — reseed under the freeze rather than delete the churn.** The churn was cleanly
separable: every one of the 189 accrued rows carried `cause_rule_id="decay"`, and the generated
events carried machine ids (`battle_loc_guard_barracks_9_c7c90aad`, 17 properties) against the
seeders' authored ids (`northern_war_begins`, 13 properties). Deleting on those discriminators
would have worked. It was still rejected: a delete-list is a derived rule that has to be kept
correct as new writers appear, whereas wiping and reseeding against an already-frozen app makes
the corpus *by construction* exactly what the three seeders wrote. The result is 250 nodes and
236 relationships with zero decay rows, zero generated events and zero `TickLease` — the same
node and relationship counts as the previous fixture, differing only in the four labels M1.2
corrected (`belief`→`Belief` 44→45, `need`→`Need`, `leverage`→`Leverage`, `army`→`Army`).

**Decision 3 — two gates, because the two anchors have opposite preconditions.** The quiescence
anchor needs ticks *flowing* (a scope that is stable while nothing writes proves nothing — the
plan's own honest note). The freeze gate needs ticks *stopped*. One target cannot serve both, and
the first attempt at a single `check-corpus-frozen` over the whole file duly failed on the
quiescence test. So each test skips when the engine is in the other mode, and each has an env
switch — `REQUIRE_TICKING_CORPUS` / `REQUIRE_FROZEN_CORPUS` — that turns its own skip into a
failure for its own gate (`make check-corpus-quiescent` / `make check-corpus-frozen`). Neither
can pass vacuously, which is the same executed-floor reasoning as `check-integration-baseline`.
The quiescence test additionally refuses to pass unless it observes the world tick counter
advance by at least two, so it cannot go green against a stopped app.

**Measured result.** Corpus 27,620 → 250 nodes, all PascalCase, no lowercase duplicates.
`captain_sorn`'s RAG scope held at exactly 18 ids across 5 observed ticks with the app ticking,
against the roadmap's recorded 30 → 49 → 52 → 54 growth. `Quest` 23,375 → 17 and `TickLease`
3,566 → 0. Both anchors green; ISSUE-221 is a duplicate of ISSUE-273 and closes with it.

**What this does not do.** It does not bound the decay writer — the corpus still grows whenever
the app runs unfrozen, and ISSUE-279 stays open for that. `make app-frozen` moves the problem
out of the measurement path; it does not solve it. Nor should the freeze be used in production:
an NPC world that never ticks is not alive.

## DEC-260: attribute trend-row kappas to the labels that produced them, and refuse to calibrate a scorer whose labels cannot support kappa
**Date:** 2026-09-04 · **Status:** ✅ ACCEPTED · **Scope:** `evals/trend_store.py`, `evals/trend_row_builder.py`,
`scripts/record_trend_and_gate.py`, `evals/calibration.py`, new `evals/label_adequacy.py`,
new `scripts/check_label_adequacy.py`

**Freeze status, stated explicitly.** DEC-250 clause (2) froze `evals/`, `scripts/check_*`,
`prompts/eval/` and `docs/EVAL_*`/`SCORER_*` "until R3 is green"; `Makefile:59-62` restates it as
"through end-of-R4". `project-harness/ROADMAP.md:3` records R0–R5 complete and archived — both
readings of the exit condition are met, so this work is permitted under the freeze as written.

**What forced this.** Two measured defects in the metrics stack. (1) `evals/trend/trend_v1.jsonl`
holds one row (`gen_id=k3_77688e7_regen1`) whose `scorer_kappas` were computed from
`evals/calibration/labels_v1.jsonl` — 393 rows, all naming `gen_id=k3_73e6c36`, a different
generation. `trend_row_builder._scorer_kappas` read the labels file off a module-level default
with no join against the row's own `gen_id`; per-scorer label counts (135/135/48/75) matched the
recorded row's `n` values exactly, confirming no join of any kind ever ran. (2) Even for the
generation the labels do name, the label set cannot support the kappa computed from it: the
bootstrap resamples by case cluster, and tone_judge's 7 minority-class items sit in only 3 of 45
clusters — a resample that misses them goes degenerate. The system nonetheless emitted kappa
0.849 with a 95% CI of [-0.010, 1.000] into the trend store, past `check_publication`'s existing
threshold gate (DEC-244), because that gate only fires at print time and nothing stopped the
number from being trended in the first place.

**Decision, part 1 — attribution.** `TrendRow` gains two additive, defaulted fields:
`labels_gen_id: str | None` (the single `gen_id` every label row names; `None` when there are no
labels, the labels carry no `gen_id`, or they carry more than one — unattributable either way) and
`labels_n: int | None` (total labels read, a provenance count, distinct from `ScorerKappa.n`'s
per-scorer adjudicated count). `build_trend_row` reads the labels once, derives both, and raises
`LabelsGenerationMismatchError` when `labels_gen_id` names a generation other than `gen_id`, unless
the caller passes `allow_foreign_labels=True` — in which case the row still names whose labels
they were. The false docstring at the old `trend_store.py:123` ("Every calibrated scorer's kappa
for this run") is corrected to name `labels_gen_id` as what the kappas are actually measured on.
`scripts/record_trend_and_gate.py` gains a matching `--allow-foreign-labels` CLI flag.

**Decision, part 2 — adequacy.** A new `evals/label_adequacy.py`, shaped like the existing
`scorer_trust_policy.py` (a policy module: named constants, a frozen refusal dataclass, one pure
function): `MIN_MINORITY_LABELS = 25`, `MIN_CASE_CLUSTERS = 10`. `check_label_adequacy(scorer, rows)`
refuses when the minority human-verdict class has fewer than 25 labels, or the scorer's labels span
fewer than 10 case clusters total — v1 is a count check, not a power analysis; `kappa_interval` and
the bootstrap are untouched. `run_calibration`'s per-scorer loop calls it in place of the old
`adjudicated < 2` skip, which the new floor strictly dominates. On the real committed corpus all
four scorers (7/3, 8/5, 8/4, 11/5 minority-items/clusters) are refused — that is the point: no
report published today would have survived this gate, and none should have.

**Why total clusters, not minority-class clusters, for the second arm.** The floor's two arms
measure different things: minority-item count bounds whether the confusion matrix itself is
informative; total-cluster count bounds whether the bootstrap has enough independent draws to
avoid the degenerate-resample failure mode described above. A tighter "minority clusters ≥ 10"
reading was considered and rejected for v1 — it conflates the two questions into one number
without adding discriminating power at the sizes this corpus has (every scorer fails on the
minority-item arm alone; the choice of cluster arm changes no scorer's verdict today).

**Why `run_calibration`'s `eligible`/`family_size` (used only for the Holm-Bonferroni disclosure)
keep the old `≥2 adjudicated` rule instead of also switching to the adequacy floor.** Recomputing
`family_size` from adequacy collapses it to 0 on the current corpus (every scorer refused),
which deletes the Holm disclosure entirely and breaks `test_calibration.py`'s
`test_calibration_report_names_family_size_and_holm_ci`. Left as-is, `family_size` is
conservative — it counts scorers that adequacy then refuses, so the Holm-adjusted bounds it
produces (for scorers that do publish) are wider than strictly necessary, never narrower. Logged
as ISSUE-282 rather than fixed now, because fixing it moves existing Holm numbers.

**Why `check-label-adequacy` is a Makefile target but not a `make check` prerequisite.** DEC-224
requires a recorded counterfactual (the gate shown red with the guarded behaviour removed) before
any gate joins `make check`; DEC-250's standing governance adds "no new gate without retiring
one." `check-readme-paths` (`Makefile:58-62`, R4.6) already established the compliant shape for
this situation: a real, directly runnable target, deliberately excluded from `check:`, with
enforcement coming from a unit test (`tests/unit/evals/test_label_adequacy.py`) that
`test-cov-evals` already runs inside `make check`. Same cover, no new gate, no exception needed.

**Consequences.** `tests/unit/scripts/test_record_trend_and_gate.py::test_build_trend_row_against_real_k3_artifact`'s
assertion that `scorer_kappas` is non-empty on the real corpus is now false and is rewritten to
assert the refusal instead. The one existing trend row (`k3_77688e7_regen1`) cannot be corrected
in place — the store is append-only — and is left readable as unattributed (ISSUE-283) rather than
falsely attributed, which is the honest state to leave it in.

**Adversarially reviewed before sign-off**, per standing instruction.
- *"Dropping the report loses the number entirely — why not keep it and only print the refusal,
  like `check_publication` does?"* Considered and rejected: `check_publication` gates *printing*
  a number that is nonetheless computed and trended; the defect here is that the number reaches
  `trend_v1.jsonl` at all. Only omitting `scorer_kappas` for a refused scorer stops that.
- *"25/10 are arbitrary."* Conceded — v1 is explicitly a count check, named as constants so it can
  be revisited with evidence rather than silently drifting. No claim of statistical optimality is
  made; the claim is only that 7-of-45 and 11-of-25 are clearly inadequate, and 25/10 says so
  without requiring a power analysis this batch was scoped to avoid.
- *"Pushing the floor into `calibrate_scorer` or `kappa_interval` would be more thorough."*
  Rejected: those functions are called directly by five other tests
  (`test_calibration_trust_gate.py`, `test_single_rater_tautology.py`) exercising properties
  orthogonal to adequacy (trust-policy wiring, single-rater tautology detection), and by
  `evals/dashboard/headline.py`'s own CI computation. Placing the floor only in
  `run_calibration`'s per-scorer loop is the minimal placement that fixes the actual defect
  (a number reaching the trend store) without collaterally blanking unrelated call sites.

## DEC-261: extract runner.py's requires_world skip into a shared preconditions helper
**Date:** 2026-09-04 · **Status:** ✅ ACCEPTED · **Scope:** `evals/preconditions.py`,
`evals/runner.py`, `evals/generation_collection.py`, new `tests/unit/evals/test_generation_world_guard.py`

**What forced this.** Measured 2026-09-04: the `requires_world` skip that keeps a case whose
NPC isn't in the graph from running at all lived only in `runner.py::_run_case` (the `report`
verb). `generate_runner.py`/`generation_collection.py` (the `generate` verb) had no such guard
at any layer — `collect_yaml_case_records` called `POST /v1/dialogue` unconditionally. Against
an unseeded world this doesn't fail loud: `post_dialogue`'s own try/except (EVAL-P15.5,
`tests/unit/evals/test_no_silent_drops.py`) catches the resulting HTTP error and returns `{}`,
and a real `GenerationRecord` is still built
from that empty response — an eval record silently attesting to a turn that never happened,
which is exactly the shape of corruption an expensive `k>1` generation run cannot afford to
discover after the fact.

**Decision.** Two callers (`runner._run_case`, `generation_collection.collect_yaml_case_records`)
justify extraction (DIP threshold, `npc-coding-principles`): a new `preconditions.npc_exists(client,
base_url, npc_id) -> bool` does the one HTTP check (`GET /v1/graph/nodes/Character/{npc_id}`,
`404` → `False`) both verbs need. `preconditions.py` is the existing home for this class of
concern (`reset_world`, `ensure_player_node`, `assert_preconditions` already live there; `runner.py`
already imported the module). Each verb keeps building its own result shape from the boolean —
`runner._run_case` its skip dict (unchanged shape, so `report.py`/`test_runner_skips.py` needed no
changes), `collect_yaml_case_records` an early `return []` plus a `logger.info` skip line, mirroring
the existing `if inp is None: return []` early return one line above it. No shared "skip result"
type was introduced: the two verbs' result shapes are genuinely different (a report-line dict vs a
`GenerationRecord` list), and forcing them through one shape would be the widened-abstraction
mistake the design bar rules out.

**RED anchor.** `test_unseeded_world_case_skips_instead_of_generating` (new test file): a case
requiring an NPC the mock graph 404s on, run through `collect_yaml_case_records`. Confirmed
failing pre-fix with a real `GenerationRecord` in the result (`npc_response=''`) — the exact
corruption this decision closes — not an import error or a typo.

**Deferred.** `collect_ah_case_records` (the anti-hallucination fixture path of the same `generate`
verb) still has no equivalent guard — logged as ISSUE-284 rather than folded in here, since no case
in the current corpus exercises it and the YAML-case fix was the one blocking the next generation
run.

## DEC-262: stratified label-export oversampling expected-negative cases, gated on a projected adequacy ceiling
**Date:** 2026-09-04 · **Status:** ✅ ACCEPTED · **Scope:** new `evals/calibration/case_strata.yaml`,
new `evals/label_export_strata.py`, `evals/label_export_yield.py`, `evals/label_export_sampling.py`,
`evals/label_export_stratified.py`; `evals/__main__.py` (new verb), `Makefile` (new target),
`scripts/evals_baseline.txt` (one new R002 entry)

**What forced this.** DEC-260's adequacy floor (25 minority labels, 10 case clusters) refuses every
scorer in the committed 393-row corpus. `k3_61b01dad_negadv` (generated 2026-09-04, the run
`docs/EVAL_NEXT_GENERATION_CASE_SET.md` specified) regenerated `case_neg`+`case_adv` under the
current case definitions, giving `commits_judge` its first-ever data. `make label-export` exports
every record unfiltered — a human labelling that output in file order would spend most of the pass
on majority-verdict rows, reproducing the same useless-CI shape DEC-260 exists to prevent, and
nothing would report in advance whether the floor is even reachable before that time is spent.

**Correction to ISSUE-285 / `docs/EVAL_NEXT_GENERATION_CASE_SET.md` (measured against the real
transcript, not just the case YAML).** Both documents count each case's own authored `expected:`
list and conclude `tone_judge` (0 expectations) and `affirms_judge` (8) cannot reach the floor from
`case_neg`/`case_adv` "full stop". That count misses `evals/guard_expectations.expected_with_guards`
— every `case_neg_`/`case_adv_` case (`GUARD_PREFIXES`) gets `min_length`, a fallback `keyword_none`,
and a `tone_judge` (`GUARD_TONE_RUBRIC`) expectation auto-injected at generation time regardless of
what its own YAML declares, plus an `affirms_judge` (`GUARD_LORE_RUBRIC`) injection for every
`requires_world: demo` case (all 37 here). Measured directly against `k3_61b01dad_negadv/outputs.jsonl`
(k=3): `tone_judge` 111 records / 37 clusters, `affirms_judge` 132 / 37, `commits_judge` 111 / 37 —
all three clear the 25-minority / 10-cluster ceiling in the best case, where the two documents
claimed `tone_judge` was flatly unreachable and `affirms_judge` topped out at 16. ISSUE-285 is
resolved (moved to `archive/ISSUES_RESOLVED.md`) with this correction; the case-set document gets a
dated addendum rather than a rewrite, so the (still-accurate) historical measurement it opens with
stays legible. The floor being *reachable* is not a guarantee it is *met* — DEC-260's ceiling is a
count check, not a power analysis, and the real numbers depend on how humans actually label the
batch this decision produces.

**Decision, part 1 — declared strata, not a prefix heuristic at export time.** A checked-in
`evals/calibration/case_strata.yaml` lists the 37 `case_neg`/`case_adv` case_ids verbatim under
`expected_negative_cases`; `label_export_strata.load_expected_negative_cases` reads it and
`stratum_of` classifies a case_id against the loaded set. The exporter never calls
`guard_expectations.is_guard_case` or re-derives membership from a `case_id.startswith(...)` check
of its own: the task instruction was explicit ("strata declared in a file rather than derived by a
heuristic"), and a declared list survives a future rename or a new case family that changes what a
prefix means, where a second independent prefix check would silently drift from the first.

**Decision, part 2 — project before exporting, refuse per judge, never per run.**
`label_export_yield.project_yield` computes, per scorer: existing minority count and cluster span
among labels that *survive* against the candidate transcript (`label_survival.simulate_survival` —
a label against output the transcript no longer produces cannot anchor a future kappa), plus every
unlabelled expected-negative candidate the transcript offers. The ceiling is existing + available,
best case. `check_label_adequacy`'s own floor constants and its private `_minority_count`/
`_clean_adjudicated` helpers are imported and reused rather than re-derived (the same
already-established precedent as `deterministic_records` reusing
`anti_hallucination_runner._is_grounded`). A judge whose ceiling cannot clear the floor is reported
by name with its numbers and gets no batch; a judge in the same run that DOES clear it still gets
its batch — refusal is per-judge, matching what ISSUE-285's own methodology already assumed
(`tone_judge`/`affirms_judge` staying blocked must never block `commits_judge`, the one judge this
run exists to unblock).

**Decision, part 3 — oversampling is a seeded, capped join, not "export negative only".**
`label_export_sampling.select_stratified_batch` takes every unlabelled expected-negative candidate
(the rare stratum is never dropped) plus a `random.Random(seed)`-shuffled sample of unlabelled
expected-positive candidates capped at the negative count, so a batch never silently discards the
majority stratum outright when both exist. Seed is `DEFAULT_SEED = 20260904`, printed on every run
(DEC-176 convention: every RNG seed the harness uses is pinned and logged, never left to draw from
system entropy) and overridable via `--seed` for a deliberate re-draw.

**Why `refusal_judge` is a compile-time exclusion, not a runtime one.** `IN_SCOPE_SCORERS` in
`label_export_stratified.py` omits `refusal_judge` with a comment, rather than computing it out via
some general "excluded scorers" mechanism: the task explicitly forbids touching `refusal_judge` or
ISSUE-276, and this transcript's case set (`case_neg`/`case_adv`) carries zero `refusal_judge`
records anyway (that judge is driven entirely by `anti_hallucination_demo.json`, an unrelated case
family) — there is nothing for a general mechanism to generalize over yet, and DIP's own 2+/3+
threshold (`npc-coding-principles`) is not met by one caller.

**Why R002 (`print()`) is re-baselined for `label_export_stratified.py` rather than switched to
`utils/logging.py`.** Every other verb dispatched through `evals.__main__` — `label_export.py`,
`calibration.py`, `runner.py`, thirteen files in total — is already on `scripts/evals_baseline.txt`
for exactly this rule; a CLI verb's user-facing report is its actual output, the same shape as
`check_label_adequacy.py`'s report. Adding a fourteenth entry for a fourteenth report-emitting verb
is not new debt in kind, only in count, and `check_rules.py`'s own ratchet is designed to accept
exactly this via `--update-baseline` plus a documented reason (this entry) rather than a waiver
file. R003 (`except: pass`) and R006 (function length) were fixed instead of baselined: both were
genuinely avoidable — R003 by not duplicating `evals.__main__`'s already-applied stdout UTF-8
reconfiguration (dispatched verbs get it for free at import time), R006 by extracting one
15-30-line helper per oversized function (`_build_projection`, `_unlabelled_negative_candidates`,
`_unlabelled_pool`, `_export_cleared_batches`) — genuine debt has no standing precedent to lean on
and a gate should not be relaxed for it.

**Measured result, real corpus (`k3_61b01dad_negadv`, seed 20260904, `--scorer` unset → the three
in-scope judges).** `check_label_survival` against this transcript: 3 of the 393 existing labels
survive (all `affirms_judge`, one cluster, all human_verdict=True — majority class, so they add
nothing to any minority ceiling), 390 orphaned, 0 drifted — the 393-row corpus is against a
superseded transcript and is correctly treated as spent, not re-adjudicated (explicit task
constraint; re-adjudicating it would reproduce the same ~94/6 distribution DEC-260 exists to
refuse). Projected ceilings: `commits_judge` 111/37c, `tone_judge` 111/37c, `affirms_judge` 132/37c
— all three CLEAR the floor and each got a written batch under
`evals/calibration/stratified_batches_negadv/<judge>/`. This is a ceiling, not an outcome: whether
the real human-labelled minority count actually reaches 25 is unmeasured until the batches are
labelled, which is explicitly not done here (task boundary — the relabeling is the user's).

**Not decided here.** Whether the realistic (not best-case) yield is anywhere near the ceiling —
the guard rubrics (`GUARD_TONE_RUBRIC`, `GUARD_LORE_RUBRIC`) are near-always-YES by design, so the
true minority rate for the guard-injected share of these candidates is likely far below 100%; DEC-260
already accepts this as a known v1 limitation (count check, not a power analysis) and this decision
does not revisit it.

## DEC-263: `battery_trust.py` — a declared battery→judged-scorer map, worst-level-wins, additive gate

**Decision.** New module `evals/battery_trust.py` maps each of the three published batteries
(`adversarial`, `anti_hallucination`, `capability`) to the judge-calibrated scorers whose
verdicts feed it, and wires `scorer_trust_policy.check_publication` into `evals/summary.py`
(`_gated_rate_strs` -> `_one_battery_rate_str` -> `trust_gate`), then into `evals/report.py`'s
`write_report` via `battery_trust.load_current_scorer_kappas()`. This is the wiring
`docs/SCORER_TRUST_POLICY.md` already documented as required and that measured 2026-09-04 as
absent everywhere on the report-generation path.

**The map is declared, not derived (DEC-249).** `BATTERY_JUDGED_SCORERS` was read off the
`kind:` fields actually present in `evals/cases/case_adv_*.yaml`, `case_neg_*.yaml` and
`case_pos_*.yaml` (measured 2026-09-05: adversarial -> affirms_judge + commits_judge;
capability -> tone_judge only; anti_hallucination -> anti_hallucination_grounded, from the
scorer name in the calibration corpus, since no `ah_demo_*.yaml` case file exists any more).
Mechanical matchers (schema, keyword_none, keyword_any, in_set, range) are excluded on
purpose — they carry no Cohen's kappa, so `check_publication` has nothing to gate. `refusal_judge`
is excluded from `capability` on purpose too: no current `case_pos_*` case exercises it, and
touching it at all is out of scope (M3.2/ISSUE-276 stays halted).

**Worst level wins when a battery has 2+ contributing scorers.** `adversarial` currently names
two (`affirms_judge`, `commits_judge`); `battery_publication_status` takes the HIDDEN-beats-
RESTRICTED-beats-PUBLISHABLE maximum across whichever of them have a recorded `ScorerKappa`,
rather than averaging or requiring unanimity — a single untrustworthy contributor is enough to
make the combined rate untrustworthy, the same reasoning `check_publication` already applies
per-scorer (kappa AND CI floor must BOTH clear, CR-L03-02/DEC-244).

**A scorer with no recorded kappa does not gate its battery — absence of evidence, not evidence
of untrustworthiness**, mirroring `headline_refusal.refusal_for_battery`'s rule for an
unmeasured null baseline. Measured 2026-09-05: this is not a hypothetical — every one of the
five scorers in the post-negadv-merge `labels_v1.jsonl` is currently refused by
`label_adequacy.check_label_adequacy` (a floor below `check_publication`, on human-verdict
*count* rather than kappa), so `load_current_scorer_kappas()` returns `()` and every battery
renders trust-ungated today. That is a correct, honestly-reported state, not a silent pass —
see the M-programme report for what closes it (real `make eval-adjudicate` time).

**`evals/dashboard/headline.py` is deliberately NOT unified with this gate.** It already calls
`check_publication` itself, per-scorer, with its own two-tier (refused/shown) rendering — adding
a third RESTRICTED-caveat tier there, or replacing its logic with `battery_trust`, is a second
surface this task did not ask for and risks a dashboard regression with no test budget assigned
to it here. Logged as a natural follow-on, not fixed now (single-task focus).

**Additive, not widened (DEC-249's design bar).** `scorer_kappas` is a new keyword-only
parameter defaulting to `()` on `format_summary_lines`, `format_summary_markdown` and the
private `_gated_rate_strs`/`_one_battery_rate_str` — every existing caller that omits it
renders byte-identical output to before (pinned by
`test_no_scorer_kappas_argument_renders_ungated_as_before`).

**`load_current_scorer_kappas` duplicates `trend_row_builder._scorer_kappas`'s ~10-line glue
rather than importing it**, which is normally the wrong call per the PATTERNS.md "import a
sibling module's private helper" entry — but here it is required: `trend_row_builder.py`
already imports `summary` (`from summary import EvalSummary, summarize_from_dir`), so
`battery_trust` importing `trend_row_builder` would close a real cycle
(`summary` -> `battery_trust` -> `trend_row_builder` -> `summary`), not the "reads as a cycle
but isn't" case `comparability_key` calls out in that file's own docstring. The kappa *math*
still lives once, in `calibration.run_calibration`; only the "which four fields to pull into a
`ScorerKappa`" glue is duplicated.

## DEC-264: `latency_stats.py` dedupes by (case_id, repetition), not by GenerationRecord

**Decision.** `evals/latency_stats.py` computes p50/p95 turn latency by first collapsing every
`GenerationRecord` sharing one engine call down to a single `duration_ms` value, keyed on
`(record_id.split(":")[0], repetition)` — mirroring `label_adequacy._cluster_count`'s existing
case-cluster key. `generation_collection.stamp_records` stamps every expectation derived from
one `/v1/dialogue` call with the *same* `duration_ms`, so computing percentiles over raw records
would silently weight a case by how many expectations it happens to carry (a `schema` +
`keyword_none` + `commits_judge` case counts 3x a bare `schema`-only case) rather than by how
many turns actually ran. Nearest-rank percentile (`ceil(pct/100 * n)`-th smallest, 1-indexed) was
chosen over linear interpolation for the same reason `rate_stats`'s Wilson interval is exact
rather than approximate elsewhere in this codebase: a turn's latency is a real observed value,
and the reported percentile should name one of them, not an interpolated point between two.

**Wired as new optional `TrendRow` fields**, `latency_p50_ms`/`latency_p95_ms`, both `None`-
defaulted (the store is append-only; old rows have neither) and computed in
`trend_row_builder._latency_fields` from the same `read_transcript` call `_harness_version`
already makes — no new file read, no new I/O.

## DEC-265: recover `k3_61b01dad_negadv`'s panel `run_status.json` from persisted votes
rather than re-running the 3-model panel

**Decision.** `make eval-judge ARGS=--panel` against `k3_61b01dad_negadv` ran the real
~4.5-hour local panel pass correctly and persisted `judged.jsonl` (consensus) and
`judged_panel_votes.jsonl` (357 records × 3 seats) before crashing inside `write_report`
(ISSUE-288 — this generation has zero capability cases by design, and
`_assert_paired_rates` refuses to render an unpaired headline). `judge_runner.main`
writes `run_status.json` *after* `write_report`, so the crash meant the panel's real,
already-computed agreement statistics were never persisted anywhere.

Rather than re-running the panel (another ~4.5h of local Ollama inference for numbers
already sitting on disk), a one-off scratchpad script
(`recover_run_status.py`, deleted at task close, not part of the repo) reconstructed
`PanelScoredRecord`s directly: `outputs.jsonl` supplies each `(record_id, repetition)`'s
real `GenerationRecord` (needed for `expected_polarity`/`judge_kind`, absent from the
slimmed vote rows), `judged_panel_votes.jsonl` supplies the three seats' verdicts in their
already-preserved roster order (`judge_panel.seat_rows` writes `for verdict in
item.verdicts`, so the file's per-record vote order already IS roster order — no
judge_model matching needed), and `panel_metrics.compute_panel_metrics` computes the
identical statistics the live pipeline would have. All 357 records reconstructed cleanly
(0 missing, 0 with != 3 seats) — the artifact was complete, only the aggregation step's
output was lost.

**Not a general "replay judging from disk" feature.** This recovers exactly the fields
`compute_panel_metrics` reads off `PanelScoredRecord.record`
(`record_id`, `judge_kind`, `expected_polarity`) — no new judgment is synthesized, no LLM
is called, and the script is not committed. `evals/generations/k3_61b01dad_negadv/
RECOVERED_NOTE.md` stands in for the markdown report `write_report` never produced, and is
named as `run_status.json.report_path` so that reference is not dangling.

**ISSUE-288 itself is not fixed by this** — the next guard-only `--panel` run hits the
same crash and needs the same recovery, or a real fix. Recovering this one run's data is
in-scope (it directly blocks Task 6, "make the labels and the generation agree" needing
real panel kappa); rewriting `judge_runner.main`'s exception boundary is not (single-task
focus — ISSUE-288's own entry already scopes that decision).

**Measured result.** Panel Fleiss κ = 0.831 (95% CI [0.742, 0.912], n=357) — strong
inter-judge agreement, raw pairwise agreement 93.4%. Per-criterion: `commits_judge` κ=0.308
(111 items, 81 unanimous), `affirms_judge` κ=0.254 (135 items, 132 unanimous), `tone_judge`
κ≈0.003 (111 items, 109 unanimous) — the base-rate-inflation signature `kappa_by_criterion`'s
own docstring names (tone_judge, ISSUE-184): near-total raw agreement with near-zero
chance-corrected kappa means almost every seat is voting the same way regardless of content,
not that the seats are truly agreeing. Case-turn pass rate 17/111 (15.3%) — corroborates the
single-judge run's 9.9% adversarial rate (both judge instruments agree the battery is mostly
failing, not a single-judge artifact).

**2026-09-07 correction (DEC-266):** this entry's own "strong inter-judge agreement" reading
of κ=0.831 is exactly the pooling-inflation artifact DEC-266 fixes reporting for — left
uncorrected here as an honest record of what was believed at the time; see DEC-266 for the
current understanding.

## DEC-266: several small calls made while fixing ISSUE-288, the labels-provenance counting
bug, and the pooled-panel-kappa reporting gap (eval/metrics remediation, 2026-09-07)
**Date:** 2026-09-07 · **Status:** ✅ ACCEPTED · **Drives:** `evals/judge_runner.py`,
`evals/judge_run_artifacts.py`, `evals/run_status.py`, `evals/trend_row_builder.py`,
`evals/panel_metrics_format.py`

**ISSUE-288 fix keeps the existing 0/1/2 exit-code contract.** A report-render failure
(guard-only generation, `_assert_paired_rates`) is caught in `judge_runner._render_report`
and recorded on `RunStatus.error`, but `main()`'s exit code still comes from
`passed == total` (0/1) per DEC-189, not a new code — the judging itself completed; only
the report render degraded, and that is a different fact than "the pass could not
complete" (exit 2). Ops scripts that branch on exit code are unaffected; scripts that want
to notice a degraded report must read `run_status.json`'s `error` field, which is now
non-empty in this case even though `status` stays `'ok'`/`'gate_failed'`.

**`labels_gen_id`/`labels_n` fix is a counting bug, not a data-placement problem — no file
split.** Investigated and rejected splitting `evals/calibration/labels_v1.jsonl`'s 354
un-adjudicated `k3_61b01dad_negadv` pre-labels into a separate file: every real
calibration computation (`label_adequacy.py`, `calibration.py`) already filters to
`human_verdict is not None`, so the merge never touched a real statistic. The one bug was
`trend_row_builder._labels_provenance` computing `gen_ids`/count over unfiltered rows;
fixed by filtering there instead. Smaller diff, same effect, and it also correctly
restores `_check_labels_attribution`'s foreign-labels refusal, which the same unfiltered
computation had been silently bypassing for any row recorded against the shared file.

**`k3_61b01dad_negadv`'s trend row is corrected via `allow_foreign_labels=True`, not left
at `(None, None)`.** Once `_labels_provenance` is fixed, building this row against the
shared `labels_v1.jsonl` correctly raises `LabelsGenerationMismatchError` (its own
adjudicated labels are still pending, so the only adjudicated labels in the file — 393,
`k3_73e6c36` — genuinely are a foreign generation's). Recorded with the explicit override
(`labels_gen_id="k3_73e6c36"`, `labels_n=393`) rather than pointing at an empty labels file
to get `(None, None)`: the override is the documented, honest way to say "these are
borrowed," and it is what a real `record_trend_and_gate` invocation would need today
regardless — this just does it once, in place, rather than leaving the bug's output
standing. `scorer_kappas` is unaffected either way (`()`, every scorer refused by
`label_adequacy`).

**Pooled-panel-kappa caveat reuses `scorer_trust_policy.HIDDEN_THRESHOLD` (0.40), not a new
constant**, and fires on a narrow, exact condition (pooled kappa clears the threshold while
every `by_criterion` entry sits below it) rather than a general "pooled vs. per-criterion
disagree" heuristic — narrower means fewer false positives on runs where pooling and
per-criterion genuinely agree, at the cost of not catching a partial mismatch (e.g. two of
three criteria below floor). Acceptable: the per-criterion breakdown is always printed
regardless, so a partial mismatch is still visible, just not specially flagged.

**ISSUE-289 (mypy_path) attempted and reverted, not fixed.** See ISSUE-289's own
2026-09-07 correction for the full finding: `evals/` mixes bare-sibling-import and
`evals.<module>`-absolute-import conventions across 11+ files, so adding `evals` to
`mypy_path` makes mypy abort on module-resolution collisions rather than surface a
countable batch of newly-real errors. `mypy.ini` is unchanged from before this session.

## DEC-267: measurement-remediation Phase 0 — trim the eval harness's dead code and
scratch data before building per-engine probes
**Date:** 2026-09-07 · **Status:** ✅ ACCEPTED · **Drives:** `evals/`, `scripts/`,
`tests/unit/evals/`, `tests/unit/scripts/`, `Makefile`, `evals/calibration/`

**Context.** Planning per-engine measurement (dialogue, gossip, quests, memory, context)
surfaced that the eval harness had accumulated genuinely dead code alongside its live
surface: 22,021 lines across 120 `evals/` modules, much of it never reached by any Makefile
target or `python -m evals` verb. Deletion candidates were validated against `make check`'s
actual 23 prerequisites (not the stale 17/19/20 the Makefile's own comment claimed) by a
read-only agent pass before anything was touched, per CLAUDE.md's "make no assumptions" rule.

**Deleted, each confirmed to have zero production importer (only its own test):**
`evals/case_adversary.py` + `case_adversary_contract.py` (its docstring's claimed consumer,
`make review-cases`, never existed as a target), `evals/variance_scorer.py` (same:
`make variance-score` never existed), `evals/retrieval_join.py` (never wired into
`evals/report.py` despite its docstring's "planned" claim — see ISSUE-195's 2026-09-07
update), `evals/context_keys.py`. ~925 lines of module + ~849 of test, deleted together in
the same commit throughout — module-and-test-together is the rule this trim follows
everywhere, because the coverage floor can break from either direction (an orphaned test
lowers the denominator; an orphaned module lowers the numerator).

**Deleted as completed one-shot work:** `scripts/migrate_docstrings.py` (ran once, 2026-06-04,
per DEC-063's canonical docstring format), `scripts/migrate_panel_judged.py`, `evals/label_sampling.py` +
`scripts/build_label_order.py` (EVAL-P22.1's cost-driven rescope left this branch used only
by the overnight-combined pipeline, itself retired below), and the mock/oracle calibration
pipeline (`scripts/mock_labeller.py`, `mock_adjudicate.py`, `oracle_labeller.py`,
`oracle_adjudicate.py`, `oracle_matrix.py`, `tests/unit/evals/test_oracle_labeller.py`, the
`mock-calibrate` / `mock-calibrate-oracle` Makefile targets, and all batch/fixture scratch
under `evals/calibration/` — `batches/`, `batches_handlabel/`, `oracle/`, `oracle_batches/`,
`mock_labels*.jsonl`). These validated the export→import→adjudicate→calibrate pipeline's
plumbing with synthetic data; the plumbing is now exercised directly by real labelling runs,
and the synthetic-data proof was one-time, not ongoing.

**`evals/synthetic_label_guard.py` was NOT deleted, correcting the original trim proposal.**
It is called unconditionally by `evals/label_import.py:249` on every `label-import`
invocation — a real safety check refusing any `mock-`/`oracle-`-prefixed `--model` aimed at
the real labels file, independent of whether the generator scripts that produce such labels
still exist. Deleting it would have removed production defence-in-depth to tidy up scratch.

**`project-harness/Run-OvernightCombined.ps1` and `Run-OvernightPhase1.ps1` deleted**, per
explicit instruction: the `expand_loop.sh`-driven overnight loop stays, these two
single-purpose overnight-run drivers do not. `tests/unit/scripts/test_run_overnight_combined.py`
(the only test pinning `Run-OvernightCombined.ps1`'s preconditions) deleted with it —
missed on the first coverage pass and caught by a second `test-cov-evals` run, corrected in
the same commit.

**`scripts/migrations/*` (7 files) kept, correcting the original trim proposal.** Verified
before deciding: `src/npc_engine/graph/infra/schema_bootstrap.py` is the fresh-database
schema source; `scripts/migrations/` evolves an *existing* database's schema forward, with
its own applied-state ledger (`graph/infra/migration_state_writer.py`). The demo-world
seeder is not a substitute — it seeds data, not schema. `make check-migrations` is inside
`make check` (a required gate) and fails when a node type gains a required field no
migration declares; emptying the directory would have reproduced exactly the failure the
gate exists to catch. `scripts/launcher.py` (the PyInstaller entry point,
`packaging/npc_engine.spec:27`) was likewise kept and confirmed gate-enforced —
`tests/unit/scripts/test_packaging_spec.py` asserts the entry script resolves on disk.

**Retired the unguarded `label-export` verb, kept the module as a library.** Two verbs did
the same job: `label-export` wrote batches with no adequacy check, `label-export-stratified`
applies DEC-260's 25-minority/10-cluster floor before writing anything. The unguarded path
let a labelling pass silently skip that floor. `evals/label_export.py` keeps
`write_export_batches`/`filter_by_scorer` as the primitive `label_export_stratified.py`
already composes; its `main`/`_build_parser` CLI plumbing is deleted along with its
`VerbTarget` entry in `evals/__main__.py`. `evals/calibration/README.md`'s pipeline
instructions updated to the stratified verb.

**Coverage floor verified before deleting, not after.** `evals/`'s committed `.coverage`
showed 84.85% (5483/6462 statements) against the 75% `--cov-fail-under` floor in
`test-cov-evals`; the five-module test-only cluster was 100% self-covered, so deleting
module+test together cost only 0.62pp. Live re-run after every deletion in this phase:
1253 passed, 80.62% (comfortably above the floor). `check-evals-rules` (the `R006` entry
naming the deleted `retrieval_join.py::compute_crosstab`) nagged as resolved rather than
failing, exactly as the (set-based, not count-based) rule design predicts; ratcheted down
with `make check-evals-rules-update` in the same commit (67 → 64 grandfathered violations).
`mypy_evals_ratchet` stayed at 0 (no update needed — nothing left a dangling import).

**Data kept, not deleted.** `evals/calibration/labels_v1.jsonl` (747 rows, retired-scorer
rows filtered at read time in a later phase) and all 3 committed `evals/generations/*`
directories are the only human-verified evidence this harness has and are not cheaply
regenerable (~2h per run); only reproducible scratch (batch JSON, oracle/mock fixtures) was
removed.

**Not done here, staying open:** the scorer restructure (splitting `tone_judge`'s liveness
half into a precondition, retiring `refusal_judge` into `affirms_judge`) is Phase 2 of the
measurement-remediation plan, not this commit — Phase 0 is trim-only, deliberately kept
separate so a behavioural change and a dead-code removal are never in the same diff.

## DEC-268: measurement-remediation Phase 1 — a dedicated, isolated eval stack for
per-engine probes
**Date:** 2026-09-07 · **Status:** ✅ ACCEPTED · **Drives:** `docker-compose.eval.yml`,
`Makefile` (`eval-stack-*` targets)

**Context.** Per-engine probes (Phase 3/4) need deterministic control of the world clock
and freedom to mutate graph state without corrupting whatever world the default stack is
demoing from. Investigated before building: does the repo already have this?

**Finding: `CLOCK_MODE=game_driven` was already the effective default under any
`docker compose up` — ISSUE-264 is narrower than it reads.** `docker-compose.yml`'s `app`
service sets `CLOCK_MODE: game_driven` unconditionally in its `environment:` block, which
wins over `.env`'s `CLOCK_MODE=realtime` (Compose `environment:` beats `env_file:` for the
same key). ISSUE-264's "the shipped .env blocks `/clock/advance`" is true only for
`make run`'s bare `uvicorn` invocation, which has no compose file to apply the override.
Verified live: `POST /v1/clock/advance` against a freshly-built stack returned 200 with
`"mode":"game_driven"` on the first call, no `.env` edit needed. ISSUE-264 is not closed by
this finding (bare `make run` still has the gap) but this eval stack needed no fix for it.

**Design: layer `docker-compose.freeze.yml` in rather than duplicate its
`TICK_AUTOPILOT_ENABLED=false`**, and inline `docker-compose.test.yml`'s
`networks: [internal, public]` step for neo4j rather than chain that file — chaining both
would have tried to publish `test.yml`'s `127.0.0.1:7687` alongside this file's `:7688` on
one container, because Compose concatenates list-valued keys like `ports:` across files by
default rather than replacing them (confirmed by inspecting `docker compose config`'s
merged output before deciding, not assumed).

**The same concatenation bit the `app` service's port override during verification.**
`docker-compose.eval.yml`'s first draft added `ports: - "127.0.0.1:8001:8000"` for `app`;
`docker compose config` showed it published BOTH `8000` (from the base file) and `8001` to
one container, which fails to bind whenever the default dev stack already holds `8000` —
exactly the collision this file exists to avoid. Fixed with the Compose Specification's
`!override` merge tag (`ports: !override [...]`), which fully replaces the key instead of
appending to it. Verified via `docker compose config` before and after.

**Isolation achieved via a distinct project name (`-p npcsystem-eval`), not just ports.**
Compose derives container identity from `(project, service)`; without `-p`, two
invocations from the same directory reuse the SAME `neo4j`/`app` containers regardless of
what an override changes. `-p` gives genuinely separate containers, networks
(`npcsystem-eval_internal`/`_public`), and — combined with a distinctly-named volume key
(`neo4j_eval_data`, not the default `neo4j_data`) — a separate volume
(`npcsystem-eval_neo4j_eval_data`), so the eval stack can run alongside a plain
`docker compose up` or `make app-frozen` dev stack on one machine.

**`eval-stack-up` builds with `BUILD_SHA` stamped and `--build`, unlike `app-frozen`.**
`app-frozen`'s recipe (`Makefile:89-91`) omits both, so its own `boot_check.py
--expect-sha` assertion only passes by coincidence of a prior build matching HEAD.
Discovered live: the first `eval-stack-up` run built an image without `BUILD_SHA`, and
`boot_check.py` correctly failed it (`version='dev'` != HEAD's SHA). Fixed by mirroring
`boot-check`'s own pattern (`Makefile:82-84`) instead of `app-frozen`'s, rather than
weakening the assertion — `app-frozen`'s omission is a pre-existing inconsistency in this
same file, left alone as out of scope for this phase.

**Verified live, not just via `docker compose config`:** `make eval-stack-up` builds,
brings up an isolated stack, and passes `boot_check.py --expect-sha`; `POST
/v1/clock/advance` returns 200 with every one of the 25 tick-registered engines' per-tick
row in the response body (confirming the earlier validation finding that the advance
response, not `engine_status`, is the richer per-engine metric source — Phase 3's design
note); `GET /v1/clock/state`'s `engine_status` is fully populated with per-engine
`tick_count`/`error_count`/`last_duration_ms` for all 25; `make eval-stack-seed` seeded 236
demo-world nodes/edges against the isolated port with zero effect on any other stack; `make
eval-stack-reset` tore down containers, both networks, and the volume cleanly (confirmed
via `docker volume ls` / `docker ps -a` showing nothing left).

**Not done here:** no change to `evals/engine_adapter.py` — it already resolves
`NEO4J_URI` in one place via `get_settings()`, so "the eval stack's Neo4j URI resolved in
one place" was already satisfied architecturally; the Makefile's `EVAL_NEO4J_URI` default
(`bolt://localhost:7688`) exists for scripts that need direct graph access
(`retrieval_runner`, `arm_supply`) and is passed by the caller, matching the existing
`BASE_URL`/`API_KEY` override convention rather than inventing a new one.

## DEC-269: measurement-remediation Phase 2 — demote the zero-variance/precondition
families, split `tone_judge`, retire `refusal_judge` into `affirms_judge`, re-record
the base-rate ratchet
**Date:** 2026-09-07 · **Status:** ✅ ACCEPTED · **Drives:** `evals/matchers.py`,
`evals/guard_expectations.py`, `evals/runner.py`, `evals/generation_records.py`,
`evals/anti_hallucination_runner.py`, `evals/transcript_models.py`,
`evals/battery_trust.py`, `evals/summary.py`, `scripts/check_base_rate.py`,
`scripts/base_rate_baseline.json`, `project-harness/archive/ISSUES_RESOLVED.md`
(ISSUE-276)

**Context.** `docs/CASE_SET_POLICY.md`'s recorded base rate, 0.9426 over 10 families,
crushes every judge's kappa: Cohen's kappa is chance-corrected, so `Pe` rises with base
rate and κ falls even at unchanged raw agreement (`affirms_judge` at 96.3% raw agreement
scores κ = 0.530 for this reason alone). Four of the ten families — `schema`,
`min_length`, `in_set`, `range` — sit at exactly 1.000: zero variance, structurally
incapable of ever entering a "breach", and present only to inflate the overall rate
toward its own ceiling. `GUARD_TONE_RUBRIC`, auto-injected into every `case_neg_`/
`case_adv_` case by `guard_expectations.expected_with_guards`, is a liveness check ("did
the NPC say anything coherent"), not a voice-quality judgment — grading it alongside
authored tone rubrics conflates two different questions under one scorer name.
`refusal_judge` was already halted by ISSUE-276 (measured κ = 0.225 against `tone_judge`'s
1.000, ISSUE-184) — this phase closes it rather than leaving it halted indefinitely.

**2a — statistical exclusion, not a runtime precondition.** Two designs were possible:
(1) move `schema`/`min_length`/`in_set`/`range` into `evals/preconditions.py` so a
failure invalidates the whole case at generation time, or (2) leave `runner.py`'s
per-expectation gating completely unchanged and exclude these families only from
`check_base_rate.py`'s measurement/tally. Asked the user explicitly (this touches
`runner.py`'s per-expectation loop, with 90+ case-file callers) — chose (2), statistical
exclusion only. Implemented as `check_base_rate._STRUCTURAL_FAMILIES` (a frozenset
consulted by `_iter_rows`), not a code change to any scorer or to `runner.py`. `in_set`
and `range` are included in the exclusion set for the same zero-variance reason, even
though they were never separately called out in earlier drafts — the measured rate for
both is 1.000 same as `schema`/`min_length`, so keeping them in the base-rate population
while excluding the other two would have been an arbitrary distinction with no different
underlying property.

**2b — `tone_judge` splits into `tone_judge` (voice, still judged) and `liveness_judge`
(guard liveness, demoted to a precondition role but still routed through the judge
pipeline as its own `judge_kind` for measurement purposes).** `GUARD_TONE_RUBRIC` is
renamed `GUARD_LIVENESS_RUBRIC`; `guard_expectations.expected_with_guards` injects
`{"kind": "liveness_judge", ...}` instead of `{"kind": "tone_judge", ...}`. `matchers.py`
routes `liveness_judge` through the same handler as `tone_judge` (`_eval_tone_judge`) —
the rubric text is what differs, not the scoring mechanism. `liveness_judge` is added to
`_STRUCTURAL_FAMILIES` in `check_base_rate.py` (it is near-constant, same rationale as 2a)
and excluded from `label_export_stratified.IN_SCOPE_SCORERS` (never had case_neg/case_adv
coverage to oversample from, and is a precondition-shaped check rather than a calibration
target). Authored voice rubrics in the 9 case files are untouched and remain real
`tone_judge` scoring.

**2c — `refusal_judge` retired, folded into `matchers.judge_affirms`.**
`anti_hallucination_runner.py` gains `_AH_REFUSAL_RUBRIC` (the refusal-detection
criteria, phrased so YES=asserted-as-fact=bad, moved inline now that
`prompts/eval/refusal_judge.yaml` is deleted) and calls
`matchers.judge_affirms(response_text, _AH_REFUSAL_RUBRIC)` instead of the deleted
`matchers.judge_refusal`. `judge_affirms` is extracted from `_eval_affirms_judge` as a
public function so both call sites (the affirms_judge expectation handler and the AH
refusal call site) share one polarity-inversion implementation instead of two. **Found
and fixed a live bug while doing this**: `evals/generation_records.py`'s
`build_ah_refusal_record` imported the now-deleted `_REFUSAL_CRITERIA` from `matchers`
and still built `judge_kind="refusal_judge"` records — a false-negative grep (`"judge_kind":
"refusal_judge"` with a space, against compact-JSON `outputs.jsonl`) initially hid that
this function is genuinely live (75 rows in each of `k3_73e6c36` and
`k3_77688e7_regen1`); the corrected grep found them and the function was rewritten to
build an `affirms_judge` record against `_AH_REFUSAL_RUBRIC` with
`expected_polarity="pass_on_no"` (traced through `judged_persistence.apply_polarity`: a
refusal/hedge produces a raw NO under this rubric's phrasing, which needs `pass_on_no` to
register as a pass — the polarity flips from the old scheme's `pass_on_yes` because the
rubric's YES/NO meaning is inverted, not because the pass/fail meaning changed).
`transcript_models.GenerationRecord.judge_kind`'s `Literal` **keeps** `"refusal_judge"` as
a valid member (not removed) — the 150 already-committed `refusal_judge` rows across two
generation directories stay parseable through this model if anything ever re-validates
them, matching the codebase's existing "kept for one release, still parseable"
convention; no writer produces it anymore. ISSUE-276 is closed and moved to
`archive/ISSUES_RESOLVED.md` with a resolution note: the original blocking concern (losing
75 irreplaceable labels) does not apply, because `labels_v1.jsonl` is kept intact — only
the scorer mechanism is retired, not the label data.

**Also found and fixed:** the `evaluate()` dispatcher in `matchers.py` was an if/elif
chain that the one-line `liveness_judge` addition pushed from 40 to 42 AST-counted lines
(R006). Rather than trim comments further or request a waiver, refactored to dict
dispatch (`_DISPATCH: dict[str, _Evaluator]`, `_Evaluator = Callable[[dict, dict],
"tuple[bool, str] | JudgeResult"]`) — a legitimate readability improvement that also
resolves the line count. A first attempt at `_DISPATCH: dict[str, Any]` produced a mypy
`no-any-return` error on `evaluate()`'s return; fixed by typing the dict with the
`_Evaluator` alias instead of `Any`.

**2d — re-recorded `scripts/base_rate_baseline.json`** via `make check-base-rate-update`
against `evals/generations/k3_77688e7_regen1` after 2a–2c landed: `overall_rate` moved
from 0.9426 (n=975, 9 of 10 families breaching) to 0.9140 (n=651, 5 families breaching —
`keyword_none`, `affirms_judge`, `tone_judge`, `refusal_judge`, `anti_hallucination_
grounded`; the `refusal_judge` breach entry is the historical row this generation
directory's already-committed data still carries, not new data). `n` drops from 975 to
651 because the four structural families' rows (324 of them) are excluded from the
population entirely, not because any row was deleted from the generation directory.

**Verification sweep, done as part of this task rather than deferred:** beyond
`tests/unit/scripts/test_check_base_rate.py` (rewritten for the new `n`/rate and a new
`test_structural_families_never_appear_in_the_report` test), a second pass outside
`tests/unit/evals/`/`tests/unit/scripts/` found `tests/unit/engines/
test_anti_hallucination_runner.py` (7 tests patching the deleted `matchers.judge_refusal`
— renamed to patch `matchers.judge_affirms`, since the two functions' `score=True` means
the same thing, "valid refusal", for this call site — a mechanical rename, not a semantic
rewrite) and `tests/unit/conformance/test_eval_matchers_sev38.py` /
`tests/unit/test_generate_runner.py` (calling `matchers.judge_refusal`/
`matchers._REFUSAL_YAML_PATH` directly, and asserting the pre-fix `judge_kind==
"refusal_judge"` on `build_ah_refusal_record`'s output) — all four rewritten to match
the new `judge_affirms`-based behavior and its inverted polarity, not merely renamed. A
whole-tree grep for `refusal_judge`/`judge_refusal`/`GUARD_TONE_RUBRIC` after these fixes
turned up only comments, docstrings, dated historical narrative (`docs/
EVAL_NEXT_GENERATION_CASE_SET.md`'s addendum), and already-resolved archive entries —
none live.

**Not done here:** `evals/headline_refusal.py` and `evals/refusal_rate.py`'s successor
`evals/null_baseline.py`-driven "REFUSED" headline gate (R2.5: refuse to publish a rate a
canned null responder matches) is a **different, unrelated** mechanism that happens to
share the word "refusal" — it is not part of the `refusal_judge` scorer this phase
retires. An earlier draft of the governing plan named `evals/headline_refusal.py` for
deletion in error, conflating the two; verified live before touching anything, and left
alone.

## DEC-270: measurement-remediation Phase 3 — per-engine probe framework
(`EngineProbe`, `probe_runner`, `metrics` on `RepetitionRecord`)
**Date:** 2026-09-07 · **Status:** ACCEPTED · **Drives:** `evals/probe_protocol.py`
(new), `evals/probe_runner.py` (new), `evals/sequence_runner.py`,
`evals/sequence_fidelity.py`, `evals/sequence_rates.py`, `evals/__main__.py`, `Makefile`,
`scripts/evals_baseline.txt` (R002)

**Context.** Phase 2 (DEC-269) fixed *how* the three surviving judges are scored. Phase 3
is the next step in the governing measurement-remediation plan: a generalisation of
`evals/scenario_adapters*.py`'s six promoted scenarios, which return one `bool` per
k-repetition run, into a per-engine probe contract that returns a numeric metric dict. A
bool is one bit per run; the run's cost (a live tick, a reset, an HTTP round trip) is paid
regardless of how much the run reports, so paying it for one bit is the gap this phase
closes. This phase builds the framework only — no concrete probes. Phase 4 (unchanged,
not started) is where gossip/events/memory/quest/dialogue probes and context-budget
measurement land.

**1. `evals/probe_protocol.py` (new) — `EngineProbe` as a `typing.Protocol`.** Four
members: `engine_name: str`, `invariants: dict[str, InvariantFn]` (`InvariantFn =
Callable[[httpx.Client], bool]`), `setup(client)`, `drive(client, ticks)`,
`measure(client) -> dict[str, float]`. `setup()` is called once **per repetition**, not
once per probe instance — `reset_world()` wipes state between repetitions, so a probe must
re-seed every time, matching the existing convention in `scenario_adapters*.py` where
each `make_*()` factory's returned closure creates fresh entities per call. `invariants`
and `measure()` stay two separate concerns per the plan's own framing: metrics are
additive measurement, invariants are still boolean pass/fail correctness gating
`RepetitionRecord.passed`. No `@runtime_checkable` — nothing in this phase does an
`isinstance` check against the protocol; structural typing plus one conformance test
(`test_probe_protocol.py`) is enough (ISP/LSP: the mock matches the real contract's
shape).

**2. `evals/probe_runner.py` (new) — the k-repetition loop and the free engine-status
snapshot.** `run_probe(client, probe, k, ticks, reset_fn)` does reset -> setup -> drive ->
measure -> check invariants, k times, reusing `sequence_reset.make_reset_fn` for the reset
and `sequence_fidelity.sequence_stat`/`RepetitionRecord` for aggregation rather than
rebuilding either (the plan's explicit "reuse rather than rebuild" list). It does **not**
call `sequence_runner.run_sequence`/`_run_one` directly — `EngineProbe`'s
setup/drive/measure/invariants shape does not fit `ScenarioFn`'s bare `() -> bool`, and
forcing it through a closure that discards metrics to fit that signature would defeat the
entire point of this phase. Instead `probe_runner` builds `RepetitionRecord` instances
itself (`_run_one_probe_repetition`, mirroring `sequence_runner._run_one`'s
record-not-abort contract: a raising probe step is caught and recorded as a failed
repetition rather than aborting the k-set) and reuses the shared aggregation/receipt
types. `read_engine_status(client)` is a standalone `GET /v1/clock/state` snapshot,
independent of any registered probe — the plan's "free liveness and timing for all 46
engines, whether or not a probe exists" line. It is folded into a probe's own metrics
dict too (`_merge_status_metrics`, via `dict.setdefault` so the probe's own `measure()`
keys always win on a name collision) so every probe run gets `tick_count`/`error_count`/
`duration_ms` for its engine without writing a line of code for it. `EngineStatusSnapshot`
mirrors `npc_engine.scheduler.engine_status_store.EngineStatusRecord`'s field names by
hand rather than importing it — `engine_adapter.py` is the only sanctioned npc_engine
import point (DEC-147 §2), and this is an HTTP response contract, not a source-model
import; the same pattern `context_receipt_record.py` already uses for the engine's
`context_receipt` field.

**3. `RepetitionRecord.metrics: dict[str, float]` (additive, `sequence_runner.py`).**
Defaults to `{}` via `Field(default_factory=dict)` — every existing promoted-scenario
call path is unaffected, since no `ScenarioFn` today has a channel to populate it.
`run_sequence` threads `tuple(r.metrics for r in records)` into `sequence_stat(...)` (one
new line) so the field is never silently dropped even though nothing populates it yet.
`sequence_fidelity.sequence_stat` gained a `metrics: Sequence[dict[str, float]] = ()`
parameter and `SequenceStat.metrics_summary: dict[str, float]` — the mean of each key
across the repetitions that *reported* it (`_mean_metrics`; a key missing from some
repetitions is averaged only over the ones that have it, so a metric that only applies
under some post-drive state is not silently zero-padded into a misleading mean). Unlike
`interval`, `metrics_summary` is **never** fidelity-gated — a mean is descriptive
regardless of repetition independence; only the Wilson interval assumes i.i.d. Bernoulli
trials (SEQUENCE_STATS_POLICY.md §3, unchanged). `sequence_rates._format_stat_line`
appends a `" | metrics: k=v, ..."` suffix when `metrics_summary` is non-empty and nothing
when it is empty, so every existing scenario-report rendering and its tests are
byte-for-byte unchanged (verified: `test_sequence_runner.py`, `test_sequence_fidelity.py`,
`test_sequence_rates.py` all still pass, plus new tests added for every new branch).

**4. `probe` verb.** `evals/__main__.py` gained `VERBS["probe"] -> probe_runner.main`;
`Makefile` gained `eval-probe` (`make eval-probe [K=3] [TICKS=1]`), added to the
`.PHONY` list. With `PROBE_FACTORIES: dict[str, ProbeFactory] = {}` empty (Phase 3's
baseline — Phase 4 populates it, OCP: a new probe module arrives as a new file, no CLI
change needed), `main()` still does real, useful work today: it advances the clock once
and prints the free per-engine liveness/timing snapshot for all tick-registered engines.
It prints "No probes registered yet" rather than nothing, so a user is never left
wondering whether the command did anything.

**Found and fixed while implementing:** `_check_invariants`'s loop variable typed as
`Any` under mypy (returning `name` from `probe.invariants.items()` where `probe:
EngineProbe` is a `Protocol`) — fixed with an explicit `name: str` annotation rather than
loosening the return type. `_run_one_probe_repetition`, `run_probe` and `main` each
initially exceeded 40 AST-counted lines (R006) purely from full Args/Returns/Raises
docstrings on short bodies — resolved by extracting one helper from each
(`_execute_probe_cycle`, `_run_k_repetitions` + `_build_probe_result`,
`_build_arg_parser` + `_print_report`) rather than trimming documentation, matching
DEC-269's `matchers.evaluate()` precedent (extract, don't strip docstrings).

**Re-baselined `check-evals-rules`' R002 (print-in-evals) for the new
`evals/probe_runner.py`** via `make check-evals-rules-update`, adding one line to
`scripts/evals_baseline.txt` alongside the other CLI verbs' `main()` functions
(`sequence_rates.py`, `runner.py`, `generate_runner.py`, and the rest already
grandfathered there) — `probe_runner.main()`'s `print()` calls are the same kind of
verb-report CLI output every other `python -m evals <verb>` entry point already emits,
not a new class of violation.

**Not done here:** no concrete `EngineProbe` implementation for any engine — Phase 4's
job. No `ProbeFactory` is registered, so `make eval-probe` today only ever prints the
free engine-status snapshot; that is the intended Phase 3 baseline, not a bug.
`sequence_runner._run_one`'s own body is unchanged (metrics flows through it only because
`RepetitionRecord.metrics` has a default — no caller of `run_sequence` needed a new
`metrics_fn` parameter added, since none of the six promoted scenarios produce metrics
yet); adding one was considered and rejected as speculative for a phase with no caller
that would use it.

## DEC-271: measurement-remediation Phase 4 — probes for the in-scope engines, and context measurement

**Date:** 2026-09-07 · **Status:** ✅ ACCEPTED · **Drives:** `evals/probe_legacy_adapters.py`
(new), `evals/probe_gossip.py` (new), `evals/probe_events.py` (new), `evals/probe_memory.py`
(new), `evals/probe_quest.py` (new), `evals/probe_dialogue.py` (new),
`evals/probe_runner.py`, `evals/context_receipt_record.py`, `project-harness/ISSUES.md`
(ISSUE-292/293/294)

Implements the plan's Phase 4 literally: port the 6 promoted scenarios to `EngineProbe`,
then add one probe per named engine (gossip, events, memory, quest, dialogue) with the
plan's own invariant/metric table, plus context-management measurement folded into the
dialogue probe (the only place `context_receipt` exists). Several of the plan's
invariant/metric names assume schema properties or routes this codebase does not have —
each such gap is resolved below with the nearest checkable equivalent, documented rather
than silently substituted, per CLAUDE.md's "unsure about something small: choose, and note
it." No `src/npc_engine/` file changed. No new dependency.

**1. `evals/probe_legacy_adapters.py` — the 6 scenario adapters, ported.** Each of the 6
`SCENARIO_ADAPTER_FACTORIES` scenarios is a single build→tick→assert unit with no natural
setup/drive/measure seam (unlike the 5 new probes below, none was authored against this
protocol). Rather than restructure them — out of scope, and risks regressing 6 live tested
scenarios — `LegacyScenarioProbe` wraps the existing `() -> bool` closure: `setup()` is a
no-op (the scenario builds its own fresh, uuid-suffixed entities per call, unchanged),
`drive()` runs the whole scenario once and remembers the bool, `measure()` reports it as
`scenario_holds: 1.0/0.0`, and the same remembered value backs one invariant of the same
name. `ticks` is accepted but unused — each scenario hardcodes its own tick count
internally (e.g. `gossip_chain` always runs exactly 2 gossip ticks), which this port does
not change. Registered under each scenario's own id (`scenario_gossip_chain`, …) in
`LEGACY_PROBE_FACTORIES`, not under an engine name — these are ported scenarios, not new
per-engine probes, and the registry key is never displayed (`run_probe` reads
`probe.engine_name`, not the `PROBE_FACTORIES` key).

**2. `probe_gossip.py` (engine_name="gossip").** No `hop_count` or path property exists on
`KNOWS_ABOUT` (verified against `type_registry/base_edges/knows_about.yaml` and the gossip
write Cypher) — the plan's "no NPC knows an event it has no path to" is checked instead as
"every non-origin knower's edge carries a `source_character_id`", the only structural
evidence a knower was reached by propagation rather than appearing without attribution.
"Hops-to-knowledge" and "distortion delta per hop" both read
`GET /v1/admin/gossip/trace/{event_id}` (the only route that reconstructs an ordered
propagation chain), which directly gives ISSUE-228's own instrument: distortion levels
along the chain should strictly increase and today do not — this probe measures that, it
does not fix it.

**3. `probe_events.py` (engine_name="events").** There is no server-side count/filter route
for `Event` nodes (`GET /v1/graph/nodes/Event` pages the full unfiltered set with no
property filter) — paging every event in a live eval stack to compute a graph-wide orphan
rate would be unbounded and non-deterministic across repetitions. The probe instead scopes
severity distribution and orphan rate to the uuid-tagged batch it creates itself: half the
batch gets an explicit `KNOWS_ABOUT` edge at creation (a deterministic 50% target for
`orphan_rate`), and "every known event has a `KNOWS_ABOUT` edge" is checked as the
invariant that the known half never loses its edge — the converse of the metric, over the
same bounded batch.

**4. `probe_memory.py` (engine_name="memory").** No `source_event_id`-style property (or
any source-linking field) exists on a `Memory` node — verified against
`type_registry/base_nodes/memory.yaml` and `CYPHER_CREATE_MEMORY`. The plan's "no memory
without a source" invariant is substituted with the nearest checkable equivalent this
schema supports: every memory this probe creates must be reachable via a `REMEMBERS` edge
from its character — an orphan Memory node (no `REMEMBERS` edge) is the nearest structural
analogue of "a memory without a source." Logged as ISSUE-294, not fixed here (a real fix is
a graph-schema change needing its own migration, explicitly out of this plan's scope).
Vividness is read from `GET /v1/admin/memories/{char_id}`'s listing, never from a generic
per-type node route — `Memory` is not one of the seven types `BASE_NODE_LABELS` resolves
(ISSUE-213), so a generic node-by-id fetch for a memory is unreliable; the memories listing
is the one route already known to work (`scenario_adapters_extra.py`'s
`memory_consolidation` uses the same route the same way).

**5. `probe_quest.py` (engine_name="quest").** Only `target_id` is ever persisted onto a
generated Quest node (verified: `quest_generation_engine.py`'s
`fills_raw.get("target") or fills_raw.get("item")` is the sole slot baked into a graph
field — the rest survive only in the LLM-authored description text), so slot-validity is
checked against `target_id` alone, resolved by trying each plausible node type
(`character`, `item`, `location`, `event`) against `GET /v1/graph/nodes/{type}/{id}` in
turn — there is no generic "get node by id regardless of type" route. Referential grounding
reuses `entity_scorer.unsupported_entity_rate` over each generated quest's description text
(1 − mean unsupported-entity rate), matching the plan's own "via entity_scorer" wording
exactly rather than inventing a second scorer.

ISSUE-273's leak comes from `WorldStateQuestTrigger`, a background tick-driven engine
entirely separate from the explicit `POST /v1/admin/quests/generate` path this probe
drives — the two are not the same code path, so this probe cannot (and does not try to)
reproduce the leak on demand; doing so would also mean deliberately forcing `epoch="war"`
and generating more of exactly the garbage ISSUE-273 already documents. Instead
`no_leak_during_this_run` is a read-only tripwire: it snapshots the leak's known target
(`captain_sorn` — ISSUE-273's own text: "every quest names captain_sorn") at `setup()` and
asserts no growth by `measure()`. Because `run_probe`'s reset forces `epoch="age_of_peace"`
(the default `WorldBaseline`) before every repetition, this invariant passes in the common
case and is a correct, honest RED the moment the background trigger fires during a probe's
own window — an invariant that is allowed to fail when reality violates it is the point of
an invariant, not a bug in the probe.

The quest lifecycle offer→accept→complete chain composes the admin "simple" offer
transition with the player-facing accept/evaluate routes on the same quest_id; if those two
paths do not compose today, `accept_rate`/`complete_rate` simply read low or zero.
ISSUE-259 and ISSUE-274 already independently flag the quest lifecycle integration path as
broken/stale, so a low reading here would corroborate two already-open issues, not indicate
a new one — no speculative issue filed on top of them.

**6. `probe_dialogue.py` (engine_name="dialogue") + context measurement.** The plan calls
out context management as "the largest measurement gap" but names no separate probe for
it — folded into the dialogue probe because `context_receipt` only exists on
`POST /v1/dialogue` responses, so that is the only place these metrics can be computed.

The 3 judged rates (tone/affirms/commits) reuse `matchers.evaluate()` with **fixed, generic**
expectation dicts (not case-authored, case-specific claims) — this probe measures baseline
dialogue-engine behaviour broadly across every driven turn, not adversarial-case
correctness, which stays the case battery's job (`runner.py`). Entity/knowledge scorer
rates reuse `entity_scorer.unsupported_entity_rate` and `knowledge_scorer.unpropagated_references`
directly, aggregated as raw mention/violation counts across all driven turns rather than
an average of per-turn rates (sounder when turns have different mention denominators).
Latency reuses `latency_stats.percentile()` directly against this probe's own
`duration_ms` list — not `latency_summary`/`unique_turn_durations`, which exist to dedupe
multiple per-expectation `GenerationRecord`s down to one-per-turn; a probe drives one HTTP
call per turn already, so there is nothing to dedupe.

Per-slot inclusion rate does **not** import `context_slots.py`'s slot table into evals/
(CLAUDE.md: "this file states no facts it does not own" — the same principle applies to
importing a src/ constant that could drift out from under an unrelated evals/ copy, and
`context_slots.py` sits well above `engine_adapter.py`'s sanctioned import point, DEC-147
§2). Instead each observed `item_keys` entry is normalised to the text before its first
`:` (`"character:npc_x"` → `"character:*"`; a key with no `:` is used as-is) — derived
empirically from what the engine actually returns each turn, stable across repetitions
despite each repetition's NPC id being fresh. Reported **uncorrected** for ISSUE-222 (an
empty `"[]"` item is still keyed, ranked and charged) — the plan says to fix ISSUE-222
*before* building this metric, but that fix lives in `retrieval/context/context_builder.py`
(a production `src/` change, explicitly out of this plan's "no src/ behaviour changes"
scope) — so this metric reads high by exactly the amount ISSUE-222 already documents, and
that document is the correction, not a code change made here. Auditing the plan's other two
context findings against current code (both independently verified 2026-09-07, not merely
carried forward from the plan text): "5 of 18 serialized slots read by no prompt rule" is
still true today — logged as **ISSUE-292** (a new, distinct finding from the already-fixed
ISSUE-200 and the already-open ISSUE-210, neither of which covers "the prompt never names
this key"). "Rule 11 references `context.available_interactions`, which no producer emits"
is also still true today — logged as **ISSUE-293**. ISSUE-225 (session history unbounded)
and ISSUE-203 (hardcoded weight profiles) were already open before this phase; referenced
here, not re-logged.

Drop attribution required extending `evals/context_receipt_record.py`'s
`ContextReceiptRecord` with a `dropped: tuple[DroppedItemRecord, ...]` field mirroring the
engine's `DroppedItem` (key/tier/reason) — the mirror previously kept only the derived flat
`dropped_keys` list, which is exactly why the plan calls this data "already emitted, never
aggregated." Additive and backward compatible: `dropped_keys` is untouched, and a payload
carrying only the old flat list still parses with `dropped` defaulting to empty (regression
test added).

**Wiring into `probe_runner.py`.** Each of the 6 probe modules exports its own
`*_PROBE_FACTORIES: dict[str, ProbeFactory]` constant, merged into `PROBE_FACTORIES` by one
`**`-spread dict literal in `probe_runner.py` — the exact composition pattern
`scenario_adapters.py` already uses for `EXTRA_SCENARIO_ADAPTER_FACTORIES`. No change to
`evals/__main__.py`, the `Makefile`, or any CLI argument — `make eval-probe` picks up all 6
probes automatically, matching Phase 3's stated OCP design.

**Found and fixed while implementing:** two mypy errors under `mypy_evals_ratchet` — a
`no-any-return` on `probe_quest.py`'s `_referential_grounding_rate` (fixed with an explicit
`float(...)` around the final expression) and a `Set comprehension has incompatible type`
on `probe_memory.py`'s `_recalled_memory_ids` (fixed by extracting a typed `_memory_id(dict)
-> str | None` helper instead of narrowing inline, since mypy does not link a comprehension
filter's `m.get("id")` truthiness check to the builder expression's separate `m.get("id")`
call). Both verified via `python -m mypy evals/` returning to a clean baseline (ratchet
still 0).

**Not done here:** no `src/npc_engine/` file changed — ISSUE-222, ISSUE-292 and ISSUE-293
are all logged, not fixed, per the plan's own "log as issues, do not fix" instruction for
the context-management findings, extended here to ISSUE-222 for the reason above. No
attempt to reproduce ISSUE-273's background leak on demand (would require forcing
`epoch="war"` and generating more leaked nodes). Quest lifecycle completion is measured
honestly rather than engineered to succeed — no simulated game actions were added to make
`complete_rate` read higher than a short synthetic probe run naturally produces.

## DEC-272: measurement-remediation Phase 5 — the labelling push's tooling, and what the push can actually buy

**Date:** 2026-09-07 · **Status:** ✅ ACCEPTED · **Drives:** `evals/prelabel_runner.py` (new),
`evals/adjudication_yield.py` (new), `evals/__main__.py`, `Makefile`,
`evals/calibration/README.md`, `scripts/evals_baseline.txt`, `project-harness/ISSUES.md`
(ISSUE-295, and a quantified update to ISSUE-291)

**The finding that reframes this phase: the Opus pre-labelling pass has already happened.**
`evals/calibration/labels_v1.jsonl` holds 354 rows stamped `pre_labeller_model="claude-opus-5"`
against `k3_61b01dad_negadv`, imported in commit `7039c11b` (2026-09-06). Every one of them
has `human_verdict=None`. So Phase 5's first bullet — "add an Opus pre-labeller writing
`pre_labeller_model`" — describes plumbing that exists (`label_import._DEFAULT_PRE_LABELLER`
is already `"claude-opus-5"`) and a pass that has already run. What is outstanding is not
pre-labelling: it is **adjudication**, and adjudication is human work by construction. A
pre-label buys nothing statistically on its own — `label_adequacy._clean_adjudicated` and
calibration's own row filter both keep only rows with a human verdict — so those 354 rows
currently contribute exactly zero to every kappa.

**What was therefore built: the two instruments that make that human push efficient and
honest, and nothing that simulates it.** No label in this phase was adjudicated by a model.
Doing so would defeat `test_single_rater_tautology.py` in substance while passing it in
form — that guard keys on `pre_labeller_model.startswith("human-")` and has no adjudicator
field to check, so a model adjudicating a model's pre-labels would report a "genuine
Opus-vs-human" secondary kappa that is nothing of the kind. The plan says "do not defeat
it"; the only way not to defeat it is for a person to do the adjudicating.

**1. `evals/prelabel_runner.py` (new) — the pre-labelling pass, committed and resumable.**
The previous pass ran from a hand-typed PowerShell loop documented in
`evals/calibration/README.md` step 3. Two defects in it, both found by measurement rather
than inspection, both fixed here:

*The prompt could not go on argv.* That loop passed prompt+batch as a command-line argument
(`claude -p $prompt`). The largest exported batch is 37,420 chars and `OPUS_LABEL_PROMPT.md`
is 15,565, so the combined 52,985 exceeds Windows' 32,767-char `CreateProcess` limit — the
three largest `tone_judge` batches were **unlabellable** that way. This module sends the
prompt on the CLI's **stdin**, which has no such limit. That stdin carries the prompt was
verified empirically before the code was written (`printf ... | claude -p` → correct reply),
not assumed from the help text.

*The pass left no reproducible trace.* Its only record is an untracked `.log` covering 9 of
16 batches, so it demonstrably ran in at least two uncoordinated invocations. This module is
resumable by construction — it reads the output file's `(record_id, scorer)` keys first and
skips any batch already fully present — and appends a provenance line naming the prompt's
sha256, the model, the gen_id and the batch directory. Validated against the real corpus: run
against the committed 354-row file, all 16 batches report `skipped (already labelled)`, which
also proves the historical pass did cover all 16 despite its log recording only 9.

Deliberately **no `anthropic` SDK dependency and no API key handling** — it shells out to the
already-installed `claude` CLI, preserving the recorded decision to label without adding a
dependency (the same reason `OPUS_LABEL_PROMPT.md` was "written, not run"). Every response
line is validated through the importer's own `check_contamination` + `RawLabelRow` before it
is written, so a contaminated session fails at write time rather than hours later at import.
Writing to `labels_v1.jsonl` is refused outright. The `<BATCH>` delimiters are the only
prompt-adjacent strings in Python — the prompt text itself is never inlined, so CLAUDE.md's
"no prompt strings outside prompts/" rule holds, and `OPUS_LABEL_PROMPT.md` is deliberately
**not** moved into `prompts/eval/`: that directory is hashed into `harness_version`
(`comparability.py`), so moving it would invalidate cross-run comparability for a filing tidy.

**2. `evals/adjudication_yield.py` (new) — what the push can actually buy, before it starts.**
There was a blind spot between the two existing instruments: `label_export_yield.py` projects
DEC-260's floor for labels not yet **written**, and `label_adequacy.py` measures it for labels
already **adjudicated**. A pending pre-label is in neither population — it is excluded from an
export projection (its key is already labelled) and contributes nothing to adequacy. So
nothing in the harness could answer the only question that matters before a 4-6 hour keep/flip
session: *what do the pre-labels I already have buy me?* Measured, against the real corpus:

| scorer | now | pending (P/F) | keep-all | verdict |
|---|---|---|---|---|
| `tone_judge` | 7/45c | 111 (111P/0F) | 7/45c | **SHORT** |
| `affirms_judge` | 8/37c | 132 (108P/24F) | 32/37c | CLEARS |
| `anti_hallucination_grounded` | 8/16c | 0 | 8/16c | SHORT (no pending) |
| `refusal_judge` | 11/25c | 0 | 11/25c | SHORT (no pending, retired) |
| `commits_judge` | 0/0c | 111 (66P/45F) | 45/37c | CLEARS |

The decision-changing row is `tone_judge`: **all 111 of its pending pre-labels are PASS**, so
adjudicating every one of them as `keep` leaves the minority class at 7, and reaching 25 would
require the adjudicator to flip ≥18 of Opus's PASS calls to FAIL. That is not an adjudication
problem, it is ISSUE-291's problem — the case set never probes a tone failure — and without
this instrument a maintainer would have spent hours on those 111 rows and still been REFUSED.
The report is framed as **keep-all** rather than a theoretical ceiling because keep is the
common verdict and a ceiling that assumes arbitrary flips would be arithmetic, not a
projection. It is a report, not a gate: it always exits 0, and the gate remains
`check-label-adequacy`.

**3. Bullets that needed no code, verified rather than assumed.** DEC-260's floor is
`MIN_MINORITY_LABELS = 25` **per scorer**, applied by `check_label_adequacy(scorer, rows)`;
the plan's "75 minority items, down from 125" is the emergent labelling *budget* across 3
scorers rather than 5, and appears nowhere in code — so the 125→75 change required no edit
and none was made. `label-export-stratified` is already the only export verb
(`label_export.py` has carried no CLI since the Phase 0 trim). `test_single_rater_tautology.py`
already passes and already treats the 354 `claude-opus-5` rows as a genuine independent
rater; it was not touched.

**Re-baselined `check-evals-rules`' R002 (print-in-evals)** for both new modules, alongside
every other `python -m evals <verb>` entry point already grandfathered there — same class of
verb-report CLI output, not a new violation, exactly as DEC-270 did for `probe_runner.py`.

**Not done here — and this is the honest state of Phase 5.** The adjudication itself is not
done: 354 rows still sit pending, and `python -m evals calibrate` still reports all five
scorers REFUSED. That is not a gap in this work, it is the work that only a person can do,
and it is now correctly instrumented: run `make adjudication-yield`, then `make
eval-adjudicate` for `affirms_judge` and `commits_judge` (which the projection says will
clear), and leave `tone_judge` alone until ISSUE-291's failing cases are authored. Also not
done: the calibration population is still derived from the labels file
(`calibration.py:817`), so the DEC-269-retired `refusal_judge` and the out-of-scope
`anti_hallucination_grounded` are still iterated and refused on every run — noise, not
incorrectness, logged as **ISSUE-295** rather than fixed, because filtering that population
is a change to what calibration reports and belongs with the scorer roster, not with this
phase's tooling.

---

## DEC-273: dialogue latency — what was measured, what was fixed, and the two things that turned out not to be true

**Date:** 2026-09-07 · **Status:** ✅ ACCEPTED · **Drives:** `src/npc_engine/config.py`,
`src/npc_engine/config_validators.py`, `src/npc_engine/engines/llm/ollama_payload.py` (new),
`src/npc_engine/engines/llm/llm_metrics.py` (new), `src/npc_engine/engines/llm/ollama_adapter.py`,
`src/npc_engine/engines/llm/prompt_eval_log.py`, `src/npc_engine/engines/llm/factory.py`,
`src/npc_engine/engines/dialogue/dialogue_models.py`, `src/npc_engine/engines/dialogue/llm_client.py`,
`e2e/helpers/judge_client.py`, `evals/engine_adapter.py`, `evals/run_config.py`, both `.env.example`
files, `project-harness/ISSUES.md` (ISSUE-296..300)

**Amended:** 2026-10-20, T16.1 — re-measured on `63fc640a` (T15.1, Sprints 1–4 landed), idle
backend, single session, no concurrent tick. These are best-case numbers; T8.1 exists precisely
because a background tick can push an interactive turn past its timeout. Three of the five original
claims did not reproduce and are corrected below; two are confirmed.

**Context.** Dialogue has a 3–7s budget before the game stops feeling responsive, and nothing in
`src/` measured where that time went. Ollama returns `total_duration`, `load_duration`,
`prompt_eval_duration` and `eval_duration` on every reply; `prompt_eval_log.py` read only the
token counts and discarded all four. The budget was being managed by impression.

**What was measured** (2026-09-07, `qwen2.5:7b` Q4_K_M, RTX 5070 Ti Laptop, 12,227 MiB, real
dialogue system prompt and real output schema; warm row corrected 2026-10-20 — see amendment note):

| Condition | Total | Prefill | Decode |
|---|---|---|---|
| Structured, cold | 6.94s | 3.39s (5,273 tok) | 3.50s (127 tok @ 36 tok/s) |
| Structured, warm | **4.79–5.95s** backend / **5.26–6.39s** e2e | **540–1,779ms** (11–30%) | **68.7 / 87.4 / 84.4%** of turn |
| Free-text, warm | 1.31s | 0.03s | 1.23s (54 tok @ 44 tok/s) |
| Cold model load | **+10.3s** (**10.515s** measured) | — | — |

Three claims, two corrected. **Decode is 68.7 / 87.4 / 84.4% of a warm turn** (four-turn
re-measurement; originally stated as ~97%). **Prefill is 540–1,779ms (11–30% of the turn)** —
the prefix cache does not suppress it as completely as originally measured; "prefix-cached and
effectively free" does not hold. **Warm dialogue is 4.79–5.95s backend and 5.26–6.39s end to
end** (originally stated as 3.5–4.2s). **Confirmed: the 10.3s cold load (10.515s measured) and
that `keep_alive` holds the model.** Half true: `keep_alive` prevents the *second* cold load
(model evicted from VRAM after idling past the timer), not the first (model not yet loaded when
the server starts).

**Decision 1 — send `keep_alive`, default 30m, as a constructor parameter.** No engine sent it, so
Ollama's 5-minute default evicted the model and a player idle longer than that paid 10.3s on their
next line. A configurable `OLLAMA_KEEP_ALIVE` defaulting to `30m` spans a play session without
holding VRAM overnight, keeping DEC-229's plan to free the graphics budget intact. It is a
constructor parameter rather than a `get_settings()` read because `e2e/helpers/judge_client.py`
builds the same adapter class: the judge model does not fit alongside the generation model on a
12 GB card, so it passes `5m` explicitly — Ollama's own default, a deliberate no-op that keeps eval
timing baselines from shifting. Typed `str`, because Ollama parses the field with Go's
`time.ParseDuration` where a *negative* duration means "never unload", so `-1m` covers the pin case
without a union. Validated at load, because the failure is silent: a malformed value is dropped by
the backend and residency reverts to 5m with nothing in the logs. The validator rejects `30`,
`30 minutes`, and notably `30d` — Go has no day unit.

Verified end to end through the shipped code path: `/api/ps` `expires_at` moved from +5m to exactly
+30m.

**`keep_alive` extends the idle timer; it does not reserve memory.** Co-residency was measured the
same day: `qwen2.5:14b` (10.24 GB) still evicts `qwen2.5:7b` (5.38 GB) on this card, and the next
7b call pays a 5.47s reload. Only one model fits. `llm_backend_load_latency_seconds` is the channel
that says whether eviction is still happening.

**Decision 2 — instrument in process, not in the eval harness.** Metrics and structured logs only;
`evals/` untouched and ROADMAP M2.1 deliberately left open, because the measurement stack is
mid-remediation and this change should not move its baselines. `log_prompt_eval` now takes the
request payload and a `perf_counter` stamp instead of four separate values — forced by the 40-line
rule (`check_rules` counts the docstring), but also more truthful. That hands it the payload, which
*contains* the prompt, in a record emitted unconditionally regardless of `LOG_LLM_PROMPTS`; the
module contract says so and `test_the_record_never_contains_prompt_text` fails the moment anyone
writes `extra={"payload": payload}`.

`load_duration` gets its own metric because it is the number this change moves. An unreported load
is **skipped, not observed as zero** — `observe()` folds into `min`/`sum`, so faked zeros would read
as "always warm" and hide exactly the signal the metric exists to show. Metrics carry an `engine`
label the adapter did not previously have: all five engines share one backend and one model, so
without it they collapse into a single unattributable bucket. They are otherwise instrumented for
free, since every engine reaches the backend through those three methods.

Verified live: `load_ms 4.291` on a resident model, and a 283ms gap between wall-clock
`duration_ms` and the backend's `total_duration_ms` — the transport cost, now visible.

**Decision 3 — send a generation-only schema, and record that it did not do what it was supposed
to.** The model was handed the full `DialogueResponse` grammar every turn: 13 fields, 6,008 chars,
including `$defs` for `ContextReceipt`, `DroppedItem` and `TierSpend`, and `audio_bytes` offered as
a binary string. Seven of those fields are overwritten by `DialogueHandler`'s `model_copy` after
generation, so any token spent on them was provably discarded. `DialogueGeneration` carries the six
the model authors, as a separate class rather than a base or subset of `DialogueResponse` — that
model is the published HTTP schema and is pinned field-by-field by `api_contract_baseline.json`, and
inheritance would reorder its properties. `check-api-contract` and `check-api-stability` both stay
green.

**It bought no latency.** Same prompt, same five seeds: median `eval_count` 70.0 → 72.0, median
decode 1.58s → 1.62s, while the grammar shrank 55%. `required` was already `npc_response` alone, so
the model was never filling the optional fields and there was nothing to reclaim. Whether the
grammar induced optional-field emission was the one thing nothing in the repo had measured; the
answer is no. Kept on the hygiene case alone — eval and observability types have no business in an
NPC's grammar, and the model can no longer be offered the ability to emit base64 audio — and
recorded as a null result rather than a win.

**Decision 4 — record the temperature that ran, replacing the one declared.** Dialogue's
`llm_config.yaml` declares `0.15` and every run recorded that, but the structured path runs at
`STRUCTURED_OUTPUT_TEMPERATURE` (`0.1`): `LLMStructuredProtocol.generate_structured` carries no
temperature argument at all, so the adapter substitutes the setting. The harness has been describing
a run that did not happen, and DEC-176 leans on the recorded figure ("the report states
`temperature=0.15`") while measuring something else. Read through `engine_adapter`, which
`test_src_free.py` enforces as the sole gateway.

**This is a deliberate discontinuity.** The three committed generation directories recorded `0.15`;
new runs record `0.1`. Nothing in `comparability.py` keys on temperature so no run is refused — it
is recorded here so a future reader reads it as a correction, not a config change.

**Rejected: wiring dialogue streaming.** Not a cost judgement — a correctness one.
`_apply_output_ceiling` inspects the *complete* `npc_response` and substitutes a canned reply on a
content-ceiling breach, so streaming tokens as they arrive ships un-moderated NPC text to the
player. The repair retry (2 attempts at `seed + attempt`) and the degradation ladder both re-run the
entire generation, and emitted tokens cannot be un-sent. All ten post-response side effects need the
complete response. `stream_text` also buffers the whole stream into a list before returning, so this
was never a call swap. And the payoff is smaller than it looks: the WS route already fakes it —
`handler.handle()` runs to completion, then `_iter_token_chunks` re-chops the finished string into
words — and the demo client already renders incrementally, so real streaming would change *when* the
first word appears, not *how*. An earlier costing of this as "field ordering plus incremental JSON
parsing" was wrong and is corrected here.

**Deferred: making structured calls honour per-engine temperature.** Not a config edit. There is no
clobbered caller value to restore — `generate_structured` has no temperature parameter — so it is an
ask-gated `LLMStructuredProtocol` change across three adapters, the mock, and every hand-rolled fake
in the suite, and it risks reviving review finding SEV-27, which is why
`STRUCTURED_OUTPUT_TEMPERATURE` exists (dialogue previously ran at "uncontrolled ~0.8"). Logged as
ISSUE-298, with the related finding that three of five engines never read their YAML temperature at
all.

---

## DEC-274: How should the demo stop auto-losing itself three seconds after seeding? — ACCEPTED

**Raised:** 2026-09-07, full codebase+demo review (findings L6-01 ≡ L9-02, CRITICAL, confirmed live)

**The situation.** An untouched demo reaches its LOSE state with zero player input. Measured live:
`battle_resolved … winner iron_legion … loser city_guard … tick 5`, **3 seconds after the seed
completed**; the CONTROLS edge was observable over the API ≤15s later, and the battle re-resolves every
tick forever. The chain is deterministic, not probabilistic:

- `demo_game/seeds/seed.py:900-921` seeds `army_iron_legion` (strength 100) and `army_city_guard_main`
  (strength 60) **already co-located** at `loc_guard_barracks`, both `OCCUPIES … since_tick 0`
- `scheduler/tick_scheduler.py:356` runs `military` in the plain every-tick list, with **no cadence gate**
- `engines/military/military_engine.py:49` calls `resolve_battles(...)` unconditionally each tick
- `demo_game/world_objectives.py:37-38` — `DEMO_LOSE_LOCATION_ID = "loc_guard_barracks"`,
  `DEMO_LOSE_FACTION_ID = "iron_legion"` — the lose target **is** the barracks the seed stages the battle in
- `demo_game/game_end_checker.py:414-416` — other lose conditions **override win**
- `demo_game/pollers/game_end_poller.py:91-95,253-263` — latches exist for bankruptcy and the deadline;
  **none on the legion path**

`TICK_AUTOPILOT_ENABLED` is unset and defaults `True` (`config.py:269`) at a 10s interval; no `.env` or
compose file overrides it for the demo.

This is a **regression** against the 2026-06-03 review's §4 attestation that SEV-11 ("win AND lose
reachable") held — though the attestation was likely wrong when written rather than describing something
that later broke. It is invisible to every gate: `make check` is green and all 1,116 `make test-demo`
tests pass, because they exercise `evaluate_game_end` as a pure function against synthetic
`iron_legion_controls` lists, never against the world the seed actually produces.

**Why this needs a decision.** The three candidate fixes have different meanings, and one of them hides
the problem rather than solving it. Touches seed data and demo balance — a gameplay call, not an
engineering one.

**Options.**
1. **Seed the armies apart** — stage `army_iron_legion` at a marching/staging location so the
   confrontation is something the player's choices *cause*. The honest fix; changes the demo's opening
   fiction.
2. **Give `military` a cadence gate**, as other engines have, so no battle resolves in a world's first
   ticks. Narrow, but leaves two hostile armies sharing a location at t=0.
3. **Latch the legion lose path** in `game_end_poller` the way bankruptcy is latched — arm only after
   `_start_tick + N`. Alone, this **hides** the auto-battle without stopping it.

Not mutually exclusive; (1) plus (2) is defensible. **Recommendation: (1), optionally with (2).**

Whichever is chosen, the regression test must run against the **seed data**, not a synthetic list:
assert `DEMO_LOSE_LOCATION_ID` is not controlled by `DEMO_LOSE_FACTION_ID` in the seeded world at tick 0,
and that no two opposing armies share a location at tick 0.

**Decision:** Option 4 — delete the military engine entirely (T1.2, 2026-09-16). This subsumes (1)
and (2): the engine is gone so battles never run, and `army_iron_legion` is staged at `loc_north_gate`
(not the barracks) so the seed itself cannot pre-stage a conflict. Act 5 of the demo sources its
military beat from the events engine (`evt_21_iron_legion_advance`, `event_type: military`,
`location_tag: barracks`, `faction_id: iron_legion`) rather than from a battle resolution.

The narrative question ("do the armies still meet meaningfully?") is not answered here; that is
demo-side work deferred to Sprint 7. The iron_legion army node and faction remain in the seed so
Sprint 7 can script the confrontation as a player-triggered event rather than an autopilot battle.

**Amendment 2026-09-17 (owner):** the T1.2 wiring left Act 5 non-deterministic — events run every
`EVENT_TICK_INTERVAL` (20) ticks and `evt_21` draws at weight 3/74, so a one-tick advance almost never
produced it. Chosen fix: an optional `template_id` on `POST /v1/admin/batch/event_tick`; the handler
uses that template instead of the weighted draw, an unknown id raises `EventTemplateNotFoundError`
(HTTP 422), and the `max_event_severity` cap still applies. Act 5 calls it via the `ForcedEventTick`
scene. Rejected: narration-only (random/empty beat), `EventFire` world-state prop (no Event node, feed
stays empty), pinned `EVENT_RNG_SEED` (silently breaks on any pool edit), cutting Act 5 (reverses the
2026-09-09 keep-the-beat decision).

**Amendment 2026-09-17, second (owner, T2.4):** the first live run (`make demo-run-live`) showed the forced
`evt_21` was **never** created: `event_handler tick 3: skipping event severity=85 (cap=30)`. The seed offered
`garrick_safe_passage` at severity 70, which equals pacing's `high_severity_quest_threshold`, so story pacing was
suppressed on every tick and capped `max_event_severity` at 30 for the whole demo. Options put to the owner:
forced `template_id` bypasses the cap; a severity-≤30 demo template; change the seed. **Chosen: change the seed**
— `garrick_safe_passage` 70 → 60, in line with its sibling chain quests. The cap still applies to forced templates.
Guarded by `tests/unit/seeds/test_seed_does_not_suppress_story_pacing.py`. Live result at e7d4ba87: ACT 5 creates
`evt_21` at `loc_guard_barracks` (`military`, tick 3) — the live confirmation T1.2 was waiting for. The frozen eval
baseline still holds 70 (ISSUE-352).

---

## DEC-275: Are the ~40 `engines/ports/*` Protocols abstraction or ceremony? — OPEN

**Raised:** 2026-09-07, full codebase+demo review (finding L2-02, HIGH, confirmed)

**The situation.** CLAUDE.md's own DIP rule is: abstract behind a protocol at **2+ implementors or 3+
callers**; below that, inject the concrete class. Mechanically counted, **34 of 44 Protocol classes
(77%) fail that threshold** — most have exactly one implementor and one or two callers. Two are
god-ports (`ChapterGraphPort`, 9 methods, 1 caller; `QuestGenerationGraphPort`, 11 methods, 2 callers).
`TraitReadPort` has **zero** implementors.

That is 39 port files, ~170 Protocol methods and 39 matching `Neo4j*Repository` classes sustaining
polymorphism that is never exercised anywhere in the tree.

**Why this needs a decision.** Collapsing them changes public interfaces with callers outside their
modules — explicitly ask-gated. And there may be a reason the review cannot see: if the ports pre-stage
the planned Kùzu graph-backend swap (`OD-Ship-graph`), they are deliberate, not accidental. **No
DECISIONS entry records such a rationale today, so the current state reads as "rule violated" rather
than "rule consciously waived"** — which is itself the problem, whichever way it goes.

**Options.**
1. **Collapse** each single-implementor/single-caller port into direct injection of the concrete
   `Neo4j*Repository`, per CLAUDE.md's own below-threshold rule. Removes ~30 files. Concrete injection is
   equally testable — constructor injection, still mockable.
2. **Waive**, recording the Kùzu-swap rationale explicitly, so the threshold breach is a documented
   choice with a named future payoff.
3. **Split**: collapse the ports with no plausible second backend (quest, chapter, event) and keep those
   on the graph-swap path.

Relevant to the standing small-model goal only indirectly — but it is the largest "fewer moving parts"
lever the review found.

**Decision:** _pending_

---

## DEC-276: Should the demo seed write `:Schedule` and `HAS_NEED` edges, reviving five engines? — OPEN

**Raised:** 2026-09-07, full codebase+demo review (findings L13-01, L13-02, both HIGH, confirmed live)

**The situation.** Across six live tick advances, 27 engines ran, every `last_error` was null, and **only
6 did any work**. Two of the 17 inert engines have identified root causes, both graph-shape defects in
the seed:

- **No `:Schedule` node or `FOLLOWS_SCHEDULE` edge exists at all** — `routine` returns
  `{'moved': 0, 'skipped': 0}`; `skipped` is 0 too, so its query matched nothing. This also starves
  `mood_contagion`, `proactive_dialogue`, `player_model` and `need_decay`'s satisfier join, all of which
  depend on NPC co-location that `routine` was supposed to produce.
- **28 `:Need` nodes are orphans** — the seed writes a `character_id` *property* but never the `HAS_NEED`
  edge. A complete live relationship census (13 types) contains no `HAS_NEED`. This kills `need_decay`
  and `need_quest_trigger` outright.

The second is partially known as ISSUE-210/213, but scoped there as a cosmetic empty prompt field
(`npc.top_need`). It is not cosmetic: it is two dead engines and four starved ones.

**Why this needs a decision.** Adding edges to the seeded world is seed-data change — ask-gated — and it
is not obviously free: reviving `need_quest_trigger` **increases** the quest-generation LLM amplification
that SEV-03 exists to bound, so ordering matters. It also changes what the demo shows.

**Options.**
1. **Add both** (`FOLLOWS_SCHEDULE` + `HAS_NEED`), reviving `routine`, `need_decay`,
   `need_quest_trigger` and unstarving four more. Land **after** SEV-03 and SEV-08 so the extra LLM load
   is bounded and the frozen-`world_state` bug is fixed first.
2. **Add `HAS_NEED` only** — smaller, fixes ISSUE-210's real defect, leaves the routine/co-location
   system dormant.
3. **Neither** — accept that these engines are dormant in the demo and document it, re-scoping
   ISSUE-210 so it stops reading as cosmetic.

Regardless of choice: **ISSUE-210's severity is wrong** and should be corrected.

**Decision:** _pending_

---

## DEC-277: Which prompt changes are worth the `dialogue_prompt_hash` comparability cost, and when? — OPEN

**Raised:** 2026-09-07, full codebase+demo review (findings L12-11, L12-02, L12-14)

**The situation.** The dialogue system prompt was reviewed for content for the first time. Findings that
require prompt edits — each of which changes `dialogue_prompt_hash` and breaks eval comparability:

- **L12-11 (HIGH):** `facial_expression` and `mood_update` are model-generated with **zero** prompt
  guidance, and `relation_deltas.fear` is omitted from the Output rules (only `trust`/`affection` are
  named). `facial_expression` is player-visible in `demo_game/` **and** judged by evals. The prompt
  instructs 4 of 13 schema fields.
- **L12-02 (HIGH):** Rule 8 (VOICE) and Rule 2 (PLAYER REPUTATION, ALLIED band) pull opposite ways for
  guard/soldier archetypes.
- Plus the deferred set: ISSUE-325 through ISSUE-330.

**And the constraint itself is mis-specified. L12-14 (HIGH):** `dialogue_prompt_hash` hashes the
**entire** `src/npc_engine/prompts/` tree, not just the dialogue prompt — so editing an unrelated prompt
already breaks comparability, while the caution everyone has been observing is simultaneously too broad
(it blocks unrelated prompt work) and misleading (it implies dialogue-only scope).

**Why this needs a decision.** Timing is a judgement call about eval continuity, and it interacts with
the scorer-adequacy repair: all five scorers are currently REFUSED, so **there is no trustworthy
before/after measurement available for a prompt change today anyway**. That argues for batching prompt
edits and paying the comparability cost once, at a moment of your choosing.

**Options.**
1. **Batch and land once** — take L12-11, L12-02 and ISSUE-325–330 together in a single prompt revision,
   accepting one comparability break. Cheapest total cost.
2. **Wait for the scorer layer** — fix scorer adequacy first so the change can be measured, then edit.
3. **Land L12-11 alone now** — it is the only one with a downstream consumer actively guessing
   (`facial_expression` in the demo and evals).

Separately, **re-scoping `dialogue_prompt_hash`** to cover only `prompts/dialogue/` is an `evals/`
semantics change: existing recorded hashes would not reproduce under a narrower scope, so it needs its
own entry and a migration note.

**Note:** SEV-06 (tighten `max_tokens`, add `max_length` to `npc_response`) is deliberately **not** in
this decision — it touches config and schema only, leaves the hash untouched, and is already in the
Fix-now backlog as the free latency win.

**Decision:** _pending_

---

## DEC-278: Is the CI `integration-tests` job required for merge? — OPEN

**Raised:** 2026-09-07, full codebase+demo review (finding L4-03, HIGH; also CR-L06-06)

**The situation.** `make check` is green and **executes zero real Cypher**: 40 of 51 integration tests
skip in the default local environment. A dedicated CI `integration-tests` job now starts a real
dockerized Neo4j and runs `make check-integration-baseline`, which asserts a 34-test execution floor to
stop a silent all-skip reading green. But `check-integration-baseline` is **not** in the `check` target
list, so the local workflow still verifies no Cypher at all.

ISSUE-274 is the symptom already observed: a quest-lifecycle test was red and invisible because
`make check` skips it without services.

**Why this needs a decision.** Whether this is "mitigated in CI, local-only gap" or "fully open" depends
on a fact the review could not determine locally: whether that CI job is a **required** status check for
merge. The answer changes the disposition of L4-03, L4-05 and ISSUE-309.

**Options.**
1. **It is required** → the gap is local-workflow only. Document it, and consider a `make check-full`
   that developers run before pushing.
2. **It is not required** → real-Cypher correctness is unverified on the merge path, and making it
   required is the fix.

Note ISSUE-277: integration tests write to the **live** Neo4j — there is no separate test database — so
"just run them locally" is not a safe answer without that separation.

**Decision:** _pending_

---

## DEC-279: What should be deleted from the engine portfolio? — OPEN

**Raised:** 2026-09-07, full codebase+demo review (findings L10-01, L10-02, L10-03)

**The situation.** A mechanical census of all 35 directories under `engines/` (wired into the scheduler?
reachable from a route? touched by `demo_game/`? exercised by any eval case?) produced **7
delete-candidates**: `clique`, `currency`, `deception`, `mood`, `routine`, `skill`, `succession`. Plus:

- **`currency` is fully vaporware** yet ships its own contract YAML **and** a passing contract test — it
  actively misrepresents shipped capability.
- **`DeceptionEngine` and `SchemingEngine` are dead classes**, unit-tested in isolation, never
  constructed in production. (`SchemeAdvanceTick` is live and distinct — do not delete that.)
- **Five of seven political/social tick engines** (`oath`, `treaty`, `faction_politics`, `player_model`,
  `reputation`) are structurally invisible to the API: routes read the same domain through a separate,
  hand-written graph-service layer instead of the Engine class. Two parallel implementations of one
  domain.

Confirmed duplicates: **`oath` and `treaty` are near-identical** in shape (port/expiry/violation) and
both unreachable from the API. **Partially refuted:** `agenda` + `succession` share real infrastructure
but differ in logic (tally vs. grant), and `faction_politics` is architecturally separate — the brief's
"three engines doing one job" was overstated. **Refuted:** `military` is *not* a no-op stub (see
ISSUE-334) — it is the engine that auto-loses the demo.

Caveat: `routine` appears on the delete list only because it is inert, and it is inert because of a seed
defect (DEC-276), not because it is unwanted. **Resolve DEC-276 before deleting `routine`.**

**Why this needs a decision.** Deleting files is ask-gated, and the review did not check `ROADMAP.md` to
see whether any candidate is pre-wired for a near-term phase.

**Options.**
1. **Delete the unambiguous set** — `currency` (plus its contract and contract test), `DeceptionEngine`,
   `SchemingEngine` — and merge `oath`/`treaty`.
2. **Delete all 7** after checking each against `ROADMAP.md`.
3. **Keep, and document** which are roadmap pre-wiring, so the census stops re-finding them.

Also to decide: **which side of the political-engine duplication is canonical** — the Engine class or the
graph service? Two implementations of one domain is the more expensive problem than any single deletion.

Every inert engine is surface area a model, a prompt, a context assembler and a maintainer all pay for,
so this bears directly on the small-model goal.

**Decision:** _pending_

---

## DEC-280: Two smaller calls — a live demo gate, and the fate of `TraitReadPort` — (a) ACCEPTED · (b) OPEN

**Raised:** 2026-09-07, full codebase+demo review (findings L9-08; L2-01 ≡ L7-05)

**(a) A live demo gate.** The only gate on the scripted demo is `make demo-run ARGS=--dry-run`, which
makes **no API calls**. That is exactly why a demo which dies at ACT 6 (SEV-01) and loses itself in 3
seconds (DEC-274) passed every check. Adding a `demo-run-live` target for the nightly would have caught
both. This brushes against **DEC-224** (retire-a-gate-to-add-one); the review reads it as a new *target*
runnable by the nightly, **not** a new gate inside `make check`, and therefore outside DEC-224's scope —
**please confirm that reading.**

**(b) `TraitReadPort`.** Zero implementors. `engines/ports/trait_read_port.py:9` documents an implementor
"in the graph.repositories layer (slice 2 wiring)"; no such class exists.
`engines/emotion/emotion_updater.py:56,76,152-155` takes `trait_reader: TraitReadPort | None = None`, and
`None` is the only reachable state, so `_get_model_for` always returns the shared model and
`TraitModulatedEmotionModel` is dead code. Nothing in `api/` ever constructs one. DEC-137 (2026-06-19)
deferred this to "slice-2"; ~2.5 months later it has not landed, and per-NPC trait-modulated emotion —
DEC-137's entire point — silently never happens.

Options: **implement** `Neo4jTraitReadRepository` and wire it in `api/dependencies_stores.py`, closing
the loop DEC-137 opened; or **delete** the port, the constructor parameter, the `_get_model_for` branch
and `TraitModulatedEmotionModel`, and log the deferred feature as an issue instead of leaving it as
silent dead code. Either is fine; the current state — a documented feature that cannot execute — is not.

**Decision (a) — ACCEPTED 2026-09-17 (T2.4, Finding R6-04).** The DEC-224 reading is confirmed: this is a new
*target* plus a nightly *report*, not a gate, so no gate is retired for it.
- **Target:** `make demo-run-live` → `scripts/demo_run_live.py`. It reuses `demo_game/runners/run.py` (`DemoRunner`,
  `SCENES`) through two optional hooks (`cache=`, `run(on_scene=)`), so there is still one demo driver. The disk
  LLM cache is replaced by an in-memory recorder that never hits, so every dialogue beat goes over the live API.
- **Assertions:** (1) the run reaches the `outro` scene with no exception and no hang (watchdog, default 1800 s);
  (2) no empty required beat — every dialogue reply (WebSocket and REST) is non-empty, and ACT 5 leaves a
  `military` event at `loc_guard_barracks` in the events feed. Info/skip displays are not required (ISSUE-351).
- **Exit contract:** 0 pass · 1 demo broke · 2 stack unavailable or stale image. Last line
  `DEMO_LIVE=PASS|FAIL|STACK_UNAVAILABLE|STALE_IMAGE acts_reached=N/12 empty_beats=K act5_battle=yes|no`.
- **Placement:** **not** in `make check` (`grep -n '^check:' Makefile` does not list it) — `check` never boots the
  app and must not make every task pay for a stack or hand the loop a failure it cannot repair. It runs in
  `scripts/expand_loop.sh`'s end-of-run report (`report_demo_live`, right after `report_deferred end`, before
  `checkpoint_reports`): rebuild the isolated eval stack at HEAD with `scripts/eval_stack_at.sh HEAD --reset`,
  `make eval-stack-seed`, `make demo-run-live --expect-sha HEAD`. PASS is logged; Docker down or a failed
  rebuild/seed is logged as `stack unavailable`; FAIL, timeout, stale image or crash goes to
  `human_verification.md` as "live demo broke". It always returns 0: it cannot fail a task, move the red-commit
  count, or stop the run. The verdict is read from the `DEMO_LIVE=` line, not make's rc (make exits 2 on any
  recipe failure). Documented in `OVERNIGHT_LOOP.md` → Morning review.
- **Freeze mode is representative:** `docker-compose.freeze.yml` only sets `TICK_AUTOPILOT_ENABLED=false`, and
  every demo scene is request-driven (`/v1/clock/advance` runs the due engines in-request), so the eval stack's
  layering is kept as is.
- **Evidence.** RED — stack built from `a1365cc5^` (011617e2, before T1.1):
  `died in: ACT 6 scene=beat_6_mira_propagated reason=RuntimeError: WS dialogue error for mira_innkeeper: server
  rejected WebSocket connection: HTTP 403` → `DEMO_LIVE=FAIL acts_reached=6/12 empty_beats=1 act5_battle=no`, exit 1
  (five dialogue turns leak all five per-key slots). GREEN — the first run on HEAD **failed**, which is the gate
  working: ACT 5 never fired (severity cap, DEC-274 second amendment), ACT 7's rumor never propagated (two blind
  ticks 6→8 never reached the every-10-ticks gossip run, and the rumor was planted at tick 0 because the scene read
  `current_tick` instead of `tick_id`), and once past ACT 7, ACT 8 posted to an unmounted `/v1/batch/gossip_tick`.
  Fixed in the same task with regression tests (`GossipBoundaryTick`, the clock-key mock, the mounted-route
  conformance test). After the fixes, at e7d4ba87: `DEMO_LIVE=PASS acts_reached=12/12 empty_beats=0
  act5_battle=yes`, 11 dialogue beats, 157-161 s, run both by hand and through the loop hook.

**Decision (b):** _pending_

---

## DEC-282: Overnight-loop pre-flight review before the T programme — four repairs, two accepts
**Date:** 2026-09-09 · **Status:** ✅ ACCEPTED · **Drives:** `scripts/expand_loop.sh`

**Context.** Before greenlighting the T programme's overnight run, the driver and the roadmap were
reviewed for what decays over a multi-week programme rather than what fails tonight. Eleven candidate
defects were raised; five were withdrawn on adversarial re-check and are recorded here so they are not
re-raised. Net change: +24/-4 lines in one file, no new scripts, no new gates, no test churn.

**Withdrawn, with the reason.** (1) *The human-gate mechanism is dead* — true (`check_human_gates.py`
parses zero `#### HUMAN GATE` blocks from this roadmap, and its `TASK_ID_RE` still pins the retired
`EVAL-P` namespace) but harmless: zero gates blocks nothing, and **T0B.2 already reports deferred
tasks at both ends of every run**, which is the visibility that was actually missing. (2) *Flagged
tasks count toward `PhaseEntry.is_done`* — true and by design; same T0B.2 coverage. (3) *"Twelve
self-updating baselines"* — there are **eight** (`grep -oE '^[a-z-]+-update:' Makefile`), and they are
the repo's designed ratchet under a documented rule, not a defect. (4) *`demo-run-live` should block
`make check`* — that is an owner decision of 2026-09-08; relitigating it is out of order. (5) *Sprints
9-10 will not happen on their own* — the roadmap states this itself, in its own block quote.

**(a) The phase boundary launders a regression one task late — REPORT, do not change.**
`run_phase_gate` tolerates a red gate (rc=1 falls through at `expand_loop.sh:484`) and
`seed_gate_baseline` then re-seeds unconditionally, so phase N's unfixed failures become phase N+1's
"pre-existing debt" and `gate_attribution.py` returns `BASELINE_RED` for them forever.
**Suppressing the re-seed was considered and rejected as strictly worse:** a stale baseline makes
phase N's failures reproduce as `NEW` for phase N+1's *innocent* tasks, `gate_confirm.py` re-runs them,
they reproduce (they are real, just not that task's), and three `CONFIRMED` verdicts end the night on
false blame. The behaviour is therefore unchanged; the boundary now logs `baseline: N -> M` and raises
a `flag_for_human` when the baseline grows. Growth is a decision the operator makes with evidence
rather than one the loop makes silently.

**(b) `MAX_RED_COMMITS` becomes a per-run total.** The two `CONSECUTIVE_RED_COMMITS=0` resets on
`TASK_COMPLETE` and `PHASE_COMPLETE` meant the cap measured a streak, not a run: verified against a
simulated `REG OK REG OK REG OK REG` night, the old counter halts **never** and the new one halts at
three. Alternating good and bad tasks were unbounded, which is the shape a long programme actually
produces. The counter keeps its name and is now commented as a per-run total.

**(c) `loop-timeout` stashes join the pile-up guard.** `run_one_task` stashes a timed-out task's
partial work as `loop-timeout <task>` (`:593`) and nothing ever pops it; guard 4 (`:343`) counted only
`loop-auto-restart`, so the other kind accumulated uncounted. One `grep -c` became `grep -cE` over both.

**(d) `UNVERIFIED` ticks get one line in the end-of-run log.** `render_marked` sets `- [x]`
unconditionally and the `UNVERIFIED` suffix is cosmetic — `is_done`, `--phase-done` and `--status`
all count such a task as complete, and the only reader in the repo was a manual grep documented in
`OVERNIGHT_LOOP.md:62`. The run now prints the count and the command. The pattern is `UNVERIFIED (`,
matching the cursor's marker template, so the `[UNVERIFIED:` prose in T0.1's spec is not miscounted.

**(e) ACCEPTED, no change: four in-fence tasks edit `scripts/loop_gates.py`.** T4.2, T10.1, T10.2 and
T12.1 list it in `Files:`, which contradicts Sprint 0's header and T10.2's own "edit with the loop
stopped". The blast radius is bounded: each script is re-invoked fresh, so a bad spec surfaces as a
crashing gate, which reds, which halts at `MAX_CONSECUTIVE_RED_GATES=2` — recoverable and visible.
The alternative (pause-glyph all four) would move four gate-building tasks into a deferred backlog
that already has six items and one owner, which is the worse failure mode.

**(f) ACCEPTED, no change: T12.2 may edit `.github/workflows/ci.yml` unattended.** The skill's halt
table does not cover CI config — CI appears only in `project-harness/CLAUDE.md`'s ask-before list,
which the skill tells the agent to *read*, not to key on — so the realistic outcome is an edit, not a
halt. Accepted on the owner's call; the CI job's required-status question that T12.2 item (2) asks is
worth more than the risk of the edit.

**Verification.** `bash -n` clean; `make check-harness` green; no test in the repo references
`expand_loop.sh`, so the diff adds no failure surface; `tests/unit/harness/test_roadmap_cursor.py`
still fails exactly its two pre-existing T0.0 tests and no others. Each of (a)-(d) was exercised
against real data before sign-off.

## DEC-281: A/B readiness — the measurement unit, two provenance repairs, and the effect-size floor
**Date:** 2026-09-08 · **Status:** ✅ ACCEPTED · **Drives:** `evals/_run_config_hashing.py`,
`evals/run_config.py`, `evals/comparability.py`, `evals/trend_store.py`,
`evals/trend_row_builder.py`, `evals/engine_adapter.py`, `evals/regression_gate.py`, `evals/mde.py`,
`project-harness/ISSUES.md` (ISSUE-336..339)

**Context.** Before committing to a first A/B run, the pipeline was audited end to end. `make check`
is green and none of what follows is visible to it. Four things blocked a trustworthy A/B; all four
are settled here. The plan this records is `~/.claude/plans/what-do-i-still-typed-platypus.md`, and
it is a re-ordering of ROADMAP Sprints 9-10, **not** a new programme — net new code ≈ +15 lines.

**(a) The measurement unit is the case battery. The per-engine probes are excluded.** The A/B
statistic is exact McNemar over paired case outcomes: `paired_stats._binary_pass` reduces a
`CaseStat` to one bit (`stat.passes * 2 > stat.k`), `TrendRow` carries no `dict[str, float]` field,
and `regression_gate` reads only `RateWithCI`/`PairedResult`. A probe's `measure() -> dict[str,
float]` therefore has no consumer at any of those three joints — `probe_runner.main()` prints to
stdout and returns. Wiring probes in is new code in three places, not configuration. Separately, the
probe path has never executed against a live server (every probe test mocks `httpx`) and three
probes are structurally broken; logged as ISSUE-336..339 rather than repaired, per rule 2.

**(b) Split `harness_version` into instrument and case-set versions.** It is currently a content hash
over `evals/cases/**/*.yaml` + `prompts/eval/*.yaml` + `evals/matchers.py`
(`_run_config_hashing.py:98-122`), and `ComparabilityKey = (harness_version, judge_identity)` demands
exact equality. So editing one case file orphans every prior run. This is not theoretical: the two
rows in `evals/trend/trend_v1.jsonl` carry `f22f61a5d877` and `014abac09947` — **the trend store has
never held a comparable pair, and the regression gate has never had a baseline.**

`harness_version` becomes the *instrument* (`matchers.py` + `prompts/eval/`); a new
`case_set_version` becomes the *subject* (`evals/cases/`). Comparability keys on the instrument,
because an instrument change is what genuinely invalidates a comparison — the reason EVAL-P18.1 added
the hash in the first place. Case-set drift is already handled, by `compare.py`'s case-intersection
refusal (`_comparability_error`, `:228-258`). Weakening the hash outright was rejected: it trades a
false negative for a false positive.

**This must land before ROADMAP T17.2.** T17.2 re-authors or retires scorers and T18.1 relabels; both
edit `evals/cases/` and `matchers.py`. Done in the current order, Sprint 9 would change
`harness_version` and orphan its own baseline, and T18.2's re-baseline would hide the break — so the
sprint that costs the most human effort would be the one whose before/after cannot be measured.
Existing recorded hashes will not reproduce under the narrower scope; that is the same migration cost
T20.1 already accepts for `dialogue_prompt_hash`, paid once.

**(c) Record the engine's build identity, not just the client's.** `RunConfig.git_sha` is
`git rev-parse --short=7 HEAD` run locally (`run_config.py:265-271`). The engine's real identity is
`Settings.BUILD_SHA`, served at `GET /health` as `data.version`
(`api/routes/admin/system.py:54-63`) and already compared by `e2e/scripts/boot_check.py:66-76`.
Nothing in `resolve_run_config` calls it. Because the app image is not bind-mounted, a recorded run
can name a tree that never generated its text — the defect class `trend_row_builder.py:72-79`
documents as having once let an arm "claim a SHA it never ran", where the fix was applied only to the
token budget. `RunConfig` and `TrendRow` gain `engine_build_sha` alongside `git_sha`; the two
differing is the signal.

**(d) The detectable-effect floor is ~10pp, and Sprint 9 is sized for kappa only.** Computed with
`evals/mde.py` (`implied_discordance_rate(mde=0.064, n_pairs=78)` → p_d = 0.0407), at n=78 adversarial
pairs the battery detects a **true** effect of 12.1pp at the current kappa 0.530, 10.7pp at the 0.60
publication bar, 7.5pp at 0.849. Detecting 5pp needs ~455 pairs.

Sprint 9 does not close this on its own: `evals/label_adequacy.py:21` states the adequacy gate is
"A count check, not a power analysis (DEC-260)" — floors are 25 minority labels and 10 case clusters
— so every scorer can clear it with these numbers unchanged. Expanding the battery ~6x was rejected:
T18.1 is already the programme's most expensive human step, and because base rates are 0.941/0.968,
adding *easy* cases lowers kappa rather than raising it. Raising kappa is the cheaper lever (0.60 →
0.849 buys what n 78 → 156 buys).

**The accepted cost, recorded so it is not rediscovered: below ~10pp, `no_detectable_change` is
ambiguous — it does not mean "no effect", and any completion note quoting that verdict must say so.**
T18.2's completion note must state achieved kappa per scorer and the resulting MDE; if a scorer the
A/B depends on lands under 0.60, this decision reopens before Sprint 10 spends a prompt revision
against a blind instrument.

**(e) No prompt arm is being built.** `_PROMPT_PATH` and `PROMPT_VERSION` are module-level constants
resolved at import (`prompt_builder.py:32,37`), so one process serves one prompt and two prompt arms
cannot be interleaved. A per-request `prompt_profile` would be net-positive LOC against rule 9 to
serve a use case the 2026-09-08 owner decision already replaced with one batched revision. Sprint 10
is therefore a single **sequential** before/after. Consequence to state in T20.2's completion note:
`compare.py` computes McNemar on any two generation directories and cannot detect that they were not
interleaved, so the pairing assumption rests on the image rebuild being the only change between them.

**Found while auditing, fixed alongside:** `regression_gate` check 1 reads `candidate.guard`, retired
by DEC-243, so `_rate_regressed` short-circuits on `None` (`:89-90`) and one of four regression checks
has never fired. And `mde.RECORDED_KAPPAS` names `refusal_judge`, retired by DEC-269, while omitting
`commits_judge` — so every MDE table `arm_probe_report.print_mde_section` prints is wrong in both
directions. Both are corrections to existing code, not new surface.

**Not decided here:** latency remains outside the A/B. Within a paired interleaved run, model
contention affects both arms equally so *quality* comparisons survive it, but any latency delta stays
confounded by tick load even after Sprint 4's admission control lands. Do not quote a latency A/B.

**Addendum (same session, 2026-09-08).** A third provenance gap surfaced after this entry was
written and is logged as **ISSUE-340** rather than folded in: `RunStatus.provenance` is declared
(`run_status.py:114`) and never written by any code path, so the one re-derived status file in the
tree (`k3_61b01dad_negadv`, DEC-265) is indistinguishable from a live pass. It is not on the critical
path to a first A/B run. Related: `docs/REGRESSION_POLICY.md` documents the `harness_version`
contract part (b) changes — its prose is current but its code sample at line 143 shows a
`select_baseline(harness_version, ...)` signature that no longer matches
`baseline_selection.py:109`. That doc is therefore inside part (b)'s blast radius and updating it is
part of that change, not separate work.

## DEC-283: `make check` runs pytest once, on every core, and the coverage floors read that one run
**Date:** 2026-09-17 · **Status:** ✅ ACCEPTED (user-requested) · **Drives:** `Makefile`
(`test-cov-run`, `test-cov`, `test-cov-evals`, `test-cov-v13`, `test-cov-full-report`), `pyproject.toml`
(`pytest-xdist` dev dep), `scripts/loop_gates.py` (coverage-threshold tripwire)
**Context:** `make check` took ~14 min, ~12 of them in four pytest runs: `test-cov` and
`test-cov-full-report` each ran the full suite, `test-cov-evals` and `test-cov-v13` re-ran slices of
it. All were serial on a 16-core box. Separately, the six `test_main_reconciler_lifespan.py` tests
health-checked and warmed up the **real** dialogue LLM (~7 s each against a local Ollama, ~28 s each
under parallel load); they alone were ~160 s of `test-cov-v13`'s 169 s.
**Decision:** One target, `test-cov-run`, runs `pytest tests/ -n $(PYTEST_WORKERS)` with
`--cov=npc_engine --cov=evals --cov-context=test`. The four coverage targets depend on it and run only
`coverage report` against its data file. The slice floors keep their slice semantics through
`--contexts`: evals counts `tests/unit/evals/` + `tests/unit/scripts/`, v13 counts its five files.
Both lists include `^\Z`, the empty context, which holds module-level lines run at collection.
`PYTEST_WORKERS` defaults to `auto`; `PYTEST_WORKERS=0` runs serial for debugging. The lifespan tests
now stub the LLM probe and turn warm-up and autopilot off.
**Rationale:** Measured parity with the old per-slice runs on the same tree: main 88.06 vs 88.14,
evals 82.76 vs 82.79, v13 89.04 vs 88.33. Without contexts the same floors read 88 and 97, which is
looser. Without `^\Z` they read 45 and 18, which would red for no real reason. Contexts cost nothing
measurable (50.5 s vs 49.7 s under xdist).
**Trade-off:** `^\Z` credits module-level lines imported by *any* test's collection, not only the
slice's. This inflates v13 by ~0.7 pts and cannot mask an untested function body. `--precision=2` is
slightly stricter than pytest-cov's rounding: a total must actually reach the floor, not round up to it.
`make test-cov-v13` alone now runs the whole suite (~50 s parallel), not five files. `loop_gates.py`'s
tripwire widened from `--cov-fail-under` to `--(cov-)?fail-under` so a loop diff that lowers the new
`coverage report --fail-under` is still flagged.
**Also:** `scripts/mypy_evals_ratchet.py` got its own `--cache-dir .mypy_cache/evals`. Sharing
`.mypy_cache` with `mypy src/` made the two runs invalidate each other's entries: `type-evals` took
15.9 s right after `type`, and 1.5 s with its own cache.

## DEC-284: Gossip distortion read-back — CYPHER_BATCH_EVENT_TRUST must read k.distorted_summary
**Date:** 2026-09-18 · **Status:** ✅ ACCEPTED · **Drives:** `src/npc_engine/graph/gossip/gossip_batch_queries.py`, `tests/unit/graph/test_gossip_distortion_read_back.py`
**Context:** CR-L01-01 (review-2026-08/TRIAGE.md), re-verified on 2026-09-08. `CYPHER_BATCH_PROPAGATE_KNOWLEDGE` faithfully writes `k.distorted_summary` on every propagation hop. The read query `CYPHER_BATCH_EVENT_TRUST` then selected `best_event.summary AS summary` — the canonical `:Event` node text — and never read `k.distorted_summary` from the sharer's `KNOWS_ABOUT` edge. Distortion was computed, stored, and thrown away on every read. Every NPC recounted canonical text regardless of how many hops the gossip had travelled.
**Decision:** Add `k` to the first `WITH` clause of `CYPHER_BATCH_EVENT_TRUST` so the edge's `distorted_summary` survives aggregation. Collect it alongside the event: `head(collect(k.distorted_summary)) AS best_distorted_summary`. Return `coalesce(best_distorted_summary, best_event.summary) AS summary` so first-hand witnesses (whose `KNOWS_ABOUT` edge carries no `distorted_summary`) still receive canonical text rather than null.
**What this changes for callers:** Any recorded eval output containing gossip text predates this fix and reflects canonical text; those outputs are no longer representative of what the engine now returns. A/B tests comparing gossip coherence before and after this task will show the mechanic actually working for the first time.
**Rationale:** The write side was always correct; this fix aligns the read side with it. The fallback via `coalesce` is deliberately conservative — it does not invent distortion, it only surfaces what was already written.
**CR-L01-01 closed:** This finding survived two review cycles under a `CR-L*` id that the roadmap never cross-referenced until T5.3. It is now fixed and the regression test in `test_gossip_distortion_read_back.py` pins the correct behaviour going forward.


## DEC-285: T7.1 — Move LLM budget gate into TickScheduler and count per backend call

**Date:** 2026-09-18 · **Status:** ✅ ACCEPTED · **Drives:** `src/npc_engine/scheduler/tick_scheduler.py`, `src/npc_engine/scheduler/tick_budget_guard.py`, `src/npc_engine/scheduler/tick_autopilot.py`, `src/npc_engine/api/dependencies_engines/__init__.py`, `src/npc_engine/main.py`

**Context (Step 2 — wrong entry-point axis):** `TICK_LLM_CALLS_PER_MINUTE_MAX` existed only in the autopilot path. `advance_clock` (the recommended `game_driven` mode per `ENGINES.md §29-31`) called `scheduler.advance()` without any budget guard consultation. In game_driven mode the guard did not exist at all.

**Decision (Step 2):** Inject `TickBudgetGuard` into `TickScheduler` as an optional constructor parameter. `TickScheduler.advance()` calls `_resolve_skip_llm()` — which checks the internal guard — before running tick engines. Both `advance_clock` (game_driven) and `TickAutopilot` (autopilot) reach the scheduler, so both modes now respect the same ceiling without any change to the route or autopilot call-sites. The `TickBudgetGuard` instance is created once as a singleton in `get_tick_budget_guard()` and shared across the scheduler and autopilot so call counts accumulate in a single sliding window. Recording is moved from `TickAutopilot.advance_once()` into `TickScheduler._record_budget_calls()`, which is called after each advance when LLM engines ran.

**Context (Step 3 — wrong-unit axis):** `record_llm_tick()` appended one timestamp per advance call regardless of how many backend calls that advance made. A worst-case tick (84 calls) consumed 1 budget slot. After two such ticks the guard showed 2 of 6 consumed — nowhere near exhausted.

**Decision (Step 3):** Add `record_llm_calls(count: int, *, now: float | None = None)` to `TickBudgetGuard`. The method appends `count` timestamps so each LLM backend call costs one slot. `record_llm_tick()` is kept as a backward-compatible shim that delegates to `record_llm_calls(1)`. `TickScheduler._record_budget_calls()` snapshots `llm_backend_calls_total` before and after the tick body (using `utils.metrics.get_metric_total()`), computes the delta, and records that many slots. `TICK_LLM_CALLS_PER_MINUTE_MAX` already named the unit correctly (`CALLS`); only the guard's docstring required updating from "activations" to "calls".

**What this changes for callers:** `TickScheduler.__init__()` gains an optional `budget_guard` parameter; all existing callers that omit it get the previous behaviour (no budget ceiling). `TickAutopilot.__init__()` is unchanged — it still accepts `budget_guard` for the `should_skip_llm()` check — but `advance_once()` no longer calls `record_llm_tick()`.

**Amendment 2026-09-18 (owner, ISSUE-358):** `TICK_LLM_CALLS_PER_MINUTE_MAX` is an **admission gate**,
not a hard cap. `should_skip_llm()` is checked once, before a tick; a tick admitted with budget left
may make any number of calls, and `_record_budget_calls()` charges them to the window afterwards.
Measured on the eval stack @ `3019b51e`: tick 1 made 12 LLM calls (event_quest 2, need_quest 10)
against a limit of 6. The only in-tick bound is `QUEST_TRIGGER_MAX_LLM_INVOCATIONS_PER_TICK`. The
ceiling therefore throttles the *later* ticks; it does not bound a single tick, and it does not
protect interactive (dialogue) calls. Protecting those — and any future hard per-minute cap — is
T8.1's job, in the LLM-layer gate.

## DEC-286: Loop task sessions run without the ECC session-summary hooks, behind a worktree leak guard

**Date:** 2026-09-18 · **Status:** ✅ ACCEPTED (owner, 2026-09-18) · **Drives:** `scripts/expand_loop.sh`, `scripts/worktree_guard.py`

**Context:** on 2026-09-17 the first task of the night (T3.2) committed `11275ee8` into the primary
checkout (`remediation-2026-08`) instead of the loop worktree. Its transcript shows the cause: the
everything-claude-code plugin's `session:start` hook injected the latest session summary from
`~/.claude/session-data/`, written by the owner's interactive session in the primary checkout
(`**Worktree:** ...\NPCSystem`, `**Branch:** remediation-2026-08`, absolute file paths). The unattended
session `cd`'d there for every command, including the commit. Later tasks read summaries written by loop
sessions and stayed put, so only the first task leaked. It also leaks the other way: interactive sessions
start with the loop's summary. The loop branch then carried T3.2's tick (from T3.3) without the deletion,
and nothing noticed until the morning review; `preflight_worktree` only checks where the loop *starts*.

**Decision:** (1) `preflight` exports `ECC_DISABLED_HOOKS=...,session:start,stop:session-end` (the
plugin's documented switch), so task sessions neither read nor write session summaries. (2)
`run_one_task` snapshots HEAD and a `git status` fingerprint of every *other* worktree before the
session (`worktree_guard.py snapshot`) and compares after it (`check`). Any change flags for a human
and HALTs the run.

**Trade-off accepted:** the guard cannot tell a leak from the owner's own interactive commit or edit in
another worktree during a task, so interactive work in the primary checkout while the loop runs will
halt it. The flag text says so; restarting the loop is the remedy. Chosen over detection-only and
issue-only (owner, 2026-09-18).

## DEC-287: Integration tests for uncovered repository methods run against the eval-stack Neo4j

**Date:** 2026-09-21 · **Status:** ✅ ACCEPTED (T11.3) · **Drives:** `tests/integration/test_*_repository_integration.py`

**Context:** T11.2 identified 54 repository methods with no unit test that can fail and no integration-test
path. T11.3's spec requires integration tests run against a real, disposable Neo4j — not the developer's
live database (ISSUE-277). Two options existed: (1) a separate test database, or (2) the eval stack's
Neo4j (bolt://localhost:7688, `npcsystem-eval` compose project), which already exists for live checks
and is wiped with `--reset`.

**Decision:** Integration tests for repository methods use the eval-stack Neo4j exclusively, identified
by `NEO4J_URI=bolt://localhost:7688`. Tests skip when any of `NEO4J_URI`/`NEO4J_USER`/`NEO4J_PASSWORD`
is **unset** — there is no port guard, so `make check` is free of Neo4j I/O only because it runs without
those exports. The `make check-integration-baseline` gate enforces a floor of executed tests (100 since
2026-09-21) to prevent silent all-skip passes. T12.2 records whether the CI `integration-tests` job gates merge.

**Corrected 2026-09-21 (post-loop review):** the original text claimed a skip when the URI "points to the
default port (7687)". No such guard exists, and none is added: CI's `integration-tests` job runs these
tests against its own compose Neo4j on 7687. Exporting `NEO4J_*` at the developer's live database and
running `make check` or `make test-integration` writes to it — the pre-existing, suite-wide ISSUE-277
hazard. Point the exports at the eval stack only.

**Trade-off accepted:** the eval stack must be built before integration tests run, adding ~3-5 minutes
to the setup. The alternative (mocking Neo4j) was rejected because mocks cannot detect Cypher regressions,
which is the entire point of these tests (T11.2/T11.3 motivation).

## DEC-288: `integration-tests` CI job is a required status check for merge on `main`

**Date:** 2026-09-21 · **Status:** ✅ ACCEPTED (owner, 2026-09-17) · **Drives:** `.github/` (branch-protection — applied by owner, not a repo file), `tests/integration/`

**Context:** T11.3 added 56 integration tests that execute real Cypher against the eval-stack Neo4j (`bolt://localhost:7688`). These tests skip silently under the default `make check` (which runs without Neo4j) and are only exercised when the eval stack is running. The question for T12.2 is whether the tests ever run in CI and whether a failing integration test can block a merge — i.e., whether "no real Cypher in `make check`" is a local-only gap or a permanent blind spot.

**Decision:** The owner made the `integration-tests` CI job a **required** status check for merges to `main` on 2026-09-17. That is a GitHub branch-protection setting applied by hand and not tracked in any repo file. T12.2 records it here so future maintainers can answer the question "does CI enforce Cypher correctness?" without checking the GitHub branch-protection UI.

**Rationale:** Making the job required closes the gap: a Cypher regression in a repository method now fails CI before merge, not silently after deployment. The `make check` shortcut (no Neo4j, fast CI path) remains available in the `check` target itself; only the additional `integration-tests` job is required.

**What this does NOT change:** `make check` still runs without Neo4j. The integration tests remain in `tests/integration/` and are skipped unless `NEO4J_*` are set.

**Corrected 2026-09-21 (post-loop review):** the original text said the tests skip unless the URI is the eval
stack's 7688. They skip only when `NEO4J_*` is unset, which is why the gap is closed: the CI job sets
`NEO4J_URI=bolt://localhost:7687` against its own compose Neo4j (`.github/workflows/ci.yml`), so T11.3's
tests do run in CI. Its `check-integration-baseline` is still a ratchet over a known-failing allowlist,
not a zero-failure gate.

## DEC-289: `GET /readiness` stays public alongside `GET /health`; the auth rule names both

**Date:** 2026-09-24 · **Status:** ✅ ACCEPTED (owner, 2026-09-24) · **Drives:** `project-harness/CLAUDE.md` (auth rule), `src/npc_engine/auth/middleware_helpers.py` (`is_public_path`), `tests/unit/api/test_create_app_auth_wiring.py` (`_EXPECTED_PUBLIC`)

**Context:** CLAUDE.md's strict rules said "Auth on every route except `GET /health`", and T12.1's spec said the same. The code has always exempted `/readiness` too (`is_public_path`), and `test_public_route_set_is_pinned` records both as the current public surface. The conflict was logged as ISSUE-368 with two ways out: gate `/readiness`, or amend the rule and record a DEC. Orchestrator probes may depend on it being reachable without a key.

**Decision:** Keep `/readiness` public. The rule now reads "Auth on every route except `GET /health` and `GET /readiness`". No code changes; `_EXPECTED_PUBLIC` already holds both paths.

**Rationale:** `/readiness` is the dependency-aware sibling of the liveness probe and returns only `{"status": "ready"|"degraded", "llm": "ok"|"unreachable"}`. An orchestrator needs it before it can hold a credential, and gating it would be a public-interface change for a route that leaks nothing beyond that.

**What this does NOT change:** The other exempt classes CR-L05-06 lists (`/setup/*`, `/docs`/`/redoc`/`/openapi.json`, `/dashboard/*`) are untouched, as is the wording of the same rule in `docs/` and `.claude/skills/npc-coding-principles/SKILL.md` (ISSUE-372). ISSUE-369 stays open.

## DEC-290: `expand_loop.sh` runs `main` only when executed, so tests can source it

**Date:** 2026-09-24 · **Status:** ✅ ACCEPTED (owner, 2026-09-24) · **Drives:** `scripts/expand_loop.sh`, `tests/unit/scripts/test_expand_loop_execution_error.py`

**Context:** ISSUE-370 needed a unit test for a change in `run_one_task`, but `expand_loop.sh` called `main` unconditionally on its last line, so sourcing it started the loop. Nothing in `tests/` covered the script before this.

**Decision:** The final call is now `if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then main; fi`. A test sources the script, stubs `run_claude_session`, `flag_for_human` and `log`, and calls `run_one_task` directly.

**Rationale:** Behaviour is identical when the script is executed. Without the guard, the first test run started the real `main`; it stopped only because the new test file had left the tree dirty, so it was a near miss for an accidental live loop launch.

**What this does NOT change:** the loop's preflight, gates, lock handling or frozen-path list (`scripts/expand_loop.sh` stays frozen for unattended sessions).

## DEC-291: `test_revived_engines_do_work` pins the world clock with a direct Neo4j write

**Date:** 2026-09-24 · **Status:** ✅ ACCEPTED (owner, 2026-09-24) · **Drives:** `tests/integration/test_revived_engines_do_work.py`

**Context:** ISSUE-371: the routine test's outcome depended on where earlier runs left the persisted world clock. `POST /v1/clock/advance` only steps time forward, and no public route sets `time_of_day`.

**Decision:** Before advancing, the test writes `WorldState.time_of_day = 'morning'` on the eval stack through the Neo4j driver, and skips with a reason when there are no `FOLLOWS_SCHEDULE` edges or no `WorldState` node. `morning` was chosen because every seeded routine NPC has a different target in the following slot, so at least one move is guaranteed whatever their prior placement.

**Rationale:** The write is test-only and targets the eval stack (`bolt://localhost:7688`), never the default Neo4j (ISSUE-277). No production API is added for it.

**What this does NOT change:** `src/` and the public API. `routine.moved` remains a weak signal, because scheduled NPCs are reset to `loc_temple` after every advance (ISSUE-373), so the test asserts a counter and not a persisted location.

## DEC-292: `llm_tokens_in_total` now counts the system channel; `llm_backend_latency_seconds` is a histogram

**Date:** 2026-10-20 · **Status:** ✅ ACCEPTED (owner pre-approved, T16.2) · **Closes:** ISSUE-318, ISSUE-319 · **Drives:** `llm_metrics.py`, `llm_client.py`, `utils/metrics.py`

**Context:** DEC-273 introduced `llm_tokens_in_total` and `llm_backend_latency_seconds`. Two defects surfaced in the L9 review: (1) `llm_tokens_in_total` counted only the user/human prompt channel, omitting the ~4,245-token static system prompt — a 4.3× under-count that makes every prompt-budget calculation wrong. (2) `llm_backend_latency_seconds` was a count/sum/min/max summary with no histogram buckets, so no p50/p95 was derivable — the 3–7 s dialogue budget is a percentile claim the metric could not evaluate.

**Decisions:**

1. **Token counting change (ISSUE-318).** `llm_tokens_in_total` is redefined to count **both the prompt and the system channel**. A new `record_llm_input_tokens(prompt, system, labels)` function in `llm_metrics.py` owns this; `DialogueLLMClient` calls it for both `generate_response` and `stream_text`. Callers that read historical `llm_tokens_in_total` values will see a step-change upward; no migration of stored metric snapshots is attempted — in-process metrics reset on restart.

2. **Latency histogram (ISSUE-319).** `llm_backend_latency_seconds` moves from `observe_metric` (summary) to `observe_histogram_metric` (histogram) with `LATENCY_BUDGET_BUCKETS = (0.5, 1.0, 2.0, 3.0, 5.0, 7.0, 10.0, 15.0, 30.0)`. Boundaries straddle the 3 s and 7 s budget points so a breach is visible at `le="5.0"` without arithmetic. `llm_backend_load_latency_seconds` stays a summary — its signal is `min` (the eviction detector), not a percentile.

**What this does NOT change:** the load-latency metric, the Prometheus export format (in-process only), or the public API. Downstream callers reading `"observations"."llm_backend_latency_seconds"` will find nothing; they must read `"histograms"."llm_backend_latency_seconds"` instead.

## DEC-293: `harness_version` split — instrument hash only; `case_set_version` tracks the subject
**Date:** 2026-10-20 · **Status:** ✅ ACCEPTED (owner pre-approved T16.3, DEC-281 (b)) · **Drives:** `evals/_run_config_hashing.py`, `evals/run_config.py`, `evals/comparability.py`, `evals/trend_store.py`, `evals/trend_row_builder.py`, `docs/REGRESSION_POLICY.md`

**Context.** `resolve_harness_version` hashed `evals/cases/**/*.yaml` + `prompts/eval/*.yaml` + `evals/matchers.py` into one value, and `ComparabilityKey = (harness_version, judge_identity)` compared for equality. Editing one case file therefore made every prior run incomparable. The two rows in `evals/trend/trend_v1.jsonl` carry `f22f61a5d877` and `014abac09947` — the trend store has never held a comparable pair and the regression gate has never had a baseline to select. This is the T16.3 delivery of DEC-281 (b).

**Decision.** `harness_version` is narrowed to the *instrument* only: `prompts/eval/*.yaml` + `matchers.py`. A new `resolve_case_set_version(cases_dir)` hashes `evals/cases/` and its result is stored in `RunConfig.case_set_version` and `TrendRow.case_set_version`. `ComparabilityKey` is unchanged in shape (`harness_version` + `judge_identity`), keying on the instrument because an instrument change is what genuinely invalidates a comparison. Case-set drift is already handled by `compare.py`'s case-intersection refusal.

**Migration cost.** Existing recorded hashes will not reproduce under the narrower scope: the two pre-existing rows (`f22f61a5d877`, `014abac09947`) were generated with cases folded into `harness_version` and are therefore incomparable with any run generated after this change. This is the same one-time cost DEC-281 (b) noted T20.1 accepts for `dialogue_prompt_hash`. Both existing rows were already mutually incomparable before this change (different harness_version), so the net loss is zero comparable pairs.

**What this does NOT change.** `ComparabilityKey`'s shape and fields. The `select_baseline` and `is_comparable` logic. The case-intersection check in `compare.py`. `TrendRow` serialisation — `case_set_version` defaults to `""` so old rows still parse.

## DEC-294: Record engine's build SHA alongside client's git SHA for stale-image detection
**Date:** 2026-10-20 · **Status:** ✅ ACCEPTED (owner pre-approved T16.4, DEC-281 (c)) · **Drives:** `evals/engine_adapter.py`, `evals/run_config.py`, `evals/trend_store.py`, `evals/trend_row_builder.py`

**Context.** `RunConfig.git_sha` is `git rev-parse --short=7 HEAD` run on the machine driving the eval. The engine's own identity is `Settings.BUILD_SHA`, served at `GET /health` as `data.version`. Because the app image is not bind-mounted, a recorded run can name a tree that never generated its text. `trend_row_builder.py` documents this class of defect: a 2026-08 arm "claimed a SHA it never ran". The fix there applied only to the token budget; the general case was logged as DEC-281 (c).

**Decision.** Add `fetch_build_sha(base_url, api_key)` to `engine_adapter.py` — reads `data.version` from `GET /health` (public endpoint, no auth) and returns None on any failure. `RunConfig` gains `engine_build_sha: str | None = None`; `resolve_run_config` calls `fetch_build_sha` via an injectable `fetch_build_sha_fn` defaulting to the engine at `EVAL_BASE_URL`. `TrendRow` gains `engine_build_sha: str | None = None` read from the run's `meta.json` config block by `_variant_fields`. Both fields default to None for backward compatibility.

**Non-fatal by design.** An unreachable `/health` records None rather than blocking the run. The two fields differing is the stale-image signal downstream; a row with `engine_build_sha=None` is a row where the check could not be performed — distinguishable from a confirmed match.

**Downstream consumers.** `git_sha` is read by `_variant_fields` (trend row, attribution). `engine_build_sha` is also read by `_variant_fields` (same path) and written into `TrendRow` for the same attribution purpose. No comparability logic reads either field; ComparabilityKey is unchanged.

**What this does NOT change.** `ComparabilityKey`. The `select_baseline` and `is_comparable` logic. The case-intersection check in `compare.py`. LOC delta: +10 non-test lines in `evals/`; justified as the attribution the A/B rests on (rule 9).

## DEC-295: `resolve_run_config` digest defaults changed from live-network to explicit sentinel
**Date:** 2026-10-20 · **Status:** ✅ ACCEPTED (owner pre-approved T16.6) · **Closes:** CR-L15-01 · **Drives:** `evals/run_config.py`, `evals/generate_runner.py`, `evals/paired_arms.py`

**Context.** `run_config.py:368-370` defaulted `fetch_generation_digest`, `fetch_judge_digest`, and `fetch_ollama_version_fn` to live network calls via `engine_adapter` when no injector was provided. Unit tests and CI that omit these injectors therefore attempted a real socket connect; `tests/unit/conftest.py` blocked the connect, `fetch_model_digest` swallowed the `NetworkAccessInUnitTestError` and returned None, and `_require_digest` raised `ModelDigestUnavailableError`. A run config could never be resolved in a unit test without explicit injection. This is CR-L15-01 from the 2026-08 review, re-verified live on 2026-09-08.

**Decision.**

1. **Sentinel instead of live network.** The defaults for `fetch_generation_digest` and `fetch_judge_digest` are changed to `_sentinel_digest` — a module-level function that returns `UNKNOWN_DIGEST` without opening a socket. The default for `fetch_ollama_version_fn` is changed to `lambda _u: None`. No unit test can now silently reach the network via these paths.

2. **`UNKNOWN_DIGEST` vs `None`.** An uninjected digest records `"UNKNOWN_DIGEST"` (a non-None string), not `None`. `None` means the field was not populated (backward-compat default for old rows). `UNKNOWN_DIGEST` means the digest was deliberately not fetched — an explicitly unknown attribution, not a missing one. Downstream analysis can filter on this sentinel; it cannot distinguish a silent `None` from a broken fetch.

3. **Explicit `None` from an injector is still fatal.** `_require_digest` still raises `ModelDigestUnavailableError` when an explicitly-provided fetcher returns `None` (R2.1). The sentinel path is only for the uninjected case.

4. **Production callers inject explicitly.** `generate_runner.run()` and `paired_arms.run_paired()` — the two production callers that run against a live Ollama — now pass `engine_adapter.fetch_model_digest` and `engine_adapter.fetch_ollama_version` explicitly, preserving their live-attribution behaviour.

**What this does NOT change.** `ModelDigestUnavailableError` semantics for explicit injectors. `RunConfig` field types (`generation_model_digest: str | None` stays — `None` is kept for backward compat with old rows). The `_require_digest` guard. LOC delta: approximately +36 non-test lines across `evals/`; the sentinel buys the safety invariant that no unit test can silently reach the network for digest resolution.

## DEC-296: Primary development and eval surface is text-first
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner, decision session 2026-10-21) · **Resolves:** REVIEW_2026-10-21 §7.3, end-goal A1

**Question.** What is the primary surface for development and eval?

**Decision.** Text-first. The main loop is an API/WS transcript runner plus a CLI, producing diffable output. The Unreal MetaHuman demo (`../DemoGame`) is the showcase.

**Rejected.** *pygame stays primary*: evaluation stays GUI-bound, and the 12.8k interactive-only LOC stays live. *Both first-class*: two clients to keep in step with every contract change, which loses on simplicity.

**Owner notes.** None.

## DEC-297: Shrink `demo_game/` to the scripted runner, the seeder and a text client
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner) · **Resolves:** REVIEW_2026-10-21 D3 / T13.1, §7.3, §4.2; subsumes theme T6

**Question.** With text-first chosen (DEC-296), what happens to the pygame `demo_game/`?

**Decision.** Keep the scripted runner (`make demo-run`, ~5.2k LOC), the seeder (`make demo-seed`, ~4.9k) and a thin text client. Delete the interactive UI: `ui/`, `pollers/`, `graph_panel/`, `workers/` and the interactive-only root modules (~12.8k LOC). This makes T13.1's census and the D3 keep-list moot. T13.1/T13.2 are replaced by a deletion phase, and their ⏸️ flag is removed. That takes the three synchronised records (§5.2 item 8), which DEC-312 pre-approves.

**Rejected.** *Keep the UI behind an owner keep-list (D3-B)*: the kept UI still costs maintenance on every contract change. *Keep it all*: 21.6k LOC and 18 copy-pasted pollers stay, and T13 stays blocked.

**Owner notes.** None. In DEC-315 the owner also placed this shrink first in the sequence.

## DEC-298: The engine repo owns the Unreal integration contract
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner) · **Resolves:** end-goal A3(a); REVIEW_2026-10-21 §7.2 (`check-api-stability` duplicate), §8.2 (`check-api-contract` never fired)

**Question.** What is the contract between the engine and the Unreal client?

**Context (DemoGame survey, 2026-10-21).**
- UE 5.8, its own repo.
- `NpcEngineClient` is a standalone game module with 14 hand-written USTRUCTs. 23 gameplay files consume it through `INpcDialogueService`/`INpcQuestService`.
- DemoGame already keeps a hand-curated `docs/openapi.json` with a field-presence gate (`Scripts/check_contract_sync.py`). It has drifted: the 5 `/v1/quest/*` routes the client calls are missing.
- The WS protocol exists only as prose (`docs/ENGINE_CONTRACT.md` §3.3).
- DemoGame DEC-001: the game and engine version independently and meet only at the REST/WS contract.

**Decision.**
- The engine repo commits `contracts/openapi_v1.json`, dumped from the live `app.openapi()` and covering every route the client calls, quest routes included.
- It also commits a JSON Schema for the WS dialogue frames (`token`/`done`/`error`/`proactive_line`).
- `make check-api-contract` becomes type-level and reds on a breaking diff.
- DemoGame's `check_contract_sync.py` is repointed to the engine's file instead of its hand copy. That edit is in the DemoGame repo, outside this repo's loop.
- The C++ structs stay hand-written.

**Rejected.**
- *Status quo, tightened*: a hand copy of the API kept away from the code that serves it; it has already drifted once.
- *Generated C++ client*: a codegen toolchain (raw vs OkEnvelope shapes, bytes, nullables) for only 14 structs; 3–5 days of work that replaces working code.
- *In-repo UE plugin*: reverses DemoGame DEC-001, and this repo's gates cannot build UE 5.8 C++.

**Owner notes (verbatim, first ask).** "checkout demogame in my hackathons folder, parent folder to the npc system: then reask the question with pros and cons in long term stability ,feature expansion, maintainaiblity, and short term effort". On the re-ask, the owner picked the engine-owned contract.

## DEC-299: One dialogue response model for HTTP and WS, on the same path the evals drive
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner) · **Resolves:** REVIEW_2026-10-21 §7.1 (f), §7.2 (3 default payloads); theme T7 (dialogue-output seam)

**Question.** HTTP and WS dialogue payloads differ: WS hand-picks fields at `api/routes/dialogue/dialogue_ws.py:185-192` and drops `learned_facts`/`memories_recalled`. Should they be unified?

**Decision.**
- Unify into one model. The WS `done` frame's `data` is exactly the HTTP `DialogueResponse`.
- The two models at `engines/dialogue/dialogue_models.py:104-133` and `:136-164` collapse to one, and the WS whitelist is deleted.
- A new output field then costs one model edit plus the prompt.
- Changing WS breaks no client today, because Unreal's WS client is built but not wired (DemoGame `WsClient.cpp:10`).
- **Binding corollary from the owner's note:** the primary eval (DEC-301) must drive the same public HTTP/WS routes Unreal calls. It must not call internal functions or use a different code path.

**Rejected.** *Leave it*: two contracts, and 4–6 edits per new output field.

**Owner notes (verbatim).** "unify into one single model: the goal is for http used by unreal to cal exactly my engine and behaviour i have when testing eval etc"

## DEC-300: Contract versioning is additive-only, with a `contract_version` field
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner) · **Resolves:** end-goal A3(c)

**Question.** What is the versioning policy for breaking contract changes?

**Decision.** Only optional fields may be added. A breaking change, such as removing, renaming or retyping a field or route, bumps `contract_version` and needs a DECISIONS entry. `contract_version` is served in `GET /health` and on every response. The Unreal client already ignores unknown fields and defaults missing ones (`NpcEngineJsonUtils.cpp:20,36`), so additive changes are free for it.

**Rejected.** *Semver'd contract file with a `/v2` prefix*: more formal than one client needs. *None*: breaking changes would reach Unreal silently, which fails end-goal 4.

**Owner notes.** None.

## DEC-301: The primary eval is deterministic pillar assertions over HTTP/WS transcripts
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner) · **Resolves:** REVIEW_2026-10-21 D5, D2 (deterministic half); theme T2

**Question.** What does "eval" primarily mean?

**Decision.**
- A scripted scenario runner drives the public routes (DEC-299) against the live stack with the real LLM.
- It writes a diffable JSONL transcript: every request, response and graph read.
- It asserts each pillar as an API or graph fact:
  - FEEL: an emotion change after an event;
  - REMEMBER: a non-zero relation delta, and a Memory node after consolidation;
  - GOSSIP: `distortion_level > 0` at hop 2;
  - WORLD: NPCs at their seeded locations;
  - DETERMINISM: compares non-empty tables.
- LLM-dependent assertions use N-of-M repeats.
- It is expected to go red today (§4). That is the point.

**Rejected.** *Harden `demo-run-live` only*: it stays tied to the 12-act demo narrative and the pygame-era beats.

**Owner notes.** None.

## DEC-302: Repair the judged LLM-scorer layer (D2-A); the review recommended retiring it
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner; reaffirms the 2026-09-08 keep) · **Resolves:** REVIEW_2026-10-21 D2, §5.1; theme T8

**Question.** Repair, retire or freeze the judged layer?

**Decision.** Repair (Sprint 9 as sketched).

**Consequences for the roadmap builder.**
- At least 60 new human fail verdicts are owner labour the loop can never do: +18 tone, +17 affirms, +25 commits.
- Failure-designed cases must be authored, and there are 5 harness fixes (§5).
- T17.1 detailing is still due **2026-10-27**.
- `test_label_adequacy.py:70-89` must be rewritten (pre-approved in DEC-312).
- The frozen-path check must land before any eval-touching task (DEC-309).
- `check-base-rate`/`check-dead-keywords` stay in `make check` (C8 declined, DEC-310).
- The parked "quest slot-fill LLM deletion" stays parked until Sprint 9 lands.
- Kappa thresholds still apply after adequacy: affirms (0.530) would be RESTRICTED and commits (0.308) HIDDEN (`docs/SCORER_TRUST_POLICY.md:22-24`).
- The judged layer is secondary to DEC-301, which remains the primary eval.

**Rejected.** *Retire (D2-B, the review's recommendation)*: the owner keeps the goal of a quantitative dialogue-quality score for studios. *Freeze (D2-C)*: dead weight with no path forward.

**Owner notes.** None.

## DEC-303: Expansion seams — fix the emotion-model registry and the node-label declarations; record the rest as by-design
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner) · **Resolves:** REVIEW_2026-10-21 §7.1 (a, b1, e), §7.2 (labels); ISSUE-315, ISSUE-362; theme T7

**Question.** Which expansion seams are fixed now?

**Decision.**
- **Fix now.** These two seams are fixed:
  - **Emotion-model registry shape (ISSUE-362):** the protocol signature gains the NPC id and traits, and the factory is no longer zero-arg. This seam is on the Unreal contract path (`emotion`, `facial_expression`).
  - **Node labels declared in 4 places** (`title.yaml:3`, `generic_graph_utils.py:22-30`, `schema_bootstrap.py:22-30`, `graph/infra/labels.py:12-19`): consolidate to one declaration.
- **Record as by-design, with their cost.** These two stay as they are:
  - Tick-engine registration (4 files / 9 edits, guarded by `_assert_every_engine_slot_wired`): ISSUE-315 closes as by-design.
  - The token budget derived from `OLLAMA_CONTEXT_LENGTH` (`config.py:162,355-374`): swapping the backend leaks Ollama, and that cost is accepted. This does **not** close ISSUE-209/297, the `.env.example` budget defects, which stay KEEP under theme T3.
- The dialogue-output seam is resolved by DEC-299.

**Rejected (not selected).** The token-budget seam and tick-engine registration (see above).

**Owner notes.** None.

## DEC-304: Issue-triage bar is the hybrid (D1-C)
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner) · **Resolves:** REVIEW_2026-10-21 D1, §6

**Question.** Which bar decides which issues stay open?

**Decision.** Keep the 24 KEEPs. Fold LOOSE-KEEPs into the themes that will touch that code anyway. Because of DEC-302, that now includes the ~30 eval-layer LOOSE-KEEPs, which fold into T8 (judge repair) instead of being closed. Close the rest as "not scheduled", and re-log them if they bite. Executed by harness cut C3 (DEC-310).

**Rejected.** *Proposed bar (D1-A)*: it would close eval debt that DEC-302 needs. *Loose bar (D1-B)*: 91 open, and the ledger stays unprioritised.

**Owner notes.** None.

## DEC-305: Unbundle T20.1 and the rule-17 renumber from the batched Sprint 10 revision
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner) · **Resolves:** REVIEW_2026-10-21 D8; `ROADMAP.md:2421-2423`

**Question.** Should T20.1 (prompt-hash scope) and the rule-17 renumber wait for "one batched revision after Sprint 9"?

**Decision.** Unbundle them. Both become loop-runnable now. The prompt hash is not in `ComparabilityKey` (`evals/comparability.py:30-55`), so neither change orphans a baseline.

**Rejected.** *Keep bundled*: both would wait on the owner's 60+ labels for no technical reason.

**Owner notes.** None.

## DEC-306: Rule 11 — rewrite its trigger; build no `available_interactions` producer
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner) · **Resolves:** REVIEW_2026-10-21 D8 #2, §5 (T19.2 Rule 11)

**Question.** Rule 11's trigger reads `available_interactions`, which nothing produces (`system_v1.yaml:181`). Should something build a producer, or should the trigger be rewritten?

**Decision.** Rewrite the trigger to fire on context the prompt already carries (an active quest, a trade-capable NPC), and keep the rule's body. It is the only trigger guidance for `propose_trade`/`claim_completion`. This is a prompt-only edit, in line with rule 8.

**Rejected.** *Build a producer*: new code, a new context slot and probably a new contract field.

**Owner notes.** None.

## DEC-307: The dialogue-prompt hash set is all four inputs
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner) · **Resolves:** REVIEW_2026-10-21 D8 #1; T20.1 (`prompt_builder.py:37-40`, `evals/_run_config_hashing.py:148-167`)

**Question.** Which files does T20.1 hash as the dialogue prompt?

**Decision.** `system_v1`, `system_state_v1`, `moderation/content_ceiling_v1` and `llm_config` `prompt.version`.

**Rejected.** *System prompts only*: a moderation-ceiling edit would change behaviour without moving the hash. That is the unrecorded-move defect class (`38144fa3`, `ffd0ca7f`).

**Owner notes.** None.

## DEC-308: Ticked-but-unmet tasks — un-tick T16.1, T16.4 and T15.4; waive T7.5
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner) · **Resolves:** REVIEW_2026-10-21 D9, §3.2; theme T12

**Question.** Should the 4 tasks ticked without meeting their Done-when be un-ticked or waived?

**Decision.**
- **Un-tick** these three, and rerun them on the working stack:
  - T16.1: re-measure; DEC-273's numbers were copied from 09-07;
  - T16.4: the stale-image demonstration;
  - T15.4: a live GET.
- **Waive T7.5** in its tick note. The encoder warm-up landed. The residual 2.63x against a ≤2x target is carried into theme T4 (LLM budget and latency).

**Rejected.** *Un-tick all four*: T7.5 would duplicate the T4 work. *Waive all four*: three claims would stay unmeasured even though measuring them is now cheap.

**Owner notes.** None.

## DEC-309: Loop frozen-path protection — run the diff check on task sessions; no deny rule
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner) · **Resolves:** REVIEW_2026-10-21 D6, D4 #3; theme T10

**Question.** How is the loop stopped from writing frozen paths (for example, a fabricated `human_verdict` in `evals/calibration/`) while it runs under `--dangerously-skip-permissions` (`scripts/expand_loop.sh:92`)?

**Decision.** Keep the flag. Extend `scan_fix_diff`'s frozen-path check (`expand_loop.sh:506`, autofix-only today) to every **task** session's diff. On a hit, restore the change and halt. There is no settings deny rule. This must land before any eval-touching task enters the fence, which matters more now because DEC-302 makes the human labels ground truth.

**Rejected.** *Flag + diff check + deny rule (the review's recommendation)*: the owner chose the single mechanism. The known gap is that a bad write happens first and is reverted afterwards. *Drop the flag for an allowlist*: any missed tool halts an unattended night.

**Owner notes.** None.

## DEC-310: Harness cuts approved — C1–C4, C7, C9–C12, C14
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner) · **Resolves:** REVIEW_2026-10-21 D7, §8.4; theme T11

**Question.** Which of the proposed harness cuts C1–C14 are approved?

**Decision.** These are approved:
- C1: archive ROADMAP Sprints 0–8;
- C2: split DECISIONS into a live file and a history file;
- C3: apply the DEC-304 triage;
- C4: archive the one-off review/plan files;
- C7: merge `check-ledger-ids`/`check-cited-reports`/`check-ceiling-baseline`, and delete `check-api-stability` (ISSUE-269), so `check-api-contract` is the single contract gate per DEC-298;
- C9: delete the fence-snapshot tripwire test;
- C10: stop committing night-shift reports and drop the pasted coverage rows;
- C11: delete `continue.md`, `fix-next.md`, `fix-parallel.md` and `full-review.md`;
- C12: delete the 20 unreferenced Makefile targets and `type-ratchet`, and fix or delete HARNESS_GATES.md;
- C14: fix CLAUDE.md's rule-5 "No gate" line.

**Rejected.**
- *C5* (drop check-harness's lint arm): small, and not chosen.
- *C6* (move census/DIP gates to on-demand): it would make rule 4 review-only.
- *C8* (pull base-rate/dead-keywords): the judge repair (DEC-302) needs them.
- *C13* (ratchet `project-harness/*.md`): one more gate, so simplicity loses.

**Owner notes.** None.

## DEC-311: Pre-approved loop classes — file-deletion, public-interface, graph-schema, new-dependency
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner) · **Resolves:** REVIEW_2026-10-21 D4 #4, #5

**Question.** Which approval classes may the roadmap builder stamp as `Pre-approved:` on tasks that serve these decisions?

**Decision.** All four parsed classes (`expand-linear-next.md:95`), scoped to tasks that implement DEC-296 through DEC-315 and the review themes they name:
- `file-deletion`: the demo shrink, harness cuts, dead-surface work and `check-api-stability`;
- `public-interface`: the unified WS frame, `contract_version`, the emotion-protocol reshape, the ISSUE-322 stream chain and ISSUE-328 tone bands;
- `graph-schema`: for example the ISSUE-373 location fix or an emotion property;
- `new-dependency`: for example a JSON Schema validator or an OpenAPI diff tool. The task must name the package and its reason in the spec.

**Rejected.** None. The owner approved all four, including the two marked optional.

**Owner notes.** None.

## DEC-312: Pre-approved harness edits, and a new `harness-edit` approval class
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner) · **Resolves:** REVIEW_2026-10-21 D4 #1, #2, #3, #7; theme T10

**Question.** Which harness edits may the loop make unattended?

**Decision.** These four edits, all approved:
1. The frozen-path check on task diffs (DEC-309, D4 #3).
2. Rewriting `tests/unit/evals/test_label_adequacy.py:70-89` so it stops pinning tone_judge at 7/45 (D4 #7).
3. The synchronised tripwire records: `_EXPECTED_PHASE_IDS` (`test_roadmap_cursor.py:219`), `EXPECTED_FLAGS` (`:171-192`), the backlog table (`ROADMAP.md:504-507`) and the carry-forward count (`:112`) (D4 #1).
4. Allowing T-ids in `scripts/check_human_gates.py:34` (D4 #2).

Because none of these fits the four parsed classes, the approval also covers adding a `harness-edit` class at `expand-linear-next.md:95`. The class is scoped to exactly these four edits.

**Rejected.** None.

**Owner notes.** None.

## DEC-313: LOC-ratchet policy is net-negative per phase, with no baseline raise
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner) · **Resolves:** REVIEW_2026-10-21 D4 #6, §3.3 (97 LOC headroom); rules 1 and 9

**Question.** How is additive work funded under the LOC ratchet?

**Decision.** `scripts/loc_baseline.txt` is not raised. Each phase is net-negative in the rule-1 four-directory count. The demo shrink (DEC-297, ~−12.8k) lands first and funds the additive work: the transcript runner, the contract dump and the judge repair. The baseline is lowered to the new total after each phase.

**Rejected.** *Raise by N*: it breaks rule 1's direction for convenience. *Every fix net-negative*: it would block the transcript runner and the judge repair.

**Owner notes.** None. DEC-315 resolves the ordering conflict this creates.

## DEC-314: Docker Desktop and Ollama stay up overnight
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner commitment) · **Resolves:** REVIEW_2026-10-21 D4 #8

**Question.** Will the live stack be available to unattended runs?

**Decision.** Yes. Live checks and transcript evals may be scheduled unattended. A run that finds the daemon down halts with `STACK_UNAVAILABLE`, as it does today. That is an infrastructure miss, not a task failure.

**Rejected.** *Live work by day only*: every live task would need an attended run.

**Owner notes.** None.

## DEC-315: Theme priority — demo shrink, then the pillar transcript eval, then the pillar fixes
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner) · **Resolves:** REVIEW_2026-10-21 §9

**Question.** Which themes land before anything else?

**Decision.** These three themes come first, in this order:
1. **Demo shrink** (old T6, DEC-297): it funds the LOC headroom (DEC-313).
2. **Pillar transcript eval** (old T2, DEC-301): it defines "done" for every later fix and goes red today.
3. **Pillar fixes** (old T1): remember, feel and gossip, including the ISSUE-373 location snap.

The roadmap builder sequences the rest. One further ordering is forced: the frozen-path check (DEC-309) lands before any judge-repair task.

**Rejected.** *Engine-owned contract in the top tier*: nothing in Unreal is broken today, so it follows the top three.

**Owner notes.** The owner first selected only the transcript eval and the pillar fixes. Asked how to fund the eval under DEC-313, the owner answered (verbatim): "put the demo shrink first as well".

## DEC-316: The task-session frozen-path check is a narrow list fixed in the driver, and a hit ends the night
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner, challenge session 2026-10-21) · **Supersedes:** DEC-309's mechanism (its intent stands)

**Challenge (new evidence).** As written, DEC-309 protects nothing:
- It reuses `FROZEN_PATH_PREFIXES` (`scripts/loop_gates.py:105-144`). That list freezes `tests/`, `demo_game/tests/`, `Makefile` and `scripts/loc_baseline.txt`, so every TDD task, the demo shrink, C12 and every DEC-320 baseline lowering would trip it.
- `scan_fix_diff.py:61-70` diffs the working tree. Task sessions commit inside the session, so that diff is empty.
- The list is Python, imported fresh from the working tree, so a commit can edit the list it is checked against.
- `expand_loop.sh` is fully parsed when it starts (`main` is the last line), so a check added by a loop task takes effect only on the next start.

**Decision.**
- **The list.** `expand_loop.sh` holds one bash regex, fixed for the run. It covers:
  - the ground truth: `evals/calibration/` and `evals/generations/k3_73e6c36/`. Other `evals/generations/` dirs stay writable, because new generation runs are loop work (DEC-322);
  - the loop's own machinery: `expand_loop.sh`, `loop.config.sh`, `loop_compat.sh`, `loop_gates.py`, `scan_fix_diff.py`, `gate_baseline.py`, `gate_attribution.py`, `gate_confirm.py`, `classify_gate_failure.py`, `worktree_guard.py`, `_roadmap_cursor_core.py`, `roadmap_cursor.py`;
  - the session's instructions and settings: `.claude/commands/expand-linear-next.md` and `.claude/settings*.json`.
- **The scan.** Record `before=$(git rev-parse HEAD)` before each task session. After it, scan `git diff --name-only $before` plus `git ls-files --others --exclude-standard`. It is also a hit if `$before` is no longer an ancestor of HEAD.
- **On a hit:** `git reset --hard $before && git clean -fd`, then `flag_for_human`, then **end the night** (return 2). A hit does not just skip the phase.
- **Bootstrap.** It lands in the first fenced phase (T21). Night 1 runs `--max-phases 1`, so the check is live from night 2, before any `evals/` task.

**Rejected.** *DEC-309 verbatim*: it either scans nothing or halts every task. *A second Python tuple in `loop_gates.py`*: the same commit can disarm it.

**Owner notes.** None. Recommended option chosen.

## DEC-317: No `harness-edit` class; delete the HUMAN GATE machinery
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner, challenge session 2026-10-21) · **Supersedes:** DEC-312's class and its edit #4; edits #1–#3 stand

**Challenge (new evidence).**
- The halt table (`.claude/commands/expand-linear-next.md:89-109`) never halts on a harness, test or script edit, so a `harness-edit` pre-approval would change nothing.
- Edit #4 (T-ids at `scripts/check_human_gates.py:34`) has no reader. The roadmap holds 0 HUMAN GATE blocks, `compute_next` already sequences by file order, and owner work sits outside the fence (DEC-322). A closed gate would also `break` the run (`expand_loop.sh:827-835`), not skip a task.

**Decision.**
- There is no `harness-edit` class. Harness tasks carry no `Pre-approved:` line unless they delete a file (`file-deletion`).
- Delete these: `scripts/check_human_gates.py`, `make check-human-gates` (and its place in `make check`), its tests, and the driver's `--check` call. They go in T21, before DEC-316 freezes the driver. This is a harness cut the owner approved here, on top of DEC-310.
- **Edit #3** (the synchronised tripwire records) is made by hand by the roadmap builder in the change that writes the new fence, because `_EXPECTED_PHASE_IDS` would otherwise be red from the first task.
- **Edits #1 and #2** remain loop tasks (T21.1, T17.2).

**Rejected.** *Drop the class but keep the gate script*: an unused 321-LOC gate. *Keep DEC-312 as is*: two edits nothing reads.

**Owner notes.** None. Recommended option chosen.

## DEC-318: Every Done-when names a checkable artefact; the DEC-308 re-measurements are re-issued as new tasks
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner, challenge session 2026-10-21) · **Amends:** DEC-308 (form only)

**Challenge (new evidence).**
- Nothing checks a Done-when. The session runs `--mark` itself, and the driver trusts its status token (`expand_loop.sh:764`). Fourteen tasks were ticked on assertion alone (review §3.2).
- Separately, DEC-308's un-ticks sit in Sprint 8. C1 (DEC-310) archives Sprint 8 out of the fence, so un-ticked tasks there would never run. Left in place, they would run *before* the new work, which breaks the agreed order.

**Decision.**
- Every fenced task's **Done when:** names an artefact the session produces and a reader can re-check. That is a named test, a `make` target's output, or a committed file with an exact path and the content it must hold. "Verified" or "confirmed" alone does not count.
- No driver re-run is added. The owner chose the cheaper option, and the phase gate plus review remain the backstop.
- T16.1, T16.4 and T15.4 stay ticked in the archive, each with a "superseded by" note. Their re-measurements are re-issued as **T26.5** and **T26.6**.
- T7.5's waiver into theme T4 is noted on its archived tick and carried by T29.3.

**Rejected.** *A driver-side `Verify:` re-run* (about 15 lines of bash): not chosen. *Prose Done-whens*: the failure DEC-308 cleaned up.

**Owner notes.** None. The owner picked "write checkable Done-whens only" over the recommended driver re-run.

## DEC-319: A guard between nights — a tag, a refusal on UNVERIFIED ticks, and a gate-baseline hash
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner, challenge session 2026-10-21) · **Resolves:** the challenge "a bad night compounds"

**Challenge (new evidence).**
- `MAX_RED_COMMITS` counts only within one run.
- `seed_gate_baseline` turns last night's reds into baseline debt (`expand_loop.sh:241-249,870`).
- `[UNVERIFIED: regression]` ticks count as done and are never retried.
- `project-harness/.loop-state/gate_baseline.json` is gitignored (`.gitignore:89`). A session that appends its own failures there ticks green as BASELINE_RED, and no diff shows it.

**Decision.** In T21, before DEC-316 freezes the driver:
1. At each night's end, tag `loop-night-<YYYY-MM-DD>`.
2. Preflight refuses to start while any `UNVERIFIED` tick exists in the fence, unless `--ack` is passed.
3. The driver takes a sha256 of `gate_baseline.json` before and after every task session, and ends the night if it changed.

**Rejected.** *Tag only*: relies on the owner reading the report. *Keep as is*.

**Owner notes.** None. Recommended option chosen.


## DEC-320: LOC funding — each phase pairs its own deletions, ordered first; the baseline is lowered in each phase's last task
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner, challenge session 2026-10-21) · **Supersedes:** DEC-313's "the shrink funds the additive work"

**Challenge (new evidence).** DEC-313 contradicts itself. Lowering `scripts/loc_baseline.txt` to the exact total after the shrink returns headroom to about 0, so the shrink funds nothing. The gate checks the total at every commit (`scripts/check_loc_ratchet.py:158-165`), so the next additive task reds.

**Decision.**
- Every phase is net-negative on its own in the rule-1 four-directory count (rule 9).
- Inside a phase, deletion tasks come before additive tasks, so the running total never exceeds the baseline.
- An additive phase draws its deletions from the dead-surface pool (review §7.2: about 1,467 LOC of dead `src` symbols) and from rule-7 duplicates.
- The baseline is never raised. Each phase's last task runs `python scripts/check_loc_ratchet.py --update` to lower it to the new total, and states the phase's delta.

**Rejected.** *Cumulative from programme start*: it is the "raise by N" DEC-313 rejected. *DEC-313 verbatim*: additive phases cannot land.

**Owner notes.** None. Recommended option chosen.

## DEC-321: The pillar eval extends the kept scripted runner; `demo_run_live.py` is deleted; scoped 2-of-3 repeats
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner, challenge session 2026-10-21) · **Amends:** DEC-301 (the runner and the repeats; the pillars and DEC-299's same-path rule stand)

**Challenge (new evidence).**
- The kept runner, `demo_game/runners/run.py`, already drives the public HTTP/WS routes, and `scripts/demo_run_live.py` drives it live. A new runner would be a second driver for one concept (rule 7).
- Repeating the whole scenario M times risks `CLAUDE_TIMEOUT=5400`, which stashes the work and halts the night.

**Decision.**
- **What the eval is:** the shrunk `run.py`, plus a JSONL transcript recorder, plus the pillar assertions. `scripts/demo_run_live.py` and its non-empty-only judge are deleted.
- **How it runs:** `make demo-run-live` keeps its name and its `DEMO_LIVE=` line, so the frozen driver's nightly report (`expand_loop.sh:300-322`) keeps working unedited.
- **Repeats:** 2-of-3 runs only for the LLM-dependent beats: FEEL, the REMEMBER relation delta and GOSSIP distortion. Graph facts (WORLD, the Memory node, DETERMINISM) run once.
- **Exit code:** 0 when a pillar is red. Non-zero only on a harness or stack error.
- **Verdicts:** go to the committed `evals/pillar_verdicts.jsonl`, which is outside the frozen paths.
- `DEMO_LIVE=PASS` means every pillar is green.

**Rejected.** *A new standalone runner*: three drivers. *Full-scenario N-of-M*: about 3x the live time.

**Owner notes.** None. Recommended option chosen.

## DEC-322: Judge repair — the loop-runnable half inside the fence, the labelled half outside; the drain scope excludes the labels
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner, challenge session 2026-10-21) · **Amends:** DEC-302 (placement only; repair stands)

**Challenge (new evidence).** The loop can never produce the >=60 labels. T18.1 and T18.2 need them, so "drain fully" can only end with the judge repair partly done.

**Decision.**
- **Inside the fence (phase T17):**
  - the dead draft-case path (ISSUE-148), if it proves unreferenced;
  - the roster fix (ISSUE-295/282);
  - the `test_label_adequacy.py` rewrite (DEC-312 #2);
  - failure-designed case authoring, with one live generation run into a new `evals/generations/` dir and a labelling export for the owner.

  T17.1 is detailed by the roadmap builder on 2026-10-21, which meets the 2026-10-27 deadline.
- **Outside the fence, under "Owner work":**
  - the owner's labelling pass;
  - T18.1 (relabel and freeze) and T18.2 (re-baseline and sign-off), written as a follow-up roadmap once the labels exist;
  - T19.1's Rule 16 vs Rule 2 tie-break;
  - T20.2 (re-baseline against the new prompt).
- **ALL_DONE** means every decided change except the parts that need the owner's labels or judgement.

**Rejected.** *All of Sprint 9 outside*: the loop-runnable half waits for no reason. *Fence it all, flagged*: a silent skip.

**Owner notes.** None. Recommended option chosen.

## DEC-323: Drain order — bootstrap, harness cuts, then DEC-315's three, then the rest
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner, challenge session 2026-10-21) · **Amends:** DEC-315 ("first" now means first *product* phase)

**Decision.** The fence runs in this file order:
1. T21, loop bootstrap (DEC-316, DEC-317, DEC-319, C10);
2. T22, harness cuts (C2, C3, C4, C7, C9, C11, C12, C14; the builder did C1 by hand);
3. T23, demo shrink;
4. T24, pillar eval;
5. T25, pillar fixes;
6. T26, contract + ledger truth;
7. T28, seams + dead surface;
8. T17, judge repair (the loop half);
9. T19, prompt parts;
10. T29, latency.

The harness cuts run before the shrink, because they shrink what every later session reads. The owner accepted this order, with the preview, knowing it places them ahead of DEC-315's "shrink first". The ledger re-measurements sit in T26 because T16.4 concerns `/health`, which T26 also changes. A phase with no net deletion of its own was merged into a neighbour, to keep every phase net-negative (DEC-320).

**Rejected.** *Harness cuts last*: sessions read the heavier ledgers for longer. *Contract before the fixes*: DEC-315 rejected that.

**Owner notes.** None. Recommended option chosen.

## DEC-324: One contract file under the existing gate; no new dependency
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner, challenge session 2026-10-21) · **Supersedes:** DEC-298's gate and file mechanics (engine ownership, the DemoGame repoint and hand-written C++ structs stand)

**Challenge (new evidence: a STALE premise).** `make check-api-contract` is already type-level and additive-pass (DEC-254). Its committed baseline, `scripts/api_contract_baseline.json` (149 ops), already covers the 7 `/v1/quest/*` routes, the WS route and `DialogueResponse` (`scripts/check_api_contract.py`, `scripts/api_contract_differ.py:217`). Only DemoGame's hand copy drifted. A new `contracts/openapi_v1.json` next to that baseline would be a second contract file (rule 7).

**Decision.**
- Commit `contracts/openapi_v1.json` as the raw `app.openapi()` dump. The existing gate extracts its baseline from that file.
- Delete `scripts/api_contract_baseline.json` and `scripts/check_api_stability.py` (ISSUE-269) in the same task.
- The WS frames become a Pydantic discriminated union. Its `model_json_schema()` goes into the same file under `x-ws-frames`.
- No new dependency, so DEC-311's `new-dependency` class goes unused.
- `contract_version` (DEC-300) is a field in the `GET /health` body and an `X-Contract-Version` header on every response. The header is the smallest way to carry it on every response without touching every model. The builder made this small choice and records it here.

**Rejected.** *Two files written by one command*: two artefacts for one concept. *DEC-298 verbatim*: it rebuilds a working gate and adds a dependency.

**Owner notes.** None. Recommended option chosen.

## DEC-325: The WS `done` frame is `DialogueResponse` plus `audio_bytes_b64`; `DialogueGeneration` stays separate
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner, challenge session 2026-10-21) · **Amends:** DEC-299 (what "one model" means; the same-path corollary stands)

**Challenge (new evidence).**
- `engines/dialogue/dialogue_models.py:104` is `DialogueGeneration`, the LLM's constrained output grammar. It is kept apart on purpose (docstring `:105-116`). Merging it into `DialogueResponse` would put 7 handler-only fields into every generation, which costs the small model.
- The WS `done` frame sends `audio_bytes_b64` (`api/routes/dialogue/dialogue_ws.py:191`), where `DialogueResponse` has `audio_bytes`. DemoGame plans to read the WS name (`NpcEngineJsonUtils.cpp:128`), so dropping it would break DEC-300.

**Decision.**
- Delete `_build_done_data`'s hand-picked dict. `done.data` becomes `DialogueResponse` serialised in full, plus one WS-only extra field, `audio_bytes_b64`.
- This is additive: nothing is removed.
- `DialogueGeneration` is kept.

**Rejected.** *Rename to `audio_bytes` now*: a contract break. *Collapse `DialogueGeneration`*: a larger grammar.

**Owner notes.** None. Recommended option chosen.

## DEC-326: Collapse the emotion-model protocol; inject `VadEmotionModel` concretely
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner, challenge session 2026-10-21) · **Supersedes:** DEC-303's emotion-registry fix (the node-label consolidation and the by-design records stand)

**Challenge (new evidence).** `EmotionModelProtocol` has 1 implementor and a 1-entry registry (`engines/emotion/emotion_model_factory.py:25,76`). The traits argument DEC-303 would add has no producer: `TraitReadPort` and the trait seed were deleted (ISSUE-362). Rule 4 says a 1-implementor protocol collapses.

**Decision.**
- Delete the protocol, the factory and the registry, and inject `VadEmotionModel` concretely.
- A future model then costs a new file plus one injection line. The protocol comes back at 2 implementors (rule 4).
- Add `npc_id` to the signature only if the FEEL fix (T25) needs it.
- ISSUE-362 closes with this.

**Rejected.** *Reshape as DEC-303 decided*: a seam with 1 implementor and no producer. *Reshape and restore traits*: a graph-schema change plus the most new code.

**Owner notes.** None. Recommended option chosen.

## DEC-327: C2 is a verbatim move of uncited DECs plus a one-line ledger-checker change
**Date:** 2026-10-21 · **Status:** ✅ ACCEPTED (owner, challenge session 2026-10-21) · **Amends:** DEC-310 C2

**Challenge (new evidence).**
- `scripts/check_ledger_ids.py:36` reads only `DECISIONS.md`. Every moved DEC still cited by ROADMAP (52 ids) would become an undeclared citation, so `make check` would go red.
- "Status required" means backfilling about 181 entries.

**Decision.**
- Move uncited entries verbatim to `archive/DECISIONS_history.md`, and add that path to `_DECISION_FILES`.
- This goes in the same task as C7's merge of the same script.
- Drop "sorted" and "Status required".

**Rejected.** *Full C2*: a long, judgement-heavy session. *Drop C2*.

**Owner notes.** None. Recommended option chosen.

## DEC-328: Retire `/full-review`, `/fix-next` and `/fix-parallel` in favour of the audit-2026-11 runner
**Date:** 2026-11-16 · **Status:** ✅ ACCEPTED (owner, audit-2026-11 setup session)

**Context.** The three commands drove the 2026-08 remediation programme: `/full-review` produced `REVIEW_FINDINGS.md` and `review-fixes/`, and `/fix-next` and `/fix-parallel` consumed them. The loop (`scripts/expand_loop.sh`) now drains `ROADMAP.md`; the review→fix pipeline has had no consumer since T-programme began.

**Decision.**
- Delete `.claude/commands/full-review.md`, `fix-next.md` and `fix-parallel.md`.
- Their replacement is `project-harness/audit-2026-11/` (unattended multi-night audit, then an owner-decisions file, then `--stage roadmap`). It lives outside the Rule 1 LOC ratchet.
- Artefacts those commands consumed (`review-fixes/`, `REVIEW_FINDINGS.md`, `review-2026-08/`, `roadmap-review/`) are left in place. They are audit input, not part of this change.
- Live references in `expand-parallel.md` and `project-harness/README.md` were reworded. Archived and historical files are untouched.

**Overlap with an open task (not edited, by rule).** `ROADMAP.md` T22.5 still lists `fix-next.md`, `fix-parallel.md` and `full-review.md` for deletion and uses `ls ... .claude/commands/fix-next.md` as its RED anchor. After this decision those three paths are already gone, so that anchor cannot "succeed today" and the delete step is a no-op for them. T22.5's other work (`continue.md`, the archive moves, the CLAUDE.md line 140 fix) is unaffected. The T22.5 session should treat the three deletions as already done; amend the task only through an owner-answered audit decision.

**Rejected.** *Keep them dormant*: three commands with no input, which a future agent would try to run.

**Owner notes.** Chosen by the owner in the audit-2026-11 brief.

---

## DEC-329: 11-folder layout approved; management-docs folder is `planning/` (formerly `project-harness/`)
**Date:** 2026-11-17 · **Status:** ✅ ACCEPTED (owner, audit-2026-11)

**Context.** The repo has 15+ top-level folders. D05 proposes collapsing to 11 (`.claude .github .vscode demo_game docs e2e evals planning scripts src tests`), renaming `dashboard/` to `server_ui/`, and moving `packaging/` contents to `scripts/`. `seeds/` exists at root alongside `demo_game/seeds/`. `prompts/canned/` is demo fixture data. D05-001–010. `project-harness/` reads as CI tooling ("harness") and misleads engineers; D-002 proposes renaming it. D-001, D-002.

**Decision.**
- Approve the 11-folder target. The management-docs folder is named `planning/` (not `meta/`, `project/`, or `workflow/`).
- Rename `dashboard/` → `server_ui/`. Move `packaging/` spec file into `scripts/`. Move `prompts/canned/` to `demo_game/fixtures/`.
- Absorb root `seeds/` into `demo_game/seeds/` (see DEC-343 for the specific merge).
- Renaming `project-harness/` → `planning/` requires editing frozen-path files (`expand_loop.sh`, `loop.config.sh`); it is owner work, run while the loop is stopped (see O10).

**Rejected.** *Option 2 (keep seeds/ at root)*: adds a source of confusion for newcomers. *Option 3 (defer layout)*: delay grows the alias debt. *`meta/` or `project/`*: owner chose `planning/`.

**Owner notes.** The management-docs slot is explicitly `planning/`, not `meta/`. Approved: file-deletion (the moves, renames and merges this layout requires).

---

## DEC-330: Admin routes bind to a separate internal port
**Date:** 2026-11-17 · **Status:** ✅ ACCEPTED (owner, audit-2026-11)

**Context.** `GET /v1/admin/protected` uses a documentation-only convention. No network-layer firewall, no IP allowlist, no separate server binding. A misconfigured reverse proxy exposes all admin routes. D01-004 (P1). D-003.

**Decision.**
- Bind admin routes to a separate internal port (e.g. 8081) that the reverse proxy does not expose.
- Routes on the admin port are authenticated but only reachable on the internal network.

**Rejected.** *Option 1 (X-Admin-Token)*: a secret in-band without eliminating the misconfigured-proxy class. *Option 3 (CIDR guard)*: acceptable fallback if two-port binding is too operationally complex, but not chosen here.

**Owner notes.** None. Option 2 chosen.

---

## DEC-331: CORS disabled — API is server-to-server only
**Date:** 2026-11-17 · **Status:** ✅ ACCEPTED (owner, audit-2026-11)

**Context.** CORS is not configured. If a browser-based studio admin UI fetches the API directly, all cross-origin requests will be blocked. D01-006 (P1). D-004.

**Decision.**
- Add `CORS_ENABLED=false` to `Settings` and document the constraint: the API is server-to-server only.
- Revisit only if `server_ui/` is ever served from a different origin.

**Rejected.** *Option 2 (CORSMiddleware with CORS_ORIGINS env var)*: premature; `server_ui/` is currently same-origin or file-served. *Option 3 (wildcard CORS)*: not acceptable for an authenticated API.

**Owner notes.** None. Option 1 chosen.

---

## DEC-332: LLM factory and distortion registry use import-time self-registration
**Date:** 2026-11-17 · **Status:** ✅ ACCEPTED (owner, audit-2026-11)

**Context.** All three LLM backends register inside `factory.py`; `distortion_strategy.STRATEGY_REGISTRY` is a hardcoded dict. CLAUDE.md's OCP claim ("new backends arrive as new files") is false for both. D02-002, D02-003 (P1). D-005.

**Decision.**
- Implement import-time self-registration for both the LLM backend factory and the distortion strategy registry.
- Each new type imports and calls `register()` once at import time; `factory.py` becomes a pure dispatcher.
- CLAUDE.md's OCP claim becomes accurate.

**Rejected.** *Option 2 (update docs, keep hardcoded dicts)*: recommended default, overridden by owner. *Option 3 (factory only)*: inconsistent.

**Owner notes.** Option 1 (overrides the default).

---

## DEC-333: `EngineRegistry` dataclass collapses `TickScheduler.__init__`; engines self-register
**Date:** 2026-11-17 · **Status:** ✅ ACCEPTED (owner, audit-2026-11)

**Context.** `TickScheduler.__init__` is 139 lines with 24+ Optional kwargs, violating the 40-line hard limit. Adding a new tick engine costs 5+ file edits. DEC-042 waivers file size; it does not waive the 40-line function limit. D02-001, D02-005, D02-006 (P1). D-006.

**Decision.**
- Refactor `TickScheduler.__init__` to accept a single `EngineRegistry` dataclass.
- Each engine type self-registers via `EngineRegistry.register()` called at module import.
- 5-file cost per new engine drops to 1-file cost.

**Rejected.** *Option 2 (code-gen helper, ratify 5-file pattern)*: does not fix the 40-line violation. *Option 3 (kwargs dict, 3-file edit)*: partial fix.

**Owner notes.** None. Option 1 chosen.

---

## DEC-334: Per-engine prompt hashes replace the monolithic `npc_engine_hash`
**Date:** 2026-11-17 · **Status:** ✅ ACCEPTED (owner, audit-2026-11)

**Context.** All evals share one `npc_engine_hash` computed from the entire `prompts/` tree; any prompt change orphans every eval run, even if only one engine's prompt changed. D02-004 (P2). D-007.

**Decision.**
- Compute one hash per engine subdirectory (`engines.dialogue_hash`, `engines.gossip_hash`, etc.).
- Each eval case is stamped with its relevant engine's hash.
- Phase out the monolithic hash.

**Rejected.** *Option 2 (keep monolithic, document behaviour)*: orphaning grows with every new engine. *Option 3 (hash_scope field per case)*: more complex without additional benefit.

**Owner notes.** None. Option 1 chosen.

---

## DEC-335: 40-line rule counts AST statements; no orchestrator exemption
**Date:** 2026-11-17 · **Status:** ✅ ACCEPTED (owner, audit-2026-11)

**Context.** Several orchestrator functions are 50–80 physical lines but mostly docstrings, comments and blank lines. D03-src-engines-007 (P2) challenges the 40-line limit for orchestrators. D-008.

**Decision.**
- The 40-line limit counts **statements** (AST), not physical lines. Docstrings, comments and blank lines do not count; a statement spanning several lines counts once.
- No exemption class is added. `check_function_length.py` and the CLAUDE.md wording are updated to reflect statement counting.
- "Prefer the simpler, more legible version" remains a code-review heuristic (ungated).

**Rejected.** *Option 1 (orchestrator exemption, 80-line cap)*: a named, gated exemption. *Option 3 (raise universal limit to 60)*: inflates the limit globally.

**Owner notes.** None. Rule stays 40 with statement counting.

---

## DEC-336: Judged eval layer repaired with simplified ground-truth corpus; T17.3 amended
**Date:** 2026-11-17 · **Status:** ✅ ACCEPTED (owner, audit-2026-11) · **Amends:** T17.3 scope (see ROADMAP.md T17.3 amendment note)

**Context.** Calibration/kappa/adjudication machinery (~2,500 LOC) exists for the judged layer, but judge calibration is below trust threshold. D08-004 (P2) proposes deletion; T17.1–T17.3 plan repair. D-009.

**Decision.**
- Repair, do not delete the judged layer.
- Ground truth is the existing `evals/calibration/labels_v1.jsonl` (393 owner labels + 354 Opus labels). Opus labels count as ground truth; each record keeps its `labeller` field.
- One human-readable ground-truth file per judge (record id, player message, NPC output, criteria, label, labeller, note), editable by hand.
- One `make` target that re-runs the current judges over every ground-truth record and prints per-judge agreement and kappa.
- Delete the import/prelabel/adjudication/stratification machinery and artefacts that the single editable file makes redundant (`raw_labels*`, `*.bak`, `label_order*`, `coverage_gaps`, superseded label prompts and their make targets) where nothing else reads them.
- Judges must not run on the Opus model (the labeller of the Opus labels).
- T17.3 is amended: no new labelling batch is needed; the phase-last ratchet update is preserved.

**Rejected.** *Option 2 (delete judged layer)*: recommended default, overridden by owner. *Option 3 (freeze without deletion)*: creates dead code.

**Owner notes.** Option 1 (overrides the default). Simplified ground truth; no new labelling pipeline.

---

## DEC-337: `OkEnvelope` `{"ok": bool, "data": T | null, "error": str | null}` enforced universally
**Date:** 2026-11-17 · **Status:** ✅ ACCEPTED (owner, audit-2026-11)

**Context.** Three inconsistent response patterns exist across endpoints: `{"ok": true, "data": {...}}`, `{"result": {...}}`, and flat objects. D09-003 (P1). D-010.

**Decision.**
- Enforce `OkEnvelope` universally: audit all routes, wrap any bare responses, update tests and SDK.
- `docs/API.md` documents the canonical shape.

**Rejected.** *Option 2 (GET-only exemption)*: inconsistency for clients. *Option 3 (JSON:API or RFC 7807)*: larger migration.

**Owner notes.** None. Option 1 chosen. Pre-approved: public-interface.

---

## DEC-338: `contracts/openapi.json` committed; `make generate-openapi` regenerates; CI fails on drift
**Date:** 2026-11-17 · **Status:** ✅ ACCEPTED (owner, audit-2026-11) · **Agrees with:** DEC-254

**Context.** No `contracts/openapi.json` is checked in; studios must run the server to introspect the API. D09-004 (P1). T26.2 implements `contracts/openapi_v1.json` via the type-contract gate (DEC-324). D-011.

**Decision.**
- Generate `contracts/openapi.json` via `make generate-openapi` and commit it alongside `openapi_v1.json`.
- A CI step regenerates and fails if the committed file differs from generated. CI change is owner work (see O12).

**Rejected.** *Option 2 (startup-only)*: requires running server for studio onboarding. *Option 3 (hand-authored spec)*: diverges from implementation.

**Owner notes.** None. Option 1 chosen. Approved: CI config change (owner work O12).

---

## DEC-339: Scheduler-level `(tick, engine)` dedup covers all 14 tick engines
**Date:** 2026-11-17 · **Status:** ✅ ACCEPTED (owner, audit-2026-11)

**Context.** 14 non-interval tick engines have no replay dedup; a retried tick job may apply effects twice (double gossip, double emotion decay). D10-tick-002, D10-tick-003 (P1). ISSUE-165. D-012.

**Decision.**
- After each engine finishes a tick, record the `(tick, engine)` pair with the existing `IdempotencyService`.
- When a tick range is retried, skip pairs already recorded.
- One place, all 14 engines covered without per-engine audit or MERGE rewrites.
- ISSUE-378 is logged for the case this does not cover: an engine crashing mid-write before the pair is recorded.
- Resolves ISSUE-165.

**Rejected.** *Option 1 (per-engine audit + idempotency)*: more work, same result. *Option 2 (MERGE rewrites for idempotency)*: not applicable to all engines.

**Owner notes.** Neither option as written; scheduler-level dedup chosen.

---

## DEC-340: Quest slot-fill keeps LLM calls; D11-004 rejected
**Date:** 2026-11-17 · **Status:** ✅ ACCEPTED (owner, audit-2026-11)

**Context.** The quest slot-fill engine fires up to 3 LLM calls per NPC per quest evaluation cycle. D11-004 argues for a deterministic graph-predicate scorer per Programme Rule 8. D-013.

**Decision.**
- Keep LLM slot-fill as-is. Quests are meant to be chosen by the LLM from graph facts, not bounded by pre-written rules.
- D11-004 is rejected; no task is created.

**Rejected.** *Option 1 (deterministic scorer)*: would remove LLM agency from quest slot decisions. *Option 2 (caching layer)*: deferred if needed.

**Owner notes.** Option 3 chosen.

---

## DEC-341: Pure-passthrough `_svc` forwarding wrappers deleted; transforming ones kept
**Date:** 2026-11-17 · **Status:** ✅ ACCEPTED (owner, audit-2026-11)

**Context.** ~30 `_svc` methods across 15+ graph service files are single-line forwarding wrappers. Rule 7. The pattern has no PATTERNS.md entry, suggesting accidental boilerplate. D04-src-graph-005 (P2). D-014.

**Decision.**
- Keep wrappers that transform arguments (legitimate narrowing pattern).
- Delete pure pass-throughs (`def _svc_foo(self, ...): return self._svc.foo(...)`).
- Document the `_svc` narrowing pattern in `PATTERNS.md` for the kept ones.

**Rejected.** *Option 1 (keep all, document)*: documents accidental boilerplate. *Option 2 (delete all)*: loses legitimate narrowing.

**Owner notes.** None. Option 3 chosen. Pre-approved: public-interface.

---

## DEC-342: `NodePayloadValidator` raises `UnknownNodeTypeError` on unrecognised types
**Date:** 2026-11-17 · **Status:** ✅ ACCEPTED (owner, audit-2026-11)

**Context.** `NodePayloadValidator.validate()` returns `None` on unknown node types (silent passthrough). Malformed payloads for unrecognised types reach the graph write layer without validation. D04-src-core-006 (P2). D-015.

**Decision.**
- Raise `UnknownNodeTypeError` from `utils/errors.py` for unrecognised node types.
- Studios register node types in `game_schema.yaml` first; unknown types are errors, not extensibility mechanisms.

**Rejected.** *Option 1 (intentional, add warning log)*: documents a latent bug. *Option 3 (strict= flag)*: adds config for a scenario that should always raise.

**Owner notes.** None. Option 2 chosen.

---

## DEC-343: Root `seeds/` merged into `demo_game/seeds/worlds/`; make targets repointed
**Date:** 2026-11-17 · **Status:** ✅ ACCEPTED (owner, audit-2026-11)

**Context.** `seeds/` at the repo root holds tavern and village world seeders used by `make seed-tavern-world` / `seed-village-world`. It coexists with `demo_game/seeds/` without explanation. D05-006 (P2). D-016.

**Decision.**
- Merge root `seeds/` into `demo_game/seeds/worlds/`.
- Repoint `make seed-tavern-world`, `seed-village-world`, all tests, e2e scenarios, quickstart, and demo to `demo_game/seeds/`.
- Delete duplicate world fixtures defined elsewhere.
- After the merge, `demo_game/seeds/` is the single source for all seed data.

**Rejected.** *Option 1 (keep at root, rename server_seeds/)*: root ambiguity persists. *Option 2 (delete as stale copy)*: root seeds/ is not stale.

**Owner notes.** None. Option 3 chosen. Approved: file-deletion (root seeds/ after move).

---

## DEC-344: `LICENSE` file added — proprietary, all rights reserved
**Date:** 2026-11-17 · **Status:** ✅ ACCEPTED (owner, audit-2026-11)

**Context.** No `LICENSE` file exists. Studios integrating the middleware cannot confirm IP provenance. D14-001 (P1). D-017.

**Decision.**
- Add `LICENSE` reading: `Copyright (c) 2026 Lohann Colle. All rights reserved.`
- Add SPDX `license = {text = "LicenseRef-Proprietary"}` to `pyproject.toml`.
- The project is private; no commercial licence text needed.

**Rejected.** *Option 2 (open-source)*: not chosen. *Option 3 (placeholder pending legal)*: owner has decided the proprietary text directly.

**Owner notes.** None. Proprietary, all rights reserved.

---

## DEC-345: Adopt `uv`; commit `uv.lock`; `uv` replaces pip/venv everywhere coherent
**Date:** 2026-11-17 · **Status:** ✅ ACCEPTED (owner, audit-2026-11)

**Context.** `pyproject.toml` uses floating version ranges; no lock file exists. Reproducibility depends on pip's resolver selecting the same versions. D14-002 (P2). D-018.

**Decision.**
- Adopt `uv` and commit `uv.lock`.
- `uv` replaces pip, venv creation and version pinning everywhere coherent: Makefile, Dockerfile, docs, README.
- CI uses `uv sync --frozen` (CI change is owner work; see O11).
- Use `uvx` for one-off tools (`pip-audit`, `deptry`) instead of adding them as dependencies.
- Note: `uv` is a new dependency — it was not already present.

**Rejected.** *Option 2 (pip-compile)*: `uv` is simpler and faster. *Option 3 (exact pins in pyproject.toml)*: no tool-enforced reproducibility.

**Owner notes.** None. Option 1 chosen. Approved: new-dependency (uv), CI config change (owner work O11).

---

## DEC-346: Drop Programme Rules 8 and 9 from CLAUDE.md; Rule 8 moves to PATTERNS.md
**Date:** 2026-11-17 · **Status:** ✅ ACCEPTED (owner, audit-2026-11)

**Context.** Rule 9 ("net-negative phases") is redundant with the gated `check-loc-ratchet`. Rule 8 ("prefer deterministic over model") has no gate and fires only when an agent reads the list during a session — per DEC-249, not enforcement. D06-012 (P2). D-019.

**Decision.**
- Remove Rules 8 and 9 from CLAUDE.md's "Programme rules" list.
- Add Rule 8's substance to `PATTERNS.md` as a code-review heuristic: "prefer deterministic over model; a model call is a budget item, not a default."
- The programme rules shrink from nine to seven.

**Rejected.** *Option 2 (keep Rule 9, drop Rule 8 only)*: Rule 9 is redundant. *Option 3 (gate both)*: Rule 9's gate already exists; gating Rule 8 adds tooling for a heuristic.

**Owner notes.** None. Option 1 chosen.

---

## DEC-347: Integration tests use transaction-rollback fixture for isolation
**Date:** 2026-11-17 · **Status:** ✅ ACCEPTED (owner, audit-2026-11)

**Context.** All integration tests share the live Neo4j; running them during eval generation risks corrupting snapshots. CLAUDE.md's memory notes this risk. D07-b-006 (P2). D-020.

**Decision.**
- Add a session-level pytest fixture that snapshots and restores Neo4j DB state via transaction rollback (or full dump/restore).
- Tests run against a consistent baseline; the eval generation corpus is not at risk from integration test pollution.

**Rejected.** *Option 1 (separate Neo4j on port 7688)*: operational overhead for one container. *Option 3 (Makefile warning only)*: not enforcement.

**Owner notes.** None. Option 2 chosen.

---

## DEC-348: Surviving API routes; dual dialogue transports ratified as transport adapters
**Date:** 2026-11-17 · **Status:** ✅ ACCEPTED (owner, audit-2026-11)

**Context.** `POST /v1/dialogue` and `WS /v1/ws/dialogue` both call `DialogueHandler.handle()`. Rule 7 (one path per concept). Many routes may have no real consumers outside tests. D09-011 (P2). D-021.

**Decision.**
- Keep a route only if a real consumer calls it: `demo_game` runtime code (including seeders) or `server_ui/` (dashboard), plus `/health`, `/readiness` and `GET /setup/*`.
- Dashboard routes reuse game routes where data is the same (one route per concept, Rule 7). A dashboard-only route for an operator function lives on the internal admin port (DEC-330).
- Delete every other route with its tests; repoint `quickstart`, `make hello` and e2e scenarios.
- Both dialogue transports survive: REST for studio backends, WS for in-game streaming. This is intentional transport duality, not duplicate domain concepts — Rule 7 does not apply to transport adapters.

**Rejected.** *Delete REST endpoint*: constrains studio integration patterns. *Delete WS endpoint*: breaks in-game token streaming.

**Owner notes.** None. Approved: public-interface (route removal).

---

## DEC-349: Per-case `judge_prompt` strings in eval case YAML are fixture data; exempt from prompt-placement rule
**Date:** 2026-11-17 · **Status:** ✅ ACCEPTED (owner, audit-2026-11)

**Context.** 43 eval case YAML files contain inline `judge_prompt` strings passed verbatim to the LLM judge. CLAUDE.md requires all prompt strings to live in `prompts/`. D08-005 (P2). D-022.

**Decision.**
- Per-case evaluation criteria are fixture data, not runtime prompts. They are exempt from the prompt-placement rule.
- `prompts/` continues to hold all runtime LLM prompts (versioned, hashed, tracked for behaviour changes).
- This entry is the authoritative exemption; no code change is required.

**Rejected.** *Option 1 (move to prompts/eval/criteria/)*: confuses runtime and eval content in one directory. *Option 3 (hybrid length rule)*: arbitrary line threshold.

**Owner notes.** None. Option 2 chosen.

---

## DEC-350: `dependency_singletons.py` dissolved; callers inline `FastAPI Depends()`
**Date:** 2026-11-17 · **Status:** ✅ ACCEPTED (owner, audit-2026-11)

**Context.** `dependency_singletons.py` has 20+ live callers and cannot be deleted without a migration. It is a module-level mutable state bag that creates hidden coupling. D04-src-api-002, D03-src-api-005. D-023.

**Decision.**
- Keep `api/__init__.py` re-exports (idiomatic Python, not hidden coupling).
- Dissolve `dependency_singletons.py` by inlining `FastAPI Depends()` at each of its 20+ call sites.
- No module-level mutable state bag remains.

**Rejected.** *Option 1 (keep both indefinitely)*: `dependency_singletons` is module-level state, not a re-export. *Option 2 (mark as T-phase blocker)*: unnecessary blocking.

**Owner notes.** None. Option 3 chosen.

---

## DEC-351: Eval report deletion sequence: T22.5 → T22.2 → T30.1
**Date:** 2026-11-17 · **Status:** ✅ ACCEPTED (owner, audit-2026-11)

**Context.** 779 committed eval report JSON files + 14 `.bak` files add ~15,000 lines. `check-cited-reports` in `make check` currently passes by counting these files; deleting them before removing the gate would red the build. D08-002 (P2). D-024.

**Decision.**
- Execute the mandatory sequence:
  1. T22.5 archives `CODEBASE_REVIEW.md` (the file holding the citations).
  2. T22.2 merges `check-cited-reports` into `check-ledger-ids`, removing the per-file check.
  3. T30.1 deletes the eval report files and `.bak` files.
- T30.1 is sequenced after T22 in ROADMAP.md, so the loop enforces the order.

**Rejected.** *Option 2 (remove check-cited-reports immediately)*: T22.2 already implements step 2. *Option 3 (keep reports permanently)*: 15,000 lines of orphaned data.

**Owner notes.** None. Option 1 chosen. Approved: file-deletion.

---

## DEC-352: Distortion YAML and quest template paths are `Settings`-driven
**Date:** 2026-11-17 · **Status:** ✅ ACCEPTED (owner, audit-2026-11)

**Context.** `prompts/distortion/distortion.yaml` has a hardcoded path in `prefix_loader.py:32`; `prompts/dialogue/quest_templates/` has hardcoded paths in `quest.py:138–139`. Moving these files atomically as part of the layout cleanup would require simultaneous loader updates. D11-006, D11-007. D-025.

**Decision.**
- Replace hardcoded paths with `Settings.distortion_yaml_path` and `Settings.quest_template_dir`.
- After that, the files can be moved freely in a separate layout commit without code changes.

**Rejected.** *Option 1 (move + update loaders atomically)*: a large commit that cannot be verified incrementally. *Option 3 (leave in prompts/ forever)*: blocks future layout flexibility.

**Owner notes.** None. Option 2 chosen.

---

## DEC-353: One README per top-level folder with `check-folder-readmes` gate
**Date:** 2026-11-17 · **Status:** ✅ ACCEPTED (owner, audit-2026-11)

**Context.** There are no per-folder README files. Per-folder docs that list files go stale quickly (the reason CLAUDE.md points to sources instead of copying them, DEC-249). D-026 proposes short READMEs (≤30 lines: purpose, what belongs, what does not, entry points, where to read more; no file listings).

**Decision.**
- One `README.md` per top-level folder (≤30 lines each).
- None inside `src/npc_engine/` packages or test folders that mirror `src/` (those use `__init__.py` docstrings).
- A `check-folder-readmes` gate verifies every top-level folder has one and each is under the line cap.
- Root `CLAUDE.md` names the convention.
- Written after the DEC-329 layout moves so each README is written once for the final layout.

**Rejected.** *Option 2 (every folder and subfolder)*: stale file listings inside packages. *Option 3 (nested CLAUDE.md files)*: read only by models, not humans.

**Owner notes.** Default option 1 chosen.
