PYTHON := python

ifneq (,$(wildcard .venv/Scripts/python.exe))
PYTHON := .venv/Scripts/python.exe
else ifneq (,$(wildcard .venv/bin/python))
PYTHON := .venv/bin/python
endif

BASE_URL  ?= http://127.0.0.1:8000
ADMIN_URL ?= http://127.0.0.1:8081
API_KEY   ?= $(shell $(PYTHON) -c "import re; m=re.search(r'^API_KEY_SECRET=(.+)', open('.env').read(), re.M); print(m.group(1).strip() if m else '')")

# `make check` and `make check-fast` run their targets in parallel: they are independent, except
# the coverage reports, which depend on test-cov-run. Each target's output prints as one block
# when it finishes. CHECK_JOBS=1 runs them one at a time, in the order listed.
CHECK_JOBS ?= 8
ifneq (,$(filter check check-fast,$(MAKECMDGOALS)))
MAKEFLAGS += -j$(CHECK_JOBS) --output-sync=target
endif

.PHONY: install run test test-loop test-cov-run test-cov test-cov-v13 test-cov-full-report \
        app-frozen check-corpus-frozen check-corpus-quiescent \
        test-v13-contracts test-v13-graph-admin test-v13-retrieval \
        test-v14-p4 test-v14-p5 \
        check-contracts check-contract-sync lint type check \
        check-rules check-rules-update check-evals-rules check-evals-rules-update \
        check-layers check-docstrings roadmap-verify roadmap-audit check-roadmap-long-runs check-roadmap-dag check-fast check-conservation check-label-survival check-test-quality check-mutations \
        check-migrations check-api-contract check-engine-logs \
        check-base-rate check-base-rate-update check-dead-keywords-update \
        check-ledger-ids \
        type-ratchet-update type-evals type-evals-update type-demo type-demo-update check-harness \
        test-cov-evals test-integration test-integration-fresh check-integration-baseline check-integration-baseline-update \
        openapi harness-status check-readme-paths check-api-doc generate-api-doc check-label-adequacy \
        eval eval-report eval-anti-hallucination eval-e2e eval-generate eval-judge eval-score eval-calibrate eval-retrieval eval-supply-report eval-compare eval-deterministic-verdicts eval-replay-criteria eval-sequence eval-harness check-dead-keywords measure-reset-fidelity scenarios scenario-edge scenario-demo demo-video eval-llm eval-llm-demo eval-combined hedge-probe seed-probe seed-api smoke \
        demo-seed demo-run demo-run-live demo-village demo-tavern test-demo dashboard \
        demo-snapshot demo-restore eval-world-reset restore-with-app-stopped \
        seed-tavern-world seed-village-world package eval-dashboard verify-rag bench-nfr \
        hello chat help

# help: list every target that has a description comment directly above it.
help:
	@awk '/^# /{ desc=substr($$0,3) } /^[a-zA-Z][a-zA-Z0-9_-]*:/{ split($$1,a,":"); if(desc) printf "%-32s %s\n", a[1], desc; desc="" } /^[[:space:]]*$$/{ desc="" }' $(MAKEFILE_LIST)

install:
	uv sync --frozen --extra dev

# package: build the standalone npc_engine_server binary via PyInstaller (SHIP-04).
# Requires: pip install -e .[packaging]  (build-time only, not a runtime or dev dep).
# Output:   dist/npc_engine_server/npc_engine_server[.exe]
package:
	$(PYTHON) -m PyInstaller scripts/npc_engine.spec --distpath dist/npc_engine_server --workpath build/pyinstaller --noconfirm

run:
	uvicorn npc_engine.main:app --reload --reload-include="*.yaml" --reload-include="*.json"

# openapi: print the live OpenAPI schema, or write it with OUT=<path>. Replaces the
# tracked live_openapi.json deleted in R4.7, which had drifted behind the app while
# looking authoritative. Keys are sorted so two dumps of the same app are byte-identical.
# Do not commit the output.
openapi:
	$(PYTHON) scripts/gates/dump_openapi.py $(if $(OUT),--out $(OUT),)

# harness-status: print what `make check` runs and every baseline's live value, read from
# the files that hold them. Exists so no document has to keep a copy of a number: R4.6
# found HARNESS_GATES.md asserting "57 today" against a live 118 and "256 today" against a
# live 0, both untouched for 85 days. Reporting only -- deliberately NOT in `make check`,
# because it cannot fail and a gate that cannot fail is what R1 existed to delete.
harness-status:
	$(PYTHON) scripts/harness_status.py

# check-readme-paths: fail when README.md links to a path that does not exist. Deliberately
# NOT added to `make check`: DEC-250 freezes the gate apparatus through end-of-R4 and DEC-224
# forbids a new gate without retiring one. Enforcement comes from
# tests/unit/scripts/test_check_readme_paths.py instead, which `test-cov` already runs inside
# `make check` -- same coverage, no new gate (R4.6).
check-readme-paths:
	$(PYTHON) scripts/gates/check_readme_paths.py

# check-api-doc / generate-api-doc: compare or rewrite the generated route tables in docs/API.md (T46.1).
# Not a `make check` prerequisite; tests/unit/scripts/test_check_api_doc.py runs the comparison.
check-api-doc:
	$(PYTHON) scripts/gates/check_api_doc.py

generate-api-doc:
	$(PYTHON) scripts/gates/check_api_doc.py --update

# check-label-adequacy: per-scorer report — do this labels file's human verdicts clear the
# count floor a kappa estimate needs (DEC-260)? Deliberately NOT added to `make check`, same
# reasoning as check-readme-paths above: DEC-250/DEC-224. Enforcement comes from
# tests/unit/evals/test_label_adequacy.py instead, which test-cov-evals already runs inside
# `make check` -- same coverage, no new gate. Measured 2026-09-04: all 4 scorers in the
# committed corpus refuse (7/8/8/11 minority items, need >=25) -- run this by hand to see why.
check-label-adequacy:
	$(PYTHON) scripts/gates/check_label_adequacy.py

# check-folder-readmes: fail when a top-level git-tracked folder lacks a README.md,
# or when any README.md exceeds 30 lines (DEC-353, T31.6a/b).
check-folder-readmes:
	$(PYTHON) scripts/check_folder_readmes.py

smoke:
	$(PYTHON) -m pytest tests/unit/conformance/test_boot_smoke.py -q

# Boot gate (L9-01 / L9-05): rebuild the app image stamped with the current git
# SHA, start it, and fail if it never becomes healthy or if /health reports a
# different SHA (stale image). Catches "fresh build can't boot" and "up -d served
# an old image" regressions. Recommended for CI once CI changes are approved.
boot-check:
	BUILD_SHA=$$(git rev-parse --short HEAD) docker compose up -d --build app
	$(PYTHON) e2e/scripts/boot_check.py --base-url $(BASE_URL) --expect-sha $$(git rev-parse --short HEAD)

# app-frozen: bring the stack up with the tick autopilot disabled, so the graph stops
# growing under measurement (M1.3, ISSUE-279). See docker-compose.freeze.yml for why.
# Includes the test override so bolt stays reachable for check-corpus-frozen.
app-frozen:
	docker compose -f docker-compose.yml -f docker-compose.test.yml -f docker-compose.freeze.yml up -d
	$(PYTHON) e2e/scripts/boot_check.py --base-url $(BASE_URL) --expect-sha $$(git rev-parse --short HEAD)

# check-corpus-frozen: prove the running app is actually frozen AND that the node census
# does not move across two tick intervals. REQUIRE_FROZEN_CORPUS=1 turns the test's skip
# into a failure, so this gate cannot pass vacuously against a still-ticking app — the
# same executed-floor reasoning as check-integration-baseline.
# Run this before any measurement run that must quote numbers from a frozen corpus.
check-corpus-frozen:
	REQUIRE_FROZEN_CORPUS=1 $(PYTHON) -m pytest tests/integration/test_eval_world_corpus_integration.py -q -p no:cacheprovider

# check-corpus-quiescent: the M1.3 quiescence anchor. Requires the app UP and TICKING
# (i.e. NOT brought up with docker-compose.freeze.yml), because a RAG scope that is
# stable while nothing writes is not evidence of anything. REQUIRE_TICKING_CORPUS=1
# turns the frozen-mode skip into a failure, so this gate cannot pass vacuously either.
check-corpus-quiescent:
	REQUIRE_TICKING_CORPUS=1 $(PYTHON) -m pytest tests/integration/test_eval_world_corpus_integration.py -q -p no:cacheprovider -k quiescent

# --- Eval stack (measurement-remediation Phase 1, DEC-267 follow-on) -------
# A disposable, isolated Neo4j + app stack for eval-harness probes — see
# docker-compose.eval.yml for the full rationale (separate project name, separate
# volume, separate ports, freeze.yml layered in for autopilot-off).
EVAL_STACK_COMPOSE := docker compose -p npcsystem-eval -f docker-compose.yml -f docker-compose.freeze.yml -f docker-compose.eval.yml
EVAL_BASE_URL ?= http://127.0.0.1:8001
EVAL_ADMIN_URL ?= http://127.0.0.1:8091
EVAL_NEO4J_URI ?= bolt://127.0.0.1:7688

# eval-stack-up: build with BUILD_SHA stamped (boot-check's pattern, not app-frozen's —
# app-frozen omits --build/BUILD_SHA and so asserts a SHA no build call actually set) and
# wait for it to boot.
eval-stack-up:
	BUILD_SHA=$$(git rev-parse --short HEAD) $(EVAL_STACK_COMPOSE) up -d --build
	$(PYTHON) e2e/scripts/boot_check.py --base-url $(EVAL_BASE_URL) --expect-sha $$(git rev-parse --short HEAD)

# eval-stack-seed: seed the demo world into the isolated stack. The seeder reads
# NPC_BASE_URL/NPC_ADMIN_URL/NPC_API_KEY (demo_game/config.py), not BASE_URL/API_KEY — same as
# `make demo-seed`, just repointed at the isolated stack's ports.
eval-stack-seed:
	NPC_BASE_URL=$(EVAL_BASE_URL) NPC_ADMIN_URL=$(EVAL_ADMIN_URL) NPC_API_KEY=$(API_KEY) $(PYTHON) -m demo_game.seeds.seed

# eval-stack-down: stop the isolated stack, keep its volume (fast to bring back up).
eval-stack-down:
	$(EVAL_STACK_COMPOSE) down

# eval-stack-reset: stop the isolated stack AND drop its volume — a genuinely clean
# slate for the next probe suite, distinct from the default stack's `neo4j_data`.
eval-stack-reset:
	$(EVAL_STACK_COMPOSE) down -v

# --- Coverage: one instrumented pytest run feeds every coverage gate (DEC-283) -----------
# test-cov-run is the only pytest invocation in `make check`. test-cov, test-cov-evals,
# test-cov-v13 and test-cov-full-report used to run pytest each — the full suite twice —
# and now only read the .coverage file it writes. --cov-context=test records which test
# covered each line, so the two slice floors still count only their own tests:
# `coverage report --contexts` filters to the slice. `^\Z` (the empty context) must stay
# in each list: it holds module-level lines run at collection time, and without it both
# slice floors collapse to 18-45%. Parity with the old per-slice runs, measured
# 2026-09-17: main 88.06 vs 88.14, evals 82.76 vs 82.79, v13 89.04 vs 88.33.
# PYTEST_WORKERS: pytest-xdist workers. `auto` = one per core, at most 8; `PYTEST_WORKERS=0` = serial.
# Capped because every worker collects the whole suite: `make check` took 139 s with 32 workers,
# 80 s with 16 and 58 s with 8 (DEC-378).
PYTEST_WORKERS ?= auto
PYTEST_PARALLEL = -n $(PYTEST_WORKERS) --maxprocesses=8 --dist worksteal
COV_MAIN_INCLUDE := src/npc_engine/*,evals/matchers.py,evals/summary.py,evals/runner.py
COV_EVALS_CONTEXTS := ^\Z,^tests/unit/evals/,^tests/unit/scripts/
COV_V13_INCLUDE := src/npc_engine/schema/*,src/npc_engine/retrieval/embedding/embedding_reconciler.py
COV_V13_CONTEXTS := ^\Z,^tests/unit/config/test_schema_loader.py,^tests/unit/conformance/test_v1_route_versioning.py,^tests/unit/retrieval/test_embedding_reconciler.py,^tests/unit/api/test_main_reconciler_lifespan.py

# LOOP_TESTS: the overnight loop's bash self-tests. They need Git Bash, so they skip on Linux CI,
# and each spawns hundreds of processes: ~40% of all unit-test time. `make check` leaves them to
# `make test` (the loop's T1 gate, every landing). Run `make test-loop` after editing scripts/*.sh.
LOOP_TESTS := $(wildcard $(addprefix tests/unit/scripts/,test_loop_pool*.py test_loop_services*.py test_expand_loop_*.py test_judge_agreement_run_lock.py))

test:
	$(PYTHON) -m pytest tests/ -q $(PYTEST_PARALLEL)

test-loop:
	$(PYTHON) -m pytest $(or $(LOOP_TESTS),$(error LOOP_TESTS matches no file)) -q $(PYTEST_PARALLEL)

# Everything but tests/integration, which drives whatever eval stack answers on :8001, so `make check`
# could tick a stack the loop was measuring. `make test-integration` and CI run those.
# MAKEFLAGS is cleared so a test that runs `make` does not join this run's jobserver.
test-cov-run:
	MAKEFLAGS= $(PYTHON) -m pytest tests/ -q $(PYTEST_PARALLEL) $(addprefix --ignore=,tests/integration $(LOOP_TESTS)) --cov=npc_engine --cov=evals --cov-context=test --cov-report=

test-cov: test-cov-run
	$(PYTHON) -m coverage report --include="$(COV_MAIN_INCLUDE)" --skip-covered --show-missing --precision=2 --fail-under=80

test-cov-v13: test-cov-run
	$(PYTHON) -m coverage report --include="$(COV_V13_INCLUDE)" --contexts="$(COV_V13_CONTEXTS)" --show-missing --precision=2 --fail-under=80

test-cov-full-report: test-cov-run
	$(PYTHON) -m coverage report --show-missing --precision=2

test-v13-contracts:
	$(PYTHON) -m pytest -q tests/unit/config/test_schema_loader.py tests/unit/conformance/test_v1_route_versioning.py tests/unit/api/test_auth_permissions_v13.py

test-v13-graph-admin:
	$(PYTHON) -m pytest -q tests/unit/api/test_graph_v13_routes.py tests/unit/api/test_graph_warning_pipeline.py

test-v13-retrieval:
	$(PYTHON) -m pytest -q tests/unit/retrieval/test_vector_store_and_index.py tests/unit/retrieval/test_context_builder.py tests/unit/retrieval/test_embedding_reconciler.py tests/unit/api/test_main_reconciler_lifespan.py

check-contracts:
	$(PYTHON) -m npc_engine.scripts.check_contracts

check-contract-sync:
	$(PYTHON) -m npc_engine.scripts.guard_contract_test_sync

test-v14-p4:
	$(PYTHON) -m pytest -q tests/contract tests/unit/api/test_simulate_world_flow_v14.py tests/unit/conformance/test_guard_contract_test_sync_v14.py
	$(PYTHON) -m npc_engine.scripts.simulate_world_flow

test-v14-p5:
	$(PYTHON) -m pytest -q tests/unit -k "metrics or observability"

# lint: ruff over the shipped engine AND the eval harness (EVAL-P0.3).
# evals/ is in scope because it is production-adjacent code that gates releases;
# tests/unit/evals/test_gate_scope.py fails if this recipe ever loses evals/.
lint:
	$(PYTHON) -m ruff check src/ evals/

type:
	$(PYTHON) -m mypy src/

# --- Ratcheted gates (debt may shrink, never grow) -------------------------
# check-rules: enforce the strict CLAUDE.md rules; fails only on NEW violations
# vs scripts/rules_baseline.txt. Run check-rules-update after fixing some to lock it in.
check-rules:
	$(PYTHON) scripts/check_rules.py

check-rules-update:
	$(PYTHON) scripts/check_rules.py --update-baseline

# check-evals-rules: enforce CLAUDE.md rules on evals/ with a separate ratcheted baseline
# (scripts/evals_baseline.txt). Fails only on NEW violations; 59 grandfathered (EVAL-P15.4).
check-evals-rules:
	$(PYTHON) scripts/check_rules.py --evals

check-evals-rules-update:
	$(PYTHON) scripts/check_rules.py --update-evals-baseline

type-ratchet-update:
	$(PYTHON) scripts/mypy_ratchet.py --update

# type-evals: ratchet mypy errors in evals/ (baseline in .mypy_evals_baseline, EVAL-P15.4).
# Fails only when the error count grows above baseline. The file holds 0 today; the
# comment used to say 16 and had gone stale (ISSUE-249).
type-evals:
	$(PYTHON) scripts/gates/mypy_evals_ratchet.py

type-evals-update:
	$(PYTHON) scripts/gates/mypy_evals_ratchet.py --update

# type-demo: ratchet mypy errors in demo_game/ (baseline 256 in .mypy_baseline_demo, R2.2).
# demo_game/ was gated by nothing at all — 256 errors across 45 files, invisible on every
# push. Ratchet and not a hard zero for DEC-236's reason: a gate that is red before the
# work starts gets switched off, and fixing 256 errors is not this task's job. The count
# is measured with mypy.ini (which wins over pyproject's strict=true), i.e. exactly the
# invocation this target uses. Requires demo_game/requirements.txt to be installed, or
# mypy reports import errors and the count will not reproduce.
type-demo:
	$(PYTHON) scripts/mypy_ratchet.py --target demo_game/ --baseline-file .mypy_baseline_demo --label mypy-demo-ratchet --update-hint "make type-demo-update"

type-demo-update:
	$(PYTHON) scripts/mypy_ratchet.py --target demo_game/ --baseline-file .mypy_baseline_demo --label mypy-demo-ratchet --update-hint "make type-demo-update" --update

# test-integration: the Neo4j-backed integration suite. Identical command locally and in
# CI (R2.2). Requires the graph up and NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD exported:
#   docker compose -f docker-compose.yml -f docker-compose.test.yml up -d neo4j
# Not a `check:` prerequisite — `make check` must stay runnable without Docker.
test-integration:
	$(PYTHON) -m pytest tests/integration -q --tb=no -rf -p no:cacheprovider $(ARGS)

# test-integration-fresh: the loop's slow gate (T2). Rebuilds the isolated eval stack at HEAD
# from scratch and seeds it, so the eval-stack tests never meet a stack a worker reset and left
# unseeded (ISSUE-410). The whole suite runs on that stack's Neo4j, never the dev one, and a
# suite that skipped is red: Docker down, a failed rebuild, or too few tests executed (DEC-387).
test-integration-fresh:
	@docker info >/dev/null 2>&1 && bash scripts/eval_stack_at.sh HEAD --reset \
	  && $(MAKE) --no-print-directory eval-stack-seed \
	  || { echo "test-integration-fresh: FAIL - eval stack not rebuilt and seeded; no integration test ran"; exit 1; }
	@env_value() { sed -n "s/^$$1=//p" .env | head -1 | tr -d '\r"'; }; \
	  NEO4J_URI=$(EVAL_NEO4J_URI) NEO4J_USER="$$(env_value NEO4J_USER)" NEO4J_PASSWORD="$$(env_value NEO4J_PASSWORD)" \
	  $(PYTHON) scripts/gates/check_integration_baseline.py

# check-integration-baseline: ratchet the integration suite against the committed
# allowlist of known-failing node ids in scripts/gates/integration_baseline.txt (R2.2).
# A node-id set, not a count: a count passes when one test is fixed and another breaks in
# the same run. Recorded 2026-09-01 at 8 known-failing, measured against a live neo4j:5 —
# which settles ISSUE-236 in favour of .loop-state/gate_baseline.json's 8 over ISSUE-233's
# 9 (test_set_standing_independent_directions now passes). R3.6 shrinks this file.
# The gate also asserts a floor of executed tests: _skip_if_no_neo4j() skips at runtime, so
# a misconfigured job would otherwise pass green over an all-skip suite — the exact vacuity
# R2.2 exists to remove.
# check-ledger-ids: fail when a reused DEC/ISSUE id is undocumented, when a planning
# document cites an id that was never assigned, or when a cited eval report is not committed
# (R4.5, DEC-239, B5/ISSUE-247; merged from check-cited-reports and check-ceiling-baseline
# in T22.2 — ceiling check removed: verifies committed constants, adding nothing beyond a
# file-validity check already guaranteed at write time).
# Contract is "document every reuse", not "no id is reused": all four colliding DEC ids are
# cited by number from live source, so renumbering would silently repoint code comments at a
# decision they were not written about. Counterfactual recorded in
# tests/unit/scripts/test_check_ledger_ids.py — an undocumented collision reds, a documented
# one greens. Measured 2026-09-01: 4 DEC + 2 ISSUE reuses, all documented; 0 undeclared citations.
check-ledger-ids:
	$(PYTHON) scripts/gates/check_ledger_ids.py

check-integration-baseline:
	$(PYTHON) scripts/gates/check_integration_baseline.py

check-integration-baseline-update:
	$(PYTHON) scripts/gates/check_integration_baseline.py --update-baseline

# test-cov-evals: gate evals/ test coverage; floor 75 (EVAL-P15.4). Counts only lines covered
# by evals unit tests and script tests, via coverage contexts over test-cov-run (DEC-283).
test-cov-evals: test-cov-run
	$(PYTHON) -m coverage report --include="evals/*" --contexts="$(COV_EVALS_CONTEXTS)" --skip-covered --show-missing --precision=2 --fail-under=75

# check-harness: fail when the harness docs contradict the live gates.
check-harness:
	$(PYTHON) scripts/check_harness_honesty.py

# check-layers: enforce the NPC Engine layer model (SEV-31).
check-layers:
	$(PYTHON) scripts/check_layers.py

# check-engine-census: assert every engine dir is classified and reachable (T4.2).
check-engine-census:
	$(PYTHON) scripts/check_engine_census.py

# check-dip-threshold: gate the DIP threshold — every Protocol in engines/ports/ must
# have 2+ implementors OR 3+ callers; below-threshold ones need a DEC-NNN waiver (T10.1).
check-dip-threshold:
	$(PYTHON) scripts/check_dip_threshold.py

# RETIRED 2026-12-09: planning/ROADMAP.md is retired (tasks are planning/specs/*.md); kept for history, not in `check`.
# roadmap-verify: grammar doctor for the overnight loop's ROADMAP queue fence.
# Run after ANY hand edit to planning/ROADMAP.md — a marker that does not
# parse back is invisible to the cursor, and its task gets implemented twice.
roadmap-verify:
	$(PYTHON) scripts/roadmap_cursor.py --verify

# RETIRED 2026-12-09: planning/ROADMAP.md is retired (tasks are planning/specs/*.md); kept for history, not in `check`.
# roadmap-audit: every flagged, unticked task in the queue fence, with the line that raised
# each flag (T0B.2). The loop never dispatches these, so this is how skipped work stays
# visible. A report, not a gate: exits 1 while deferred work exists, so NOT in `check`.
roadmap-audit:
	$(PYTHON) scripts/roadmap_cursor.py --audit-deferred

# RETIRED 2026-12-09: planning/ROADMAP.md is retired (tasks are planning/specs/*.md); kept for history, not in `check`.
# check-roadmap-long-runs: fail when an open queue task asks for a long run (a full judge,
# an unbounded judge-agreement, a full eval or batch run, mixtral) without an `Owner-run:`
# line. An unattended session cannot finish a multi-hour run, and the 2026-11-26 T31.4c
# session lost the night trying (DEC-361). Patterns: LONG_RUN_PATTERNS in
# scripts/_roadmap_cursor_core.py.
check-roadmap-long-runs:
	$(PYTHON) scripts/roadmap_cursor.py --lint-long-runs

# RETIRED 2026-12-09: planning/ROADMAP.md is retired (tasks are planning/specs/*.md); kept for history, not in `check`.
# check-roadmap-dag: fail when an open queue task has no `Deps:` line, or one naming an unknown
# task or closing a cycle (DEC-372). The parallel loop starts a task only when its deps are ticked.
check-roadmap-dag:
	$(PYTHON) scripts/roadmap_cursor.py --lint-deps

# check-conservation: gate on conservation identity violations over the committed artifact.
# Exits non-zero when any identity fails (wired as a gate by EVAL-P17.6).
# Identity 4 is DEFERRED (spans two different artifact producers).
check-conservation:
	$(PYTHON) scripts/gates/check_conservation.py

# check-dead-keywords: keyword_none terms with zero hits in the newest committed
# generation (EVAL-P19.3). Ratcheted at 208 by R2.3 — still never edits a case file
# (what a case should forbid is a human call, EVAL-P20.1), but it no longer exits 0
# unconditionally: a newly added guaranteed-pass term is RED. The corpus moved from
# k3_73e6c36 to k3_77688e7_regen1 in the same commit, which is what took the count
# from 237 to 208; no case file was edited to get there.
check-dead-keywords:
	$(PYTHON) scripts/gates/check_dead_keywords.py

check-dead-keywords-update:
	$(PYTHON) scripts/gates/check_dead_keywords.py --update

# check-dead-surface: gate dead Settings fields, prompt YAMLs, orphaned engine contracts,
# and unreachable graph modules (T10.2a).
check-dead-surface:
	$(PYTHON) scripts/check_dead_surface.py

# check-loc-ratchet: report total non-test Python LOC across src/npc_engine/, scripts/,
# evals/ and demo_game/ against scripts/loc_baseline.txt. Growth is logged, not blocked
# (DEC-379); it fails only on a missing or broken baseline. Largest increases per task:
# python scripts/check_loc_ratchet.py --report
check-loc-ratchet:
	$(PYTHON) scripts/check_loc_ratchet.py

# check-base-rate: the guard battery's pass base rate against the [0.55, 0.85] target
# band (EVAL-P25.3), ratcheted by R2.3 against scripts/gates/base_rate_baseline.json.
# Ratchet, not advisory: advisory's promotion criterion named EVAL-P26, a phase DEC-233
# culled, so it would never have fired. Not raw blocking either: nine of ten families
# breach today for a defect no scheduled task fixes, so blocking would red every
# downstream task through no fault of its own. Re-pointing at a newer generation is a
# deliberate human step — automatic re-pointing would let a worse generation launder
# itself into the baseline.
check-base-rate:
	$(PYTHON) scripts/gates/check_base_rate.py evals/generations/k3_77688e7_regen1

check-base-rate-update:
	$(PYTHON) scripts/gates/check_base_rate.py evals/generations/k3_77688e7_regen1 --update


# check-label-survival: freeze-gate check — does the labels file survive the
# committed transcript unchanged (no drift, no orphaning)? Run before spending a
# regeneration or a labelling pass (EVAL-P20→P24 unblock plan, Phase A1/B3).
check-label-survival:
	$(PYTHON) scripts/gates/check_label_survival.py

# check-test-quality: static scan of tests/** for anti-vacuous patterns (4 types).
# Exits 0 always (items are fixed or suppressed inline with '# quality-ok: <reason>').
# Wired into make check as of EVAL-P15.4.
check-test-quality:
	$(PYTHON) scripts/check_test_quality.py

# check-docstrings: fail when any src/ or evals/ file lacks Layer:/Purpose: (+ Public surface: for __init__.py).
check-docstrings:
	$(PYTHON) scripts/docstring_audit.py

# check-mutations: apply named mutations to evals/ code one at a time and fail if any
# survives the unit suite. Proves EVAL-P15.1-P15.5 actually catch the structural
# failures they were built to detect (EVAL-P15.6).
check-mutations:
	$(PYTHON) scripts/probes/mutation_probe.py

# R1.8 gates. All three are blocking. Each accepts today's state as a recorded
# baseline and reds on any increase, so none of them needs a "warn-only until
# promoted" phase — the state a gate cannot fail in is the one R1 exists to remove.

# check-migrations: a node type gained a required field that no migration in
# scripts/migrations/ declares (existing graph nodes would not carry it).
check-migrations:
	$(PYTHON) scripts/gates/check_migrations.py

# bench-nfr: put a number on the NFRs in docs/BUSINESS_REQUIREMENTS.md, which have been
# stated as targets and never measured (CR-L12-05). Needs the stack up and
# NPC_ENGINE_API_KEY set. A measurement, not a gate — deliberately not in `check`.
bench-nfr:
	$(PYTHON) scripts/probes/bench_nfr.py $(if $(OUT),--out $(OUT),)

# verify-rag: exercise the real embedding path (loads the model, needs torch).
# Deliberately NOT in `check`: CI has no GPU and no torch, and a skipif guard would make
# it pass by skipping. Human-run verification instead (R5.2).
verify-rag:
	$(PYTHON) scripts/probes/verify_rag.py

# check-api-contract: the /v1 surface changed in a way that breaks an existing consumer
# — route removed (including the WebSocket route, which app.openapi() does not list),
# response field dropped or retyped, request tightened, status code or auth changed.
# Additive change passes and needs no baseline edit. Re-record a deliberate break with:
#   python scripts/gates/check_api_contract.py --update      (see docs/API_STABILITY.md, DEC-254)
check-api-contract:
	$(PYTHON) scripts/gates/check_api_contract.py

# generate-openapi: write contracts/openapi.json from the live public app surface.
# Re-run after any route change (the file is tracked; commit the result).
# One dump path shared with check-api-contract (rule 7, DEC-338).
generate-openapi:
	$(PYTHON) scripts/gates/check_api_contract.py --update --baseline contracts/openapi.json

# check-engine-logs: engine logger.info calls missing duration_ms exceed the
# recorded baseline (42 at R1.8).
check-engine-logs:
	$(PYTHON) scripts/check_engine_logs.py

# check: the single canonical health gate. Same command locally and in CI.
# Targets run in parallel (DEC-378), so the ordering notes below hold only with CHECK_JOBS=1.
# A red target stops new ones from starting; `make -k check` reports every failure.
# mypy is at 0 (SEV-14 done) so 'type' is now a hard gate here.
# EVAL-P15.4 added: check-evals-rules type-evals check-test-quality test-cov-evals
# R1.3: check-conservation and check-label-survival moved out — they audited
# unchangeable committed inputs; conservation now runs inside eval-generate.
# R1.4: check-harness moved before lint — H1 must fire even when lint short-circuits.
# R1.8: two blocking ratchet gates added (check-migrations check-engine-logs).
#        check-api-stability was deleted in T26.2 (DEC-324, ISSUE-269) — it was a strict
#        subset of check-api-contract. check-dead-tests was NOT added — it duplicated
#        check-test-quality, whose NO_ASSERTION pattern absorbed its one real rule.
# R2.3: check-base-rate and check-dead-keywords added, both ratcheted. The plan
#        predicted 16 targets (check-base-rate only); check-dead-keywords is here too
#        because R2.4's RED anchor is its ratchet direction, and a ratchet outside this
#        aggregate is a gate nothing runs — the exact shape R1 spent three tasks
#        removing. 17 targets.
# R2.2: test-cov-v13 and test-cov-full-report folded in (DEC-238), 17 -> 19. They were
#        verify-v13 prerequisites that only CI ran directly, so collapsing the CI
#        coverage job into `make check` without them would have deleted two gates in
#        the commit meant to restore gates. CI now runs this aggregate as one step, so
#        anything added here is enforced on push without editing any YAML.
# R4.5: check-ledger-ids added, 19 -> 20. Placed beside check-harness because both audit
#        the project ledgers rather than the code, and both must fire before lint can
#        short-circuit the run (the R1.4 ordering fix, applied to the new gate too).
# R4.6: check-engine-census added, 20 -> 21. Placed beside check-layers (both assert
#        structure, not behaviour). Gate added by T4.2 (finding L10-03, rules 3+7).
# T10.1: check-dip-threshold added, 21 -> 22. Placed beside check-engine-census (both
#         assert structural rules for engines/ports/). Gate enforces DIP threshold: every
#         Protocol needs 2+ implementors OR 3+ callers; below-threshold needs DEC waiver.
# T10.2a: check-dead-surface added, 22 -> 23. Reports dead Settings fields, dead prompt
#          YAMLs, orphaned engine contracts, and unreachable graph modules.
# T10.2b: check-loc-ratchet added, 23 -> 24. LOC against scripts/loc_baseline.txt. Since
#          DEC-379 growth is reported, not blocked.
# T14.1: type-demo added, 24 -> 25. demo_game/ was gated by nothing; 256 errors across 45
#         files, invisible on every push (ISSUE-375 tracks the drive-to-zero, waits on T13.2).
# T26.2: check-api-stability removed, 25 -> 24. Deleted (DEC-324, ISSUE-269): strict subset
#         of check-api-contract; baseline consolidated into contracts/openapi_v1.json.
# DEC-361: check-roadmap-long-runs added, 24 -> 25. Placed beside check-ledger-ids: both
#          audit the planning ledgers, not the code, and must fire before lint can short-circuit.
# T31.6b: check-folder-readmes added, 25 -> 26. Every top-level folder has a README.md
#          within 30 lines (DEC-353); placed at the end, after loc-ratchet.
# DEC-372: check-roadmap-dag added, 26 -> 27. Placed beside check-roadmap-long-runs (both lint
#          the queue). check-fast = every prerequisite except the coverage run: the parallel
#          loop's per-task and per-landing gate, with `make test` (DEC-372 tier T0/T1).
# 2026-12-09: check-roadmap-long-runs and check-roadmap-dag removed, 27 -> 25. They lint
#          planning/ROADMAP.md, retired that day (tasks are planning/specs/*.md).
check: check-harness check-ledger-ids lint check-rules check-evals-rules check-layers check-engine-census check-dip-threshold check-docstrings type type-evals type-demo check-test-quality test-cov test-cov-evals test-cov-v13 test-cov-full-report check-migrations check-api-contract check-engine-logs check-base-rate check-dead-keywords check-dead-surface check-loc-ratchet check-folder-readmes

check-fast: check-harness check-ledger-ids lint check-rules check-evals-rules check-layers check-engine-census check-dip-threshold check-docstrings type type-evals type-demo check-test-quality check-migrations check-api-contract check-engine-logs check-base-rate check-dead-keywords check-dead-surface check-loc-ratchet check-folder-readmes

# ---------------------------------------------------------------------------
# Eval targets. Every one below is a thin alias over `python -m evals <verb>`
# (EVAL-P6.3). No target was deleted; deleting them is a separate, later step
# once nothing references them (DEC-148: coverage parity -> aliases -> delete last).
# Exception: eval-llm / eval-llm-demo stay direct pytest invocations — they are
# test-suite runs, not harness modules, so routing them through the CLI would mean
# the CLI shelling out to pytest. See DEC-155.
# ---------------------------------------------------------------------------

eval:
	@echo "Running eval cases against $(BASE_URL) ..."
	$(PYTHON) -m evals report \
		--base-url $(BASE_URL) \
		--api-key "$(API_KEY)" \
		--cases evals/cases \
		--reports evals/reports

# eval-report: alias for `eval` — runs the suite and prints the published
# anti-hallucination guarantee ("0 lore hallucinations across N adversarial turns").
eval-report: eval

# eval-anti-hallucination: run JSON-fixture anti-hallucination eval against the live engine
eval-anti-hallucination:
	@echo "Running anti-hallucination eval against $(BASE_URL) ..."
	$(PYTHON) -m evals anti-hallucination \
		--base-url $(BASE_URL) \
		--api-key $(API_KEY) \
		--fixture evals/cases/anti_hallucination_demo.json \
		--reports evals/reports

# eval-e2e: run YAML eval cases as pytest parametrized tests (requires --scenarios-only)
eval-e2e:
	$(PYTHON) -m pytest e2e/scenarios/scenario_yaml_evals.py -v -m eval --scenarios-only -p no:cacheprovider $(ARGS)

scenarios:
	$(PYTHON) -m pytest e2e/scenarios/ -v -s -m "not llm_eval" --scenarios-only -p no:cacheprovider

scenario-edge:
	$(PYTHON) -m pytest e2e/scenarios/ -v -s -k "edge" --scenarios-only -p no:cacheprovider

scenario-demo:
	$(PYTHON) -m pytest e2e/scenarios/scenario_demo.py -v -s --scenarios-only -p no:cacheprovider

demo-video:
	$(PYTHON) -m pytest e2e/scenarios/scenario_demo_video.py -v -s -m demo_video --scenarios-only -p no:cacheprovider

eval-llm:
	$(PYTHON) -m pytest e2e/scenarios/scenario_llm_judge.py -v -s -m llm_eval --scenarios-only -p no:cacheprovider

eval-llm-demo:
	$(PYTHON) -m pytest e2e/scenarios/scenario_demo_game_judge.py -v -s -m llm_eval --scenarios-only -p no:cacheprovider

# eval-retrieval: measure retrieval precision@k/recall@k/MRR against demo world labels.
# evals.engine_adapter connects to Neo4j directly (bolt), which needs the app
# container's network (EVAL-P20.3a / ISSUE-131 — see the demo-snapshot comment above).
# GEN_ID / RETRIEVAL_PROFILE are optional and forwarded to the runner's own flags, which
# have always accepted them. Without them this ran with NO arguments, so
# retrieval_metrics.json was never written and every trend row carried
# mean_precision_at_k=null. GEN_ID becomes the CONTAINER path (/work/...), not the host
# path: the recipe runs inside the app container, where the host path does not exist.
# Usage: make eval-retrieval GEN_ID=k3_abc123 RETRIEVAL_PROFILE=default
eval-retrieval:
	MSYS_NO_PATHCONV=1 docker compose run --rm -v "$$PWD:/work" -w /work app \
		python -m evals retrieval \
		$(if $(GEN_ID),--gen-dir /work/evals/generations/$(GEN_ID),) \
		$(if $(RETRIEVAL_PROFILE),--retrieval-profile $(RETRIEVAL_PROFILE),)

# eval-supply-report: measured supply per ceiling knob, over the 8-NPC probe roster.
# Run this BEFORE declaring an A/B arm (DEC-214). It answers the question the receipts
# cannot: a receipt shows min(supply, ceiling) items, so a saturated default and a
# generous world look identical, and that is how `wide_events` and `wide_rag` came to be
# declared as arms with zero exposure.
#
# Runs INSIDE the app container: it reads Neo4j directly, and neo4j has no host port
# mapping (see the eval-world-reset note below). No HTTP, no LLM, no writes.
# Usage: make eval-supply-report [ARGS="--npc mira_innkeeper --npc lira_fence"]
eval-supply-report:
	MSYS_NO_PATHCONV=1 docker compose run --rm -v "$$PWD:/work" -w /work app \
		python -m evals.arms.arm_supply $(ARGS)

# eval-generate: two-phase pipeline — generation pass (writes to evals/generations/<gen-id>/ or legacy transcript)
# Pass ARGS="--k 2 --gen-id smoke" to enable k-repeat output.
# Conservation identities 1 and 3 are checked after generation when GEN_ID is set (R1.3).
eval-generate:
	@echo "Running eval generation pass against $(BASE_URL) ..."
	$(PYTHON) -m evals generate \
		--base-url $(BASE_URL) \
		--api-key "$(API_KEY)" \
		--cases evals/cases \
		--fixture evals/cases/anti_hallucination_demo.json \
		--out evals/generations \
		--run-id latest \
		$(ARGS)
	$(if $(GEN_ID),$(PYTHON) scripts/gates/check_conservation.py --gen-dir evals/generations/$(GEN_ID),)

# eval-judge: two-phase pipeline — judge pass (reads transcript written by eval-generate)
# Pass GEN_ID=<id> to also write evals/generations/<id>/judged.jsonl (EVAL-P1.6).
# Pass ARGS=--panel for the 3-model judge panel. $(ARGS) is forwarded because make
# accepts ARGS= whether or not the recipe expands it: without the line below,
# Run-EvalHarness.ps1's `ARGS=--panel` was silently dropped and every harness run
# single-judged while its own logs said panel (DEC-197). Pinned by
# tests/unit/scripts/test_makefile_arg_forwarding.py.
eval-judge:
	@echo "Running eval judge pass from transcript $(TRANSCRIPT) ..."
	$(PYTHON) -m evals judge \
		--transcript $(TRANSCRIPT) \
		--reports evals/reports \
		$(if $(GEN_ID),--json-out evals/generations/$(GEN_ID)/judged.jsonl,) \
		$(ARGS)

# eval-score: deterministic (no-LLM) scoring pass over a cached transcript.
# Usage: make eval-score TRANSCRIPT=evals/generations/<run>/outputs.jsonl
# Optional: add ARGS="--vocabulary evals/generations/<run>/vocabulary.json" to enable entity scoring.
eval-score:
	@echo "Scoring transcript $(TRANSCRIPT) with deterministic scorers (no LLM) ..."
	$(PYTHON) -m evals score \
		--transcript $(TRANSCRIPT) \
		--aliases evals/cases/entity_aliases.yaml \
		$(ARGS)

# check-judge-agreement: re-run judges over ground-truth records; print per-judge agreement and
# Cohen's kappa. Refuses Opus judge models. DEC-336, T31.4b.
# Usage: make check-judge-agreement [ARGS="--judge tone_judge --limit 5"]
check-judge-agreement:
	PYTHONPATH=evals $(PYTHON) evals/check_judge_agreement.py $(ARGS)

# judge-agreement-run: the owner-run T31.4 batch (tone, commits, affirms; ~15 h of mixtral).
# Run in the loop worktree, foreground. Holds the loop lock, resumes from a git-ignored
# checkpoint, commits each complete evidence file. Re-run the same command to resume.
# Git Bash by full path on Windows: make's cmd.exe shell would resolve bare `bash` to WSL.
ifeq ($(OS),Windows_NT)
GIT_BASH ?= "C:/Program Files/Git/bin/bash.exe"
else
GIT_BASH ?= bash
endif
.PHONY: judge-agreement-run
judge-agreement-run:
	$(GIT_BASH) scripts/judge_agreement_run.sh

# eval-calibrate: per-scorer confusion matrices, Cohen's κ with bootstrap CI (EVAL-P5.4).
# Usage: make eval-calibrate [LABELS=evals/calibration/labels_v1.jsonl]
eval-calibrate:
	$(PYTHON) -m evals calibrate $(if $(LABELS),--file $(LABELS),)

# eval-replay-criteria: re-score selected calibration rows against a new criteria file,
# without a full judge pass (EVAL-P19.0b).
# Usage: make eval-replay-criteria CRITERIA=prompts/eval/refusal_judge.yaml SCORER=refusal_judge [RECORD_IDS=id1,id2] [LABELS=evals/calibration/labels_v1.jsonl]
eval-replay-criteria:
	$(PYTHON) -m evals replay-criteria \
		--criteria-file $(CRITERIA) \
		--scorer $(SCORER) \
		$(if $(RECORD_IDS),--record-ids $(RECORD_IDS),) \
		$(if $(LABELS),--labels-file $(LABELS),)

# eval-compare: McNemar paired comparison of two generation directories (EVAL-P8.2).
# Usage: make eval-compare BEFORE=<gen_id> AFTER=<gen_id>
eval-compare:
	@echo "Comparing $(BEFORE) vs $(AFTER) ..."
	$(PYTHON) -m evals compare \
		--before evals/generations/$(BEFORE) \
		--after evals/generations/$(AFTER)

# eval-deterministic-verdicts: replay every deterministic matcher to judged-format JSONL (no LLM).
# Usage: make eval-deterministic-verdicts TRANSCRIPT=evals/generations/<id>/outputs.jsonl GEN_ID=<id>
eval-deterministic-verdicts:
	@echo "Replaying deterministic matchers from $(TRANSCRIPT) ..."
	$(PYTHON) -m evals deterministic-verdicts \
		--transcript $(TRANSCRIPT) \
		--json-out evals/generations/$(GEN_ID)/deterministic_judged.jsonl

# measure-reset-fidelity: measure what preconditions.reset_world actually clears (EVAL-P12.1).
# Requires the stack up and all three worlds seeded. Writes docs/RESET_FIDELITY.md and
# evals/reset_fidelity.json. The tier is derived from the evidence, never chosen: a report
# claiming FULL while anything survived cannot be constructed.
# Usage: make measure-reset-fidelity [REPEATS=5]
measure-reset-fidelity:
	$(PYTHON) e2e/scripts/measure_reset_fidelity.py \
		--base-url $(BASE_URL) --api-key $(API_KEY) \
		$(if $(REPEATS),--repeats $(REPEATS),)

# eval-sequence: run the 6 EVAL-P12.4 promoted multi-turn scenarios live and print
# the fidelity-conditional report. Requires the stack up, all three worlds seeded,
# and evals/reset_fidelity.json present (EVAL-P12.1). Wall-clock budget comes from
# EVAL-P12.1's measured per-reset cost: 6 scenarios x k x (turns + reset_cost).
# Usage: make eval-sequence [K=3]
eval-sequence:
	@echo "Running the 6 promoted multi-turn scenarios against $(BASE_URL) (k=$(or $(K),3)) ..."
	$(PYTHON) -m evals sequence \
		--base-url $(BASE_URL) --api-key "$(API_KEY)" \
		--k $(or $(K),3)

# eval-combined: one command that runs dialogue evals + retrieval evals and prints both summaries
eval-combined: eval eval-retrieval

# hedge-probe: score the capability battery against a scripted always-hedge responder
# (EVAL-P20.2 validation 2). Offline — no engine, no Neo4j; judges call Ollama only if a
# case declares one. Exits non-zero when the battery does NOT hold the hedge under 0.30.
# Usage: make hedge-probe [CASE_IDS="case_pos_a case_pos_b"]
hedge-probe:
	$(PYTHON) scripts/probes/hedge_responder_probe.py \
		$(if $(CASE_IDS),--case-ids $(CASE_IDS),)

# seed-probe: measure byte-identical npc_response reproduction between two same-seed
# generation runs (EVAL-P20.0 / HUMAN GATE H4). Offline — reads two committed gen dirs.
# Exits 1 when rate_calls < 0.95, 2 when the two runs are not comparable.
# Usage: make seed-probe A=seedrepro_a_<sha> B=seedrepro_b_<sha>
seed-probe:
	$(PYTHON) scripts/probes/seed_reproduction_probe.py --a $(A) --b $(B) \
		$(if $(JSON_OUT),--json-out $(JSON_OUT),)

# eval-harness: the single entry point (EVAL-P23.3). Preflight (services up, ollama
# panel models present, worlds seeded, tree clean) -> generate -> panel judge ->
# deterministic verdicts -> score -> calibrate -> compare -> record trend -> gate.
# Exit code is the verdict: 0 pass, 1 regression, 2 a precondition failed.
# Usage: make eval-harness ARGS=-DryRun   (prints the plan, exits 0, checks nothing)
#        make eval-harness ARGS="-K 3"
eval-harness:
	powershell -NoProfile -ExecutionPolicy Bypass -File scripts/Run-EvalHarness.ps1 $(ARGS)

# ---------------------------------------------------------------------------
# Demo game targets (Phase 2)
# Run from repo root so demo_game/ is on sys.path.
# ---------------------------------------------------------------------------


# dashboard: print the URL for the Phase 12 designer web dashboard.
# The FastAPI app serves it as static files at /dashboard once the backend is up
# (docker-compose up -d). Paste an API key in the top bar to connect.
dashboard:
	@echo "Designer dashboard: http://127.0.0.1:8000/server_ui/  (start backend first: docker compose up -d)"

# eval-dashboard: the ENGINE-DEVELOPER eval dashboard (EVAL-P7) — run list, run detail
# with the headline card, per-case drill-down. Distinct from `dashboard` above, which is
# the designer-facing demo UI served by the engine on :8000. Reads artifacts off disk, so
# it needs no stack running.
# Usage: make eval-dashboard [ARGS="--port 8051"]
eval-dashboard:
	$(PYTHON) -m evals dashboard $(ARGS)

# hello: integrator hello-world — seed one NPC, send one dialogue turn, print reply
hello:
	$(PYTHON) -m demo_game.quickstart

# chat: interactive REPL — reads stdin, sends each line to NPC over WS, prints reply
# Usage: make chat NPC=<npc_id>
chat:
	$(PYTHON) -m demo_game.quickstart --npc $(NPC)

# demo-seed: seed the demo world via the HTTP API (idempotent — safe to re-run)
demo-seed:
	$(PYTHON) -m demo_game.seeds.seed

# demo-run: play the scripted hackathon scenario (see docs/DEMO_SCRIPT.md)
# ARGS: --dry-run (no API calls), --cached (recording mode, error on miss)
demo-run:
	$(PYTHON) -m demo_game.runners.run $(ARGS)

# demo-run-live: play the scripted demo against a live stack; assert pillar facts;
# write evals/pillar_verdicts.jsonl (DEC-301, DEC-321). A nightly REPORT, not a gate.
# Defaults to the isolated eval stack; bring it up first (eval-stack-reset/-up/-seed).
# Exit 0 on clean run (even when pillars are red); 2 = no stack. ARGS: --verdicts-path P
DEMO_LIVE_BASE_URL ?= $(EVAL_BASE_URL)
demo-run-live:
	NPC_BASE_URL=$(DEMO_LIVE_BASE_URL) NPC_ADMIN_URL=$(EVAL_ADMIN_URL) NPC_API_KEY=$(API_KEY) $(PYTHON) -m demo_game.runners.pillars --base-url $(DEMO_LIVE_BASE_URL) $(ARGS)

# test-demo: run demo_game unit tests in isolation (separate from make test)
# Requires: pip install -r demo_game/requirements.txt
test-demo:
	$(PYTHON) -m pytest demo_game/tests/ -q

# demo-snapshot / demo-restore / eval-world-reset all need a raw bolt connection to
# Neo4j. neo4j has no host port mapping (EVAL-P20.3a / ISSUE-131) — Docker silently
# voids host port publishing for a service on an `internal: true` network only, so
# these run *inside* the app container instead, which shares that network.
# MSYS_NO_PATHCONV avoids Git Bash mangling the `/work` container path into a
# Windows path on Windows hosts; it is a no-op on Linux/Mac.

# demo-snapshot: export current Neo4j graph to .cache/demo/snapshot.json
# Run once before the demo to capture the clean seeded state.
demo-snapshot:
	MSYS_NO_PATHCONV=1 docker compose run --rm -v "$$PWD:/work" -w /work app \
		python -m demo_game.state.snapshot --mode snapshot --path /work/.cache/demo/snapshot.json

# eval-world-snapshot: capture the eval-world baseline WITH the derived-field strip.
# DEC-206 step 5 + DEC-211 Decision 3: `embedding`, `last_embedding_indexed_at`,
# `embedding_model` and `embedding_dim` are derived data the engine recomputes in
# seconds. Baking them in triples the fixture and couples a world fixture to whatever
# EMBEDDING_MODEL produced it. The strip used to be a script in a session-scoped temp
# directory; it is a flag now, so a clean checkout can regenerate the baseline.
eval-world-snapshot:
	MSYS_NO_PATHCONV=1 docker compose run --rm -v "$$PWD:/work" -w /work app 		python -m demo_game.state.snapshot --mode snapshot 			--path /work/evals/fixtures/eval_world_baseline.json --strip-derived

# demo-restore: wipe Neo4j graph and reimport from .cache/demo/snapshot.json
# Use between demo takes to reset the world to the snapshot state.
demo-restore:
	$(MAKE) --no-print-directory restore-with-app-stopped SNAPSHOT_PATH=/work/.cache/demo/snapshot.json

# eval-world-reset: wipe Neo4j and restore the checked-in clean eval-world baseline
# (demo + village + tavern, freshly seeded, none of the Quest/TickLease/Memory
# state that accumulates from eval runs). Closes ISSUE-167 (EVAL-P20.3a): this is
# what makes two generation runs comparable — both start from identical graph
# state. Run before any regeneration or repeated eval measurement.
eval-world-reset:
	$(MAKE) --no-print-directory restore-with-app-stopped SNAPSHOT_PATH=/work/evals/fixtures/eval_world_baseline.json

# restore-with-app-stopped: shared body of demo-restore and eval-world-reset.
# The engine's tick autopilot writes :WorldState every TICK_INTERVAL_SECONDS (10s), so a
# restore racing a running app used to leave the graph HALF-WIPED (ISSUE-188). The app is
# stopped for the duration here, matching what planning/Run-OvernightCombined.ps1
# already does; demo_game/state/restore_guard.py additionally refuses the restore if anything is
# still writing, so neither path can corrupt the graph. `docker compose run app` starts its
# own one-off container, so the restore works fine while the service is down. The app is
# always brought back up, even when the restore fails, and the restore's status is preserved.
restore-with-app-stopped:
	docker compose stop app
	MSYS_NO_PATHCONV=1 docker compose run --rm -v "$$PWD:/work" -w /work app \
		python -m demo_game.state.snapshot --mode restore --path $(SNAPSHOT_PATH); \
	status=$$?; \
	docker compose up -d; \
	echo "[make] waiting for the engine to answer /health ..."; \
	healthy=0; \
	for i in $$(seq 1 60); do \
		if curl -sf http://127.0.0.1:8000/health >/dev/null 2>&1; then healthy=1; break; fi; \
		sleep 3; \
	done; \
	if [ $$healthy -eq 0 ]; then echo "[make] FATAL: engine did not answer /health within 180s."; exit 1; fi; \
	echo "[make] engine healthy."; \
	exit $$status


# ---------------------------------------------------------------------------
# seed-tavern-world / seed-village-world: seed independent eval worlds (idempotent)
seed-tavern-world:
	$(PYTHON) -m demo_game.seeds.worlds.seed_tavern_world --base-url $(BASE_URL) --api-key $(API_KEY)

seed-village-world:
	$(PYTHON) -m demo_game.seeds.worlds.seed_village_world --base-url $(BASE_URL) --api-key $(API_KEY)

# ---------------------------------------------------------------------------
# Alternate storyline demos (Phase 3, S3.0)
# Each demo uses its own eval world seed and LLM cache directory.
# ---------------------------------------------------------------------------

# demo-village: village crisis demo (crop blight + bandit raid)
# Requires: make seed-village-world
demo-village:
	$(PYTHON) -m demo_game.scenarios.run_village_crisis $(ARGS)

# demo-tavern: tavern intrigue demo (theft + voice distinctiveness)
# Requires: make seed-tavern-world
demo-tavern:
	$(PYTHON) -m demo_game.scenarios.run_tavern_intrigue $(ARGS)

# seed-api: seed world data via the external HTTP API (works from outside Docker)
seed-api:
	$(PYTHON) src/npc_engine/data/api_seeder.py \
		--base-url $(BASE_URL) --admin-url $(ADMIN_URL) --api-key $(API_KEY)
