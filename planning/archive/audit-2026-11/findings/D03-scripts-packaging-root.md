# D03 — Maintainability: scripts, packaging, seeds, root files

**Agent:** D03-scripts-packaging-root · **SHA:** 8aca2d23

---

## Top findings

### #1 · P2 · scripts/ heap (72 files, one subfolder)

`scripts/` holds 72 files directly, 6× the heap threshold, covering gate checkers, loop
orchestration, probes, baselines, migrations, and the PyInstaller launcher entry point.
A new engineer cannot locate the right script without reading all 72 names. Fix: create
`ci-checks/`, `loop/`, `probes/` subdirectories; `migrations/` already exists. Launcher
stays at root of `scripts/` as it is the PyInstaller entry point. Zero LOC change;
Makefile and `.claude/commands` references need updating.

### #2 · P2 · check_test_quality.py:_scan_fn (108 lines, complexity 29)

The test-quality gate's core scanner dispatches 8 anti-vacuous patterns in one 108-line
function (lines 279-387). Complexity 29 means adding a ninth pattern requires reading all
the existing pattern code and risks collateral breakage. Each pattern block should be its
own private helper; `_scan_fn` becomes a ~15-line dispatcher. Gate code is the most
expensive code to get wrong.

### #3 · P2 · Four orphaned migration scripts with no Makefile entry point

`scripts/migrations/add_investigation_schema.py`, `add_phase7_schema.py`,
`add_social_schema.py`, `add_strategy_schema.py` are listed in `reference_orphans.json`
and have no `make` target. If already applied to the graph: delete (~300 LOC removed).
If not applied and the feature is still planned: wire to a named target. If the feature
was dropped: delete. The current state is unrunnable (bare `python
scripts/migrations/add_X.py` with no documented invocation).

### #4 · P2 · check_dead_surface.py:_scan_glob_call_dirs nests 5 deep

The function at lines 176-215 nests `for ast.walk > if isinstance Assign > for targets
> if isinstance Name > if comp is not None` — depth 5 against the project limit of 3.
Extracting the assignment-collection loop into `_collect_ast_simple_assignments(tree)`
cuts the nesting to 3 and makes the reader intent clear at a glance.

### #5 · P2 · Root seeds/ and demo_game/seeds/ share a name but seed different things

Root `seeds/` seeds alternative eval worlds (tavern, village) via the HTTP API. 
`demo_game/seeds/` seeds the demo scenario via internal calls. Same directory name, 
different mechanisms, different purposes. The MAP.md calls this out explicitly. Rename
root `seeds/` to `eval-worlds/` or move it into `evals/evals-worlds/` — the village and
tavern cases live in `evals/cases/` already.

### #6 · P2 · seeds/worlds/seed_village_world.py:seed_all is 135 lines

The function's own docstring lists 9 seeding phases in dependency order — which is
exactly the split point. Extract `_seed_locations`, `_seed_factions`, etc. so each phase
is independently readable and testable. Same fix applies to `seed_tavern_world.py:seed_all`
(97 lines). Both world seeders are approaching the 800-line file limit
(`seed_village_world.py` is 643 lines total).

### #7–9 · P3 · packaging/, nesting in check_migrations.py, root file count

`packaging/` holds a single file (`npc_engine.spec`); move it to root alongside
`Dockerfile` and `pyproject.toml`, delete the directory.
`check_migrations.py:_declared_pairs` (lines 64-83) nests 4 deep; extract the inner
elts-inspection into a helper. The root has 21 tracked files (above the threshold of 12)
partly due to 4 docker-compose variants and 3 single-line `.mypy_baseline*` files; the
baseline files could move to `scripts/` or `.ratchets/`.

---

## What could not be checked

- **Integration tests** were not run: `measurements/index.json` shows `integration` was
  skipped because eval-stack containers were running.
- **Migration execution history**: no migration log table or applied-migrations record is
  visible in source, so it is unknown whether the four orphaned migration scripts have
  ever been run.
- **reference_orphans.json false positive**: `scripts/api_contract_models.py` is listed
  as orphaned, but grep confirms it is imported by `api_contract_differ.py`,
  `api_contract_extractor.py`, and `check_api_contract.py` via bare module name
  (`from api_contract_models import …`). The orphan scanner did not resolve bare imports.
  The file is not dead.
