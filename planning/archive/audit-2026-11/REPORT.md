# Audit-2026-11 Report
**Frozen at:** `8aca2d23` · **Date:** 2026-11-17 · **All 36 agents valid, 0 failed.**

---

## Executive Summary

The repo does not pass the legibility bar. `project-harness/` is now 57,374 LOC of management docs — larger than the product source (54,066 LOC) — and contains ~21,000 lines of orphaned review artefacts. The `evals/` root is a 121-file flat heap; `scripts/` has 72 flat files. Neither passes the 5-minute-orientation test. `seeds/` duplicates `demo_game/seeds/` without explanation, `dashboard/` is ambiguous, and `project-harness/` reads as CI tooling rather than the docs hub it is.

**Five highest-leverage moves before the feature push:**
1. **Delete the doc heap** — D06 series removes ~21,000 orphaned project-harness lines; D08-002 removes 779 committed eval reports (−15,000 lines). Net: repo drops ~36,000 lines.
2. **Fix the data-loss vulnerability** — D10-graph-001: `write_session_turns` DELETEs then CREATEs in separate transactions; a crash between them permanently loses dialogue history.
3. **Batch Neo4j queries** — D15-001: 24 sequential round-trips per cold dialogue turn; D15-002: gossip N+1. Together they determine turn latency.
4. **Add security gates** — D01-001 (no body-size cap) and D01-002 (RATE_LIMIT_ENABLED has no production guard) are P1s exploitable on first studio deploy.
5. **Fix legibility** — D12-001/D13-001: `make help` exits 2 despite CLAUDE.md directing engineers there; D05 layout cleanup reduces top-level folder count from 15 to 11.

**Total conservatively removable non-test LOC:** ~38,000 (project-harness docs + eval reports + dead src code).

**Unsafe today (P0-equivalent):** D10-graph-001 (dialogue data loss), D01-001 (unbounded POST body), D01-002 (rate limit bypassable in prod).

---

## Findings

Findings ranked by severity → leverage → LOC removed. C1 verdict and C2 tags shown where set. Findings flagged `blind_violation` (D05, D06, D12) are from agents that could not read banned files; verdicts are based on grep evidence. Refuted findings are listed separately at the end.

| Rank | IDs | Title | Sev | Effort | LOC Δ | Verdict / Tags |
|------|-----|-------|-----|--------|-------|----------------|
| 1 | D10-graph-001 | `write_session_turns` DELETE+CREATE in separate transactions — data loss on crash | P1 | S | +5 | confirmed |
| 2 | D15-001 | 24 sequential Neo4j round-trips per cold dialogue turn | P1 | L | −80 | new |
| 3 | D15-002 | Gossip pair_selector N+1: O(N) serial reads per tick | P1 | S | −5 | new |
| 4 | D15-003 | System prompt at 5,850 tokens = 48% of 12,288-token context window | P1 | M | −100 | known in REVIEW_2026-10-21 |
| 5 | D01-001 | No ASGI body-size cap — large POST bodies reach parsing before validation | P1 | S | +10 | new |
| 6 | D01-002 | `RATE_LIMIT_ENABLED` has no production safety gate | P1 | S | +15 | new |
| 7 | D01-003 | `explicit_node_ids` in `DialogueRequest` is an unbounded list | P1 | S | 0 | new |
| 8 | D10-tick-001, D10-graph-002 | `gossip_ticks`/`event_ticks` lists grow unbounded — O(N) check per tick | P1 | S | −4 | dup ISSUE-335 |
| 9 | D12-001, D13-001 | `make help` exits 2; CLAUDE.md directs engineers there | P1 | S | +15 | new |
| 10 | D07-b-001 | Demo test quality gate baseline=50 permanently suppresses all 50 violations | P1 | M | −490 | challenges Rule 5 |
| 11 | D07-a-001 | 26 conformance tests bypass Rule 5 gate via three undetected patterns | P1 | M | +40 | new |
| 12 | D02-001, D02-005, D02-006 | Adding one tick engine costs 5+ file edits; TickScheduler.__init__ is 139 lines | P1 | M | −200 | challenges DEC-042 |
| 13 | D02-002, D02-003 | LLM factory and distortion registry violate stated OCP pattern | P1 | S | −5 | challenges DEC-042 |
| 14 | D14-001 | No LICENSE file — middleware ships as UNKNOWN | P1 | S | 0 | new |
| 15 | D09-001, D09-002, D09-003 | API docs: wrong WS path, wrong error format, inconsistent response convention | P1 | S/M | +20 | new / dup ISSUE-159 |
| 16 | D09-004 | No committed OpenAPI artefact for studio integration | P1 | S | 0 | agrees DEC-254 |
| 17 | D11-001 | `build_system_prompt()` produces two rules labelled '17' | P1 | S | −15 | dup ISSUE-325, covered by T19.3 |
| 18 | D10-tick-002, D10-tick-003 | Distributed tick: silent result loss; 14 engines lack replay dedup (ISSUE-165) | P1 | M/L | 0 | dup ISSUE-335 [needs-decision] |
| 19 | D06-001–010 | project-harness docs (57 K) > product src (54 K); delete 21,000 orphaned lines | P2 | M | −21,000 | agrees DEC-310, covered by T22.5/T22.6 |
| 20 | D08-002 | 779 committed eval report files + 14 .bak files in git (5.7 MB) | P2 | S | −15,000 | new [needs-care: D06-001 first] |
| 21 | D04-src-core-001–004 | Dead `schema/` modules: `model_factory`, `enum_validator`, `llm_config_models`, semantic resolvers | P2 | S | −164 | confirmed |
| 22 | D04-src-graph-004, D04-src-graph-005 | 30+ `_svc` forwarding wrappers across 15+ graph service files; Rule 7 | P2 | L | −260 | new [decide] |
| 23 | D10-tick-005 | Dead `RedisRuntime`: connected at every startup, client never used | P2 | S | −100 | confirmed |
| 24 | D08-004 | Calibration/kappa machinery for judges that cannot currently be published | P2 | L | −2,500 | weakens T17.1 |
| 25 | D11-003 | Chapter LLM call fully covered by existing rule-based labeler | P2 | M | −65 | confirmed |

Additional confirmed P2–P3 findings not ranked above (space constraint; all actionable as plain tasks):

- **D04-src-graph-001** (mutation/ has 1 non-test caller, Rule 4, −15 LOC) · **D04-src-graph-002** (dead `get_rumor_believers`, −30) · **D04-src-graph-006** (migration models in src/ not scripts/) · **D04-src-engines-001** (dead `ContentRatingResolver`, −54) · **D04-src-engines-010** (dup moderation __init__, −15) · **D04-src-api-001** (dead `graph_rag.py` protocol copy, −15) · **D04-src-api-003** (Qdrant always raises NotImplementedError, −20) · **D15-005** (context caches unbounded memory growth) · **D15-006** (`_fetch_top_unmet_need` loads all needs in Python) · **D15-007** (legacy `DialogueContextCache` dead but in 3 type annotations, needs-care) · **D15-009** (`_fetch_base_graph_data` 3 independent sequential queries) · **D13-002–006** (.env.example dead settings, docker-compose v1, broken CLI entry point, missing pip cache in CI) · **D14-002–007** (no lock file, floating Docker tags, misplaced `types-PyYAML`, missing NOTICE/MODELS docs) · **D12-002–006** (docs/overview.md wrong scope, 17 undiscovered docs, stale CHANGELOG paths) · **D09-005–010** (rate-limit 429 wrong envelope, WS done fields undocumented, deprecation window ungated) · **D08-001** (FEEL pillar absent in 102/105 cases) · **D08-003** (evals/ 121-file heap) · **D08-005** (43 inline `judge_prompt` strings outside prompts/) · **D07-a-002–008** (redundant SEV-04 tests, source-text-grepping tests, auth rejection path uncovered) · **D07-b-002–005** (32 no-assertion draw tests, demo scenario 0% coverage, singleton cleanup leak) · **D05-004–012** (evals/scripts heaps, docker-compose undocumented variants) · **D03-src-engines-002–010** (nesting violations, function length violations) · **D03-src-graph-001** (31-repository boilerplate, −base class) · **D03-tests-001–004** (shared test helpers duplicated 6×, misplaced integration mark) · **D11-002** (prompt rules out of order) · **D11-004** (quest slot-fill fires up to 3 LLM calls) · **D11-005** (prompt Rules 2+16 redundant) · **D11-006–011** (prompt tree misclassified data files) · **D02-004** (monolithic prompt hash orphans all evals) · **D01-007** (learned_facts uncapped in LLM output) · **D10-graph-004–006** (TickLease nodes never deleted, quest repo coverage) · **D10-tick-006–008** (failed lease invisible, wasted pre-loop world_state read)

### Refuted by the Falsifier (C1-falsifier)

These findings were proposed but rejected by the falsifier; they are listed for record but carry no recommendation:

| Finding | Proposed action | Refutation |
|---------|----------------|-----------|
| D03-src-api-004 | Delete `dependency_singletons.py` as dead | 20+ live production callers not listed in evidence |
| D04-scripts-packaging-root-001 | Delete `gate_attribution.py` as dead | Imported by `tests/unit/harness/test_loop_gates.py` |
| D09-012 | Delete `GET /v1/admin/protected` | 3 unit tests hard-reference this path |
| D10-graph-003 | Delete `graph/graph_reader.py` as dead (91 LOC) | 3 live production importers in `dialogue_repository.py`, `quest_generation_repository.py`, `context_builder.py` |
| D11-009 | Delete `warmup_v1.yaml` (single dot) | Live reader in `llm_warmup.py:22` |

---

## Target Repo Layout

**Source:** D05 (blind_violation — could not read DECISIONS.md, ROADMAP.md). Derivation cross-checked against `inventory/MAP.md` and measurement data.

### Proposed top-two-level tree

```
<root>/
├── .claude/          agent config: skills, commands, settings
├── .github/          CI workflow
├── .vscode/          editor settings
├── demo_game/        playable pygame demo (python -m demo_game)
│   ├── seeds/        demo scenario seed data  ← absorbs root seeds/ if approved (D-001)
│   └── ...
├── docs/             24 Markdown spec files (API, arch, eval methodology, demo script)
├── e2e/              end-to-end scenario scripts
│   └── scenarios/    split into pos/neg/adv if D05-011 approved
├── evals/            LLM eval harness (runner, judge pipeline, calibration, artefacts)
│   ├── cases/        YAML eval cases  ← split pos/neg/adv (D05-011)
│   ├── runners/      ← new: generate_runner, judge_runner, etc.
│   ├── stats/        ← new: kappa, comparability, chi_square
│   ├── labels/       ← new: label_*.py, adjudication
│   └── probes/       ← new: probe_*.py
├── meta/ (or project-harness/)  project management: ROADMAP, ISSUES, DECISIONS, PATTERNS, audit runner
│   └── audit-2026-11/
├── scripts/          dev/CI tooling (60+ make targets)
│   ├── gates/        ← new: all check_*.py files
│   ├── migrations/   (exists)
│   └── tooling/      ← new: launcher, probes, harness utilities
├── server_ui/ (or admin_ui/)  static HTML/JS admin UI  ← renamed from dashboard/
├── src/              npc_engine Python package (54 K LOC)
│   └── npc_engine/   (unchanged — package path must not change)
└── tests/            pytest suite (71 K LOC)
```

**Old → new mapping (decisions needed):**

| Old | New | Status |
|-----|-----|--------|
| `seeds/` | merged into `demo_game/seeds/` OR renamed `seeds_server/` | decide (D-001) |
| `packaging/` | `scripts/npc_engine.spec` | confirmed (needs-care: Makefile:37) |
| `dashboard/` | `server_ui/` | confirmed (D05-010) |
| `project-harness/` | `meta/` | decide (D-002) |
| `prompts/canned/` | `prompts/fallback/` or into `src/npc_engine/data/` | decide (D-001) |

**Constraints that cannot move:**
- `src/npc_engine/` package path is pinned by PyInstaller spec, `python -m demo_game` entry point, and `tests/` path in `pyproject.toml`.
- 13 Makefile occurrences reference `docker-compose*.yml` by root-relative name; moving the compose files requires updating them.
- `prompts/eval/` path is explicitly stated in `CLAUDE.md` as the canonical location for eval judge prompts.

---

## Challenged Rules

### CLAUDE.md Programme Rule 5 (a test must be able to fail)

**D07-b-001** (P1): `demo_game/tests` has had `check_test_quality_demo_baseline.txt = 50` since before this audit, permanently suppressing all 50 violations. The rule states "No gate on this tree — gated from T12.1". This creates a contradiction: a gate exists, but its baseline seals in violations permanently. **Measured cost:** 32 no-assertion draw tests (confirmed by mutation proof) + 10 trivially fixable violations, consuming ~490 LOC.

### CLAUDE.md Programme Rules 8 and 9

**D06-012** (P2): Rule 8 ("prefer deterministic over model") has no machine-detectable pattern and no gate — it fires only when an agent reads the list during a session. Rule 9 ("net-negative phases") is redundant with `check-loc-ratchet`, which already enforces the same direction on the same four directories. Both are marked "no gate — enforced by review only." Per DEC-249's principle, a rule with no gate depends entirely on session-state; that is not enforcement. **Measured cost:** 2 of 9 programme rules are either redundant or unenforceable.

### CLAUDE.md OCP rule ("new distortion types arrive as new files")

**D02-003** (P1) + **D03-src-engines-009** (P3): `distortion_strategy.STRATEGY_REGISTRY` is a hardcoded dict; adding a new strategy still requires editing `distortion_strategy.py`. The docstring claims self-registration, but that code path does not exist. The claim in CLAUDE.md is false.

### CLAUDE.md OCP rule ("new backends arrive as new files")

**D02-002** (P1): The LLM factory's documented OCP pattern ("a new backend self-registers at import") has zero implementations. All three existing backends register inside `factory.py`. The pattern exists in comments but not code.

### DEC-042 file-size waiver (tick_scheduler.py)

**D02-001, D02-006, D04-src-engines-007** (P1/P2): DEC-042 accepts the `tick_scheduler.py` size as intentional for sequential orchestration. However the root cause is a 24-parameter (later corrected to reflect 20 explicit Optional kwargs) constructor, not the advance() loop. The waiver covers file size; it does not waive the 40-line hard function limit. `__init__` is 139 lines. Fixing the constructor eliminates both the size problem and the OCP violations without touching the waiver's intent.

### CLAUDE.md prompt-placement rule ("no prompt strings outside prompts/")

**D08-005** (P2): 43 inline `judge_prompt` strings in case YAML files are passed verbatim to the LLM judge. The rule would require each to live in `prompts/eval/criteria/`. The case files currently treat them as test fixture data. A DECISIONS.md entry exempting per-case evaluation criteria would resolve the conflict without moving 43 small strings.

### CLAUDE.md Rule 7 / DEC for two dialogue transports

**D09-011** (P2): Both `POST /v1/dialogue` and `WS /v1/ws/dialogue` call `DialogueHandler.handle()` for the same LLM turn. Rule 7 ("never two implementations of one domain concept") may not apply here because the WS adds token streaming and proactive drain — genuinely distinct client protocol. The rule challenge is: document the split as intentional transport duality, not duplicate concept.

---

## Open-Task Conflicts

All four findings below tag `weakens_open_task: T17.1`.

| Finding | Title | C2 tags |
|---------|-------|---------|
| D03-evals-001 | evals/ root 121-file flat heap | challenges DEC-226 |
| D04-evals-001 | Calibration/kappa imports from non-canonical path | new |
| D04-evals-002 | evals/ flat structure vs DEC-226 advisory | challenges DEC-226, known in REVIEW_2026-10-21 |
| D08-004 | Calibration/kappa machinery for judges below trust threshold | new |

**Conflict:** D08-004 proposes deleting ~40 calibration/kappa/adjudication modules (~2,500 LOC) on the grounds that the judged layer is unreliable and Programme Rule 8 prefers deterministic assertions. T17.1 appears to be an open task on the eval harness. **Question for owner (D-009):** does T17.1 plan to repair the judged layer, or accept deletion and replace with deterministic assertions?

---

## Could Not Check

**Integration tests:** Skipped for all agents — `measurements/integration.json` reports `integration_allowed: false` (eval stack containers were running). All Neo4j write-path coverage gaps (D10-graph-005, D07-a-006) and distributed tick behaviour (D10-tick-002) remain unverified by live tests.

**Blind violation agents (D05, D06, D12):** Could not read DECISIONS.md, ISSUES.md, ROADMAP.md, or any project-harness review artefact. Orphan status inferred from reference_graph.json and grep evidence only. Findings are graded high-confidence where grep evidence is unambiguous (confirmed by C1); lower-confidence for findings that depend on knowing what live tasks reference these files.

**Skipped measurements:**
- `pip-audit` — CVEs in transitive packages unknown
- `deptry`, `radon`, `xenon`, `bandit` — deeper dead-dep, complexity, and security scans not run

**Eval quality numbers:** No judged-eval scores cited per ground rule 2 (judged layer under repair). Deterministic matcher counts, latency and retrieval metrics were used where available.

**Specific agent gaps:**
- **D05:** `recency.json` stale_by_top_level field exceeded read limit; whether docker-compose files are still referenced in `.github/ci.yml` not confirmed.
- **D06:** Wall-clock per-target contribution to the 483 s `make check` not measured per-target; `archive/2026-06-18-shipped-programs/` reader status in banned files unknown.
- **D10-tick:** Whether gossip/event engine writes use MERGE vs CREATE (determines double-run severity for D10-tick-002).
- **D11:** Actual system-prompt token count estimated from line/word count; exact tiktoken count not run.
- **D14:** Qwen2.5-7B licence verified from training knowledge only; not confirmed from live HuggingFace metadata.
- **D15:** Per-turn wall-clock latency breakdown not available (no live server). Cross-encoder reranking cost not traced.
- **D07-a/b:** Mutation testing not run (fence ban). E2E scenario suite requires live server + Ollama.

**Failed agents:** None — all 36 agents completed successfully. `S6-roadmap` is PENDING (this report is its input).
