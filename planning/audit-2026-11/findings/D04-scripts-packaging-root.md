# D04 · scripts / packaging / root — Code Simplicity Audit

Agent `D04-scripts-packaging-root` · SHA `8aca2d23`

## Top findings

**Dead scripts in the loop cluster (high confidence, delete now)**

`gate_attribution.py` and `gate_confirm.py` are 74-line scripts each. Their docstrings claim
callers `expand_loop.sh` and `classify_gate_failure.py`, but neither is true.
`classify_gate_failure.py` imports only `gate_baseline` and `loop_gates` (lines 31–36); the
only appearances in `expand_loop.sh` are in comments (lines 544, 594). Both files appear as
frozen-path strings in `loop_gates.py:122-123` but are never executed. The original attribution
→ confirm pipeline was superseded by `classify_gate_failure.py`. Deleting both and removing
them from the FROZEN_PATHS list in `loop_gates.py` saves 148 lines with zero functional impact.

**`types-PyYAML` in runtime deps (high confidence, easy fix)**

`pyproject.toml:15` lists `types-PyYAML` in `[project].dependencies`, but
`measurements/deps.json` confirms it is never imported by non-test code. It is a type-stubs
package; it belongs in `[project.optional-dependencies].dev`. Moving it removes unnecessary
weight from the installed package image.

**Two API-stability checks for the same domain concept — Rule 7 (medium confidence)**

`check_api_stability.py` detects removed response-model fields via AST; `check_api_contract.py`
detects all breaking API changes via full OpenAPI diff, including `RESPONSE_FIELD_REMOVED` at
`api_contract_differ.py:128`. Both run in `make check` (Makefile:477). If `check_api_contract`
covers the same field-drop case, `check_api_stability.py` (163 lines) and its baseline
`api_stability_baseline.json` (97 lines) are redundant. Needs one confirmation test before
deleting.

**Orphaned run-once migration scripts (medium confidence)**

The reference scanner lists four migration scripts as orphans:
`add_investigation_schema.py`, `add_phase7_schema.py`, `add_social_schema.py`,
`add_strategy_schema.py` (505 lines total). `check_migrations.py` discovers them via glob, but
only to read their `MIGRATES` lists — fields that, once applied, live in `node_type_snapshot.json`.
After the snapshot is confirmed to cover all four scripts' declared pairs, these scripts are
applied history with no live gate function.

**`api_contract_baseline.json` at 5280 lines in git**

Ranked 4th largest file in the repo. Every API-route PR includes a large diff to this file.
If `api_contract_extractor.py` can regenerate it deterministically in CI from a static FastAPI
import (via `dump_openapi.py`), gitignoring it removes the noise and the git bloat.

## Clean areas

- `packaging/npc_engine.spec` — minimal, correct.
- `scripts/launcher.py`, `scripts/setup_local.py` — legitimate packaging entry points, properly scoped.
- `seeds/worlds/` — two distinct eval-world seeders (`tw_`, `vw_` prefix NPCs), not demo duplicates; Rule 7 does not apply.
- `conftest.py` — minimal, correct.
- Root config files (`.pre-commit-config.yaml`, docker-compose variants, `pyproject.toml`) — standard; orphan scanner flags `.pre-commit-config.yaml` only because no Python file imports it, which is expected for a pre-commit config.

## Could not check

1. Whether `check_api_contract.py`'s coverage is a strict superset of `check_api_stability.py` — not tested against a crafted breaking change.
2. Whether all 4 orphaned migration scripts' `MIGRATES` pairs appear in `node_type_snapshot.json` — did not run `check_migrations.py` to avoid side effects.
3. Integration tests — `integration_allowed: false` per `measurements/index.json`.
