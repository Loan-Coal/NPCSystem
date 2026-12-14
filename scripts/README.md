# `scripts/` — Dev tooling

Gate scripts and utility helpers invoked by `make` targets. No application code lives here.

## Belongs here

- `check_*.py` — `make check` gates (lint, layer, loc, docstrings, dead surface, etc.).
- `gpu_run.sh` — runs a command under the GPU lock shared with AssetLab and NpcDemoUnity.
- One-off measurement and report scripts (loc, baseline, probe utilities).

## Does not belong here

Application code lives in `src/`. Test cases live in `tests/`.
The eval runner module lives in `evals/`.

## Entry points

`make help` — lists every `make` target and the script it calls.

## Read more

- `Makefile` — every gate target, with its rationale comment
- `planning/HARNESS_GATES.md` — what each gate checks and when it fires
