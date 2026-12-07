# NPC Engine — Documentation Overview

NPC Engine is a game backend that gives non-player characters persistent memory,
relationships, and emotional state — enabling natural-feeling conversations and an
off-screen living world via Neo4j + local LLM.

Designed as a plugin for Unity and Unreal Engine games. Exposes a clean HTTP +
WebSocket API so any game engine can integrate without depending on internal
implementation details.

---

## For game developers

| Document | What it covers |
|---|---|
| [BUSINESS_REQUIREMENTS.md](BUSINESS_REQUIREMENTS.md) | Product vision, target clients, and non-functional requirements |
| [ENGINES.md](ENGINES.md) | Engine capability catalog — every domain engine, its business capability, tick cadence, and linked API routes |
| [ARCHITECTURE.md](ARCHITECTURE.md) | System overview, data flow diagrams, middleware stack, extension points |
| [API.md](API.md) | Complete HTTP + WebSocket API reference (public `/v1`, graph, and admin) with authentication and curl examples |
| [DATA_MODELS.md](DATA_MODELS.md) | Neo4j graph schema: nodes, edges, constraints, indexes, and game schema extensibility |
| [RELEVANCE_WEIGHTS.md](RELEVANCE_WEIGHTS.md) | Context scoring formula that controls what each NPC "thinks about" during dialogue |
| [PROMPT_DESIGN.md](PROMPT_DESIGN.md) | Two-stage LLM dialogue pipeline: planner, realizer, context skeleton, and token budget |

**Quick start:** see [README.md](../README.md) for setup instructions, Docker commands,
and `make` targets.

---

## For contributors and maintainers

The developer playbook lives in [planning/](../planning/). These files are
read at the start of every session and are not intended for external audiences.

| File | Purpose |
|---|---|
| [CLAUDE.md](../planning/CLAUDE.md) | Working rules: layer model, coding standards, docstring format, testing discipline |
| [ROADMAP.md](../planning/ROADMAP.md) | Feature phases, dependency order, and definition of done per feature |
| [ISSUES.md](../planning/ISSUES.md) | Persistent issue log — read at the start of every session, updated throughout |
| [DECISIONS.md](../planning/DECISIONS.md) | Architecture decision log — append-only; records context, options, and consequences |
| [PATTERNS.md](../planning/PATTERNS.md) | Reusable code patterns and anti-patterns discovered during development |
| [SKILLS_QUEUE.md](../planning/SKILLS_QUEUE.md) | **RETIRED 2026-09-01 (R4.5).** Kept read-only. Do not append; open questions go in [DECISIONS.md](../planning/DECISIONS.md). |
| [proposals/](../planning/proposals/) | Historical `PROJECT_PLAN_v1.*.xml` and an older phase 0–13 roadmap. |

See [CONTRIBUTING.md](../CONTRIBUTING.md) for setup, test commands, and the pre-merge checklist.

---

## Top-level layout

One line per top-level folder; each links to its own README.

| Folder | What it is |
|---|---|
| [contracts/](../contracts/) | Node/edge type YAML contracts for the type registry |
| [demo_game/](../demo_game/) | Demo world seed data, canned responses, and fixtures |
| [docs/](../docs/) | Developer and game-studio documentation |
| [e2e/](../e2e/) | End-to-end scenario tests and boot-check scripts |
| [evals/](../evals/) | Eval harness, cases, matchers, and reports |
| [planning/](../planning/) | Project working memory: roadmap, issues, decisions, patterns |
| [prompts/](../prompts/) | Versioned LLM prompt YAML (runtime + eval-judge) |
| [scripts/](../scripts/) | Dev tooling: layer check, dead-surface check, loc ratchet, etc. |
| [server_ui/](../server_ui/) | Designer dashboard static UI |
| [src/](../src/) | Python package `npc_engine` — all production code |
| [tests/](../tests/) | Unit and integration test suites |

---

## Type registry

The type registry (`src/npc_engine/type_registry/`) enforces node and edge contracts at
runtime. Adding a new node type requires two things: one YAML contract file under
`contracts/` (or the game schema directory), and hand-written Cypher in `src/npc_engine/graph/`
for each graph operation the new type needs.
