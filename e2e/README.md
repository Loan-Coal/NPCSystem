# `e2e/` — End-to-end test scenarios

Scenario tests that drive the full running stack over HTTP. Every scenario in
`scenarios/` requires the eval stack to be up (`bash scripts/eval_stack_at.sh HEAD --reset`).

## Belongs here

- `scenarios/` — one file per named scenario (dialogue, memory, reputation, etc.).
- `helpers/` — shared scenario utilities (`judge_client.py`, `llm_judge.py`).
- `scripts/` — boot and smoke helpers for the eval stack.
- `canned/` — canned NPC prompt fixtures used by multiple scenarios.

## Does not belong here

Unit tests live in `tests/unit/`. Eval harness cases live in `evals/cases/`.
Standalone dev scripts live in `scripts/`.

## Entry points

`e2e/scenarios/scenario_demo.py` — the full demo scenario (best starting point).

## Read more

- `docs/DEMO_SCRIPT.md` — scripted demo walkthrough
- `scripts/eval_stack_at.sh` — rebuild and boot the isolated eval stack
