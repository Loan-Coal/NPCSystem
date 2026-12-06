# `tests/` — Test suite

Automated tests for the NPC Engine. `make check` runs `unit/` and `contract/`,
except the overnight loop's Git Bash tests (`make test-loop`). `make test` runs the whole tree.

## Belongs here

- `unit/` — fast, no I/O; use `pytest-mock` for infrastructure (Neo4j, LLM).
- `integration/` — Neo4j-touching tests; require the test database.
- `contract/` — schema and API contract tests.

## Does not belong here

Eval harness runs in `evals/`. Benchmark scripts live in `scripts/`.
Live E2E scenarios live in `e2e/`.

## Entry points

`pytest tests/unit -q` — full unit run (no external services needed).
`pytest tests/integration -q` — requires `NEO4J_URI=bolt://localhost:7688`
  and credentials from `.env` exported explicitly (never the default URI).

## Read more

- `planning/CLAUDE.md` — TDD rules, test isolation, 80 % coverage floor
- `docs/overview.md` — repo layout and stack
