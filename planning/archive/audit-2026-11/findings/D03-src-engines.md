# D03 Maintainability — src-engines

**Scope:** `src/npc_engine/engines`, `scheduler`, `services`, `cache`
**Findings:** 10 | **P2:** 7 | **P3:** 3

---

## Top findings

### 001 P2·M — TickScheduler: 24-parameter constructor (scheduler)

The single largest maintainability cost in scope. `TickScheduler.__init__` takes 24 optional `TickEngine | None = None` parameters. Adding one engine costs edits across six locations: constructor signature, 65-line docstring, 24 body assignments, `_ordered_tick_engines()`, `_build_empty_response()`, and the DI wiring site. `_run_tick_body` accumulates complexity 15 entirely from 14 `if engine is not None` guards — finding 009 is a downstream symptom of this one. Fix: replace the 24 params with `engines: dict[str, TickEngine]`; complexity and LOC collapse together (est. −80 LOC).

### 002 P2·S — pair_selector: N+1 serial awaits + depth 4 (engines/gossip)

`select_pairs` calls `_fetch_goal_target_ids(repo, npc_id)` serially in a for-loop over unique NPC ids. Each gossip tick pays one database round-trip per NPC instead of one batched gather. The same loop nests to depth 4 (rule: max 3). Extracting `_build_goal_alignment_map(repo, unique_ids)` using `asyncio.gather` fixes both: parallel fetches and depth 3.

### 003 P2·S — cache/redis_runtime.py: 40% coverage (cache)

The only runtime file in `cache/` has four meaningful execution paths (connect happy, connect failed, close with client, close without client) and none are tested. The module's graceful-degradation design is correct; the gap is test-only. Four targeted unit tests with mocked Redis.from_url cover all paths without touching the source.

### 004 P2·S — memory_consolidation:consolidate: 80 lines, complexity 14 (engines/memory_consolidation)

The function contains a full LLM pipeline — fetch → prompt-build → llm-call → vividness-compute → persist — inline, with two nested exception blocks. Extracting `_build_consolidation_prompt(...)` (~20 lines, pure/testable) and `_compute_vividness(...)` (~10 lines) drops `consolidate` to ~35 lines and makes the prompt-building path independently unit-testable.

### 005–006 P2·S — ollama_adapter:stream depth 4 / quest_handler two functions over limits (engines/llm, engines/interaction)

`stream` nests `try → async with → async for → try → if` to depth 4. Extracting `_process_stream_chunk` removes the innermost nesting. `handle_claim_completion` (77 lines, complexity 11) and `handle_give_item_as_quest_claim` (60 lines, complexity 13) are both algorithmic (not delegation chains) and warrant genuine splits.

### 007 P2·S — 40-line rule misfires on linear-delegation orchestrators (rule challenge)

`dialogue_handler:handle` (73 lines, complexity 6) and `event_handler:run_tick` (87 lines, complexity 6) consist entirely of sequential method calls with no branching logic. Splitting them produces artificial seams with no independent reuse. The finding is not a bug — it is a signal that the 40-line rule needs a carve-out for pure-delegation functions (complexity ≤ 7). A decision is required before either function is touched.

### 008–010 P3 — gossip_handler waivers still open, duplicate LLM HTTP error handling

`gossip_handler` carries DEC-061 and DEC-140 waivers for two 90-line functions that are now splittable. `ollama_adapter` and `openai_adapter` each implement three identical HTTP-error exception branches (medium confidence — static read only; full verification requires reading both files together).

---

## Could not check

- **Integration tests skipped** (`integration_allowed: false` — eval stack containers were running). Could not confirm live Neo4j tick-scheduler lease dedup or gossip batch query behaviour.
- **Runtime LLM paths** — no Ollama instance available; coverage gaps at error-path lines verified by static analysis only.

---

## Effort summary

| Effort | Count | Key items |
|--------|-------|-----------|
| M | 3 | 001, 008, 010 |
| S | 7 | 002–007, 009 |

Highest-leverage single change: **001** (engine registry) cascades to fix **009** as a free side-effect.
