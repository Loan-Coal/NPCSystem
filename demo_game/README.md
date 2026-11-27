# `demo_game/` — Demo game client

The Raven's Hollow showcase scenario: a client-side script that drives the NPC Engine
through the scripted demo, verifying gossip propagation and dialogue coherence.

## Belongs here

- `client/` — HTTP + WebSocket client helpers for the demo.
- `seeds/` — world seed data (NPCs, locations, relationships); NPC ids are stable.
- `scenarios/` — scripted playthrough runners.
- `runners/` — per-scenario entry points.

## Does not belong here

The NPC Engine server lives in `src/`. Eval scripts live in `evals/`.
Gate scripts live in `scripts/`.

## Entry points

`make demo-video` — run the full scripted demo (requires the eval stack up and seeded).
`docs/DEMO_SCRIPT.md` — step-by-step walkthrough of what the demo shows and verifies.

## Read more

- `docs/DEMO.md` — demo setup and expected outputs
- `planning/CLAUDE.md` — seed NPC ids are stable; never rename them
