# `server_ui/` — Browser debug UI

A single-page debug console for the NPC Engine API. Served as static files; no
build step required.

## Belongs here

- `index.html` — the UI entry point.
- `css/` — stylesheet.
- `js/` — client scripts (`app.js`, `api.js`, `analytics.js`, `drafts.js`, `engines.js`).

## Does not belong here

The FastAPI server that serves this folder lives in `src/npc_engine/api/`.
E2E scenarios live in `e2e/`.

## Entry points

Open `index.html` in a browser pointed at the running server, or visit `/ui` on the
running app.

## Read more

- `docs/overview.md` — full developer guide
- `src/npc_engine/api/` — the route that serves these static files
