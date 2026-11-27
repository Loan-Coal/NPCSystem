# `evals/` — Eval harness

Offline evaluation harness: case definitions, transcript generation, LLM judging,
and ground-truth YAML files for agreement scoring.

## Belongs here

- `cases/` — YAML case definitions (input, expected output, criteria).
- `generations/` — frozen generated transcripts; never edited manually (DEC-316).
- `calibration/` — human-labelled verdict corpus; frozen (DEC-316).
- `ground_truth/` — per-judge human-readable ground truth for agreement scoring.

## Does not belong here

Runtime LLM prompts live in `prompts/eval/` (repo root, not under `src/`).
Test fixtures and mocks live in `tests/`.

## Entry points

`make eval` — run eval cases against the live stack.
`make check-judge-agreement ARGS="--limit 5"` — spot-check judge calibration.

## Read more

- `docs/EVAL_METHODOLOGY.md` — how cases, generation, and judging fit together
- `docs/ENGINE_EVAL_COVERAGE.md` — per-engine eval coverage
