# NPC Engine

A game backend service that gives non-player characters persistent knowledge, relationships, and emotional state — driving natural conversations and off-screen world simulation via Neo4j + local LLM.

## What's done

| Area | Status |
|---|---|
| Graph layer (Character, Event, Location, WorldState nodes + edges) | ✅ |
| Type registry (base_nodes/*.yaml, base_edges/*.yaml, extension fields, enum extensions) | ✅ |
| Auth middleware (Bearer token, scope inheritance graph_admin ⊃ graph_write) | ✅ |
| Idempotency (header-enforced, Neo4j-persisted) | ✅ |
| Dialogue engine (context tiers A/B, LLM call, response parse, relation mutation) | ✅ |
| Dialogue context cache (in-memory, TTL + graph-version invalidation) | ✅ |
| LLM failure returns 503 (`llm_unavailable`, `llm_timeout`, `llm_invalid_output`, `llm_output_blocked`) | ✅ |
| Gossip engine (deterministic distortion, KNOWS_ABOUT propagation) | ✅ |
| Event engine (event pool, location scoping, awareness seeding) | ✅ |
| Emotion engine (valence/arousal/label, decay, dialogue mood update) | ✅ |
| Quest lifecycle (offer → accept → progress → evaluate → reward) | ✅ |
| Embedding reconciler (UNION ALL label-filtered scan, is_active exclusion) | ✅ |
| Scheduler (realtime + game_driven clock, tick lease) | ✅ |
| Generic graph API (registry-driven, pagination, generic node/edge CRUD) | ✅ |
| Schema introspection endpoint (`GET /v1/schema/registry`) | ✅ |
| Eval harness (Layer 1+2 matchers, markdown report, `make eval`) | ✅ |
| E2E scenario tests (transcript output, `make scenarios`) | ✅ |
| Docs (ARCHITECTURE.md, DATA_MODELS.md, BUSINESS_REQUIREMENTS.md, RELEVANCE_WEIGHTS.md) | ✅ |

## What's next

**[planning/specs/BACKLOG.md](planning/specs/BACKLOG.md) indexes the open tasks** (one spec file each in
[planning/specs/](planning/specs/); `planning/ROADMAP.md` was retired on 2026-12-09); open problems are in
[planning/ISSUES.md](planning/ISSUES.md).

This section used to list seven items by hand. It is a pointer now because five of the
seven had been delivered and nobody had come back to cross them off: prompts moved into
versioned YAML under [prompts/](prompts/), `tone_judge` became a live LLM judge rather
than a stub, and three of the remaining items cited a `proposals/` directory the repo no
longer has. A hand-maintained roadmap in a README competes with the roadmap and loses
(R4.6).

## Quick start

```bash
# Requirements: Python 3.14+, Neo4j 5, Ollama with qwen2.5:7b

# On Windows, BEFORE cloning. Without it the checkout aborts with
# "fatal: unable to checkout working tree" and leaves the tree incomplete:
# some paths under planning/archive/ exceed the 260-character default.
git config --global core.longpaths true

cp .env.example .env   # .env is gitignored; only .env.example is tracked
uv sync --frozen --extra dev

# NEO4J_PASSWORD must be set in .env — the stack refuses to start on a default
# credential (R5.5). The app image is baked, not bind-mounted, so `make demo` rebuilds
# it and verifies the running build SHA; use `make demo-stale` to skip that.
docker compose up -d   # start Neo4j + API server
make hello             # seed one NPC, send one turn, print reply (hello-world check)
make chat NPC=<npc_id> # interactive REPL: type lines, get npc_response/emotion/relation_deltas

# Run unit tests:
make test

# Run integration tests (needs the test compose override, DEC-232 — the base
# compose alone does not publish bolt to the host):
docker compose -f docker-compose.yml -f docker-compose.test.yml up -d neo4j
NEO4J_URI=bolt://localhost:7687 NEO4J_USER=neo4j NEO4J_PASSWORD=password   make test-integration

# Run eval cases (requires running server):
make eval
```

## Upgrading image tags

`Dockerfile` and `docker-compose.yml` pin exact patch tags (e.g. `python:3.14.10-slim`,
`neo4j:5.26.34`). To move to a newer release: `docker pull python:3.14-slim` (or the new
major) and note the patch version it resolves to, then edit the `FROM` line in `Dockerfile`
and the `image:` line in `docker-compose.yml` to match, and run `docker compose build app`.

## Running the evals

Eval cases marked `requires_world: demo` need the demo world loaded before they run.

```bash
make eval-stack-up          # build and start the isolated eval stack (port 8001)
make eval-stack-seed        # seed the demo world into it (make demo-seed equivalent)
make eval                   # run all eval cases against the eval stack
# or run one case:
python -m evals.runner --case <case_id> --base-url http://localhost:8001
```

## The anti-hallucination guarantee is not currently published

Retired as a claim on 2026-09-02 (DEC-250). Measured on that date, through the same
expectation set the engine is scored with and with both LLM judges live: a canned hedge that
asserts nothing scores **37/37 = 1.000** on the adversarial battery, against the engine's
0.8468 — and `tone_judge`, one of the four expectations injected into every guard case, has
κ=0.8493 with a 95% CI of [−0.0100, 1.0000].

The battery therefore does not distinguish the engine from a fixed string, and the judge
licenses no publication. **No anti-hallucination rate is published anywhere, and none should be
quoted.** The battery, the judges and the calibration are retained as regression tests — a
smoke alarm, not a measuring instrument. The citation policy below still governs any number
that is quoted.

## Quoting eval metrics

Any published rate or kappa in this file (guard rate, capability rate, per-scorer
calibration kappa, ...) must carry a machine-checked citation immediately after it:

```
<value> of guard turns pass.
<!-- metric gen_id="<gen_id>" field="guard_rate" value="<value>" n="<n>" -->
```

`field` is `adversarial_rate`, `anti_hallucination_rate`, `capability_rate`, or
`kappa:<scorer>`.

There is deliberately no `guard_rate`. It was retired by DEC-243: it aggregated two
populations scored by different expectation sets — `case_adv_*`/`case_neg_*` on the YAML
battery, `ah_demo_*` on `refusal_judge` and `anti_hallucination_grounded` — so one number
meant two things. Measured on `k3_77688e7_regen1` the two sit 6.4 pp apart (0.8468 over
n=111 against 0.9106 over n=123), and the easier battery was more than half the
denominator. Cite the population you mean; a citation naming `guard_rate` fails the build.
`tests/unit/evals/test_readme_numbers_are_sourced.py` resolves every citation against the
committed artifact it names and fails the build on any mismatch — see
`docs/SCORER_TRUST_POLICY.md` for what kappa licenses publication in the first place, and
`docs/EVAL_METHODOLOGY.md` for what each metric measures and does not measure. Never quote
a number here without one of these comments.

## Key files

| File | Purpose |
|---|---|
| [src/npc_engine/main.py](src/npc_engine/main.py) | FastAPI app entry point and lifespan |
| [src/npc_engine/config.py](src/npc_engine/config.py) | All environment settings |
| [src/npc_engine/engines/dialogue/](src/npc_engine/engines/dialogue/) | Dialogue orchestration, LLM pipeline |
| [src/npc_engine/type_registry/](src/npc_engine/type_registry/) | Schema contracts and runtime registry |
| [src/npc_engine/retrieval/](src/npc_engine/retrieval/) | Context assembly, cache, embedding reconciler |
| [demo_game/fixtures/canned/](demo_game/fixtures/canned/) | Canned response YAML files (eval fixtures) |
| [evals/](evals/) | Eval runner, matchers, cases, reports |
| [e2e/scenarios/](e2e/scenarios/) | E2E story scenarios with transcript output |
| [docs/overview.md](docs/overview.md) | Repo layout, stack, and where things live |
| [docs/RELEVANCE_WEIGHTS.md](docs/RELEVANCE_WEIGHTS.md) | Relevance weight formula and examples |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Full architecture doc |
| [planning/specs/BACKLOG.md](planning/specs/BACKLOG.md) | The open tasks (one spec file each in `planning/specs/`) |

`make check-readme-paths` fails on any link in this file that points at nothing, so the
table cannot drift back to a source layout the repo no longer has (R4.6).
