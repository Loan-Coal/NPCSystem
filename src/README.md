# `src/` — Python package root

The NPC Engine server package. All application code lives under `src/npc_engine/`.

## Belongs here

- `npc_engine/` — the FastAPI application and all domain layers (engines, graph,
  retrieval, services, API, config, utils, and so on).

## Does not belong here

Test code lives in `tests/`, eval harness in `evals/`, dev tooling in `scripts/`,
demo client in `demo_game/`.

## Entry points

`src/npc_engine/main.py` — creates and configures the FastAPI application.
`src/npc_engine/config/settings.py` — central Settings object (all env-var knobs).

## Read more

- `docs/ARCHITECTURE.md` — system architecture and the layer model
- `planning/CLAUDE.md` — layer rules, 40-statement function limit, coding standards
