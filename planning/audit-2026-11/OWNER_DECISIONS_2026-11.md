# Owner Decisions — Audit 2026-11

**Frozen at:** `8aca2d23` · **Date produced:** 2026-11-17

This file lists every question that only you can answer: decisions that require a product
call, a legal judgement, or a priority trade-off outside the agent's authority. Work down
the list in rough order of leverage; the unblocks field names what stays on ice until you
answer. **A blank answer means undecided.** Fill in the Answer field and commit; S6-roadmap
will incorporate each filled answer into the next phase.

Evidence IDs map to `findings/` JSON files. Rule references map to CLAUDE.md "The strict rules".

---

## D-001: Target repo layout — approve 11-folder structure

**Context:** The repo has 15+ top-level folders. D05 proposes collapsing to 11: `.claude .github .vscode demo_game docs e2e evals meta(or project-harness) scripts src tests`, renaming `dashboard/` to `server_ui/`, and moving `packaging/` contents to `scripts/`. The layout has never been formally ratified in DECISIONS.md. `seeds/` exists at root alongside `demo_game/seeds/` with no explanation. The `prompts/` root split (`runtime/` in `src/`, `eval/` at root) is accepted; the question is whether `prompts/canned/` is demo fixture data (→ `demo_game/`) or engine data (→ `src/npc_engine/data/`). Agent D05 carries a `blind_violation` flag (could not read DECISIONS.md); the layout is cross-checked but not 100% certain to avoid an open DEC.

**Options:**
1. Approve the 11-folder target as stated. Absorb `seeds/` into `demo_game/seeds/`. Move `prompts/canned/` to `demo_game/fixtures/`. Rename `dashboard/` → `server_ui/`. Rename `packaging/` contents to `scripts/`.
2. Approve the 11-folder target but keep `seeds/` at root as server-side seeding data distinct from demo content.
3. Leave the layout decision to a later phase; defer until after the LOC ratchet push.

**Recommended default:** Option 1. `seeds/` root ambiguity confuses every newcomer; absorbing it into `demo_game/seeds/` removes a MAP.md "could not place" entry. `prompts/canned/` reads as demo fixture data because it feeds the demo scenario only.

**Unblocks:** D05-001 task series; D05-010 (rename dashboard); D05-002 (evals heap split); D05-003 (scripts heap split); Makefile `packaging/` reference cleanup (D03-scripts-packaging-root-007, D05-008).

**Answer:** option 1: approve the 11-folder target as stated. The management-docs slot is named `planning/` (see D-002), not `meta/`. Approved: file-deletion (the moves, renames and merges this layout requires).

---

## D-002: Rename `project-harness/` to `meta/`

**Context:** D05-009 proposes renaming `project-harness/` to `meta/` on the grounds that the current name reads as CI tooling ("harness") and misleads engineers into thinking it is part of the test infrastructure. The actual contents are management documents: ROADMAP, ISSUES, DECISIONS, PATTERNS, audit runner. The audit-2026-11 runner lives here and would move with it. The rename requires updating every `@-import` in CLAUDE.md and all tool calls that hardcode `project-harness/`.

**Options:**
1. Rename to `meta/` now as part of the layout cleanup sprint.
2. Rename to `project/` (shorter, less ambiguous).
3. Keep `project-harness/` and add a note in `docs/overview.md` explaining it is the management docs hub.

**Recommended default:** Option 1. `meta/` is short, clearly non-code, and the rename is mechanical (grep + sed one-liner). Delay makes the alias more load-bearing over time.

**Unblocks:** D05-009 task; MAP.md "could not place" entry for `project-harness/`.

**Answer:** rename `project-harness/` to `planning/` (not `meta/`, `project/` or `workflow/`). It is its own task, run while the overnight loop is stopped, and it updates every reference (CLAUDE.md @-imports, scripts/, Makefile, gates, .claude/ commands and skills). Approved: file moves of the whole folder.

---

## D-003: Admin route isolation mechanism

**Context:** D01-004 (P1): `GET /v1/admin/protected` currently uses a documentation-only convention that admin routes are "not exposed in production." There is no network-layer firewall, no IP allowlist, no separate server binding, and no middleware that distinguishes admin vs public callers beyond the shared API-key mechanism. A misconfigured reverse proxy or cloud load balancer would expose all admin routes.

**Options:**
1. Add an `X-Admin-Token` secondary secret read from env; require it on every `/admin/` route in addition to the API key.
2. Bind admin routes to a separate internal port (e.g. 8081) that the reverse proxy does not expose.
3. Add a middleware `AdminOnly` that checks the calling IP against an `ADMIN_CIDR` env variable; return 403 for all other callers.
4. Document the convention formally and accept the risk (keep as-is with a DECISIONS.md entry).

**Recommended default:** Option 2 (separate port). It eliminates the misconfigured-proxy risk class entirely and requires no per-request secret. If two-port binding is too operationally complex, Option 3 (CIDR guard) is the minimum mechanical control.

**Unblocks:** D01-004 task; security sign-off on first studio deploy.

**Answer:** option 2: bind admin routes to a separate internal port that the reverse proxy does not expose.

---

## D-004: CORS policy

**Context:** D01-006 (P1): CORS is not configured. If a browser-based studio admin UI (e.g. `dashboard/`) ever fetches the NPC API directly, all cross-origin requests will be blocked by default. If the API is intended to be server-to-server only (never browser-facing), CORS is irrelevant and adding it would be misleading.

**Options:**
1. API is server-to-server only: add `CORS_ENABLED=false` to Settings and document the constraint. Reject the finding.
2. `dashboard/` or external studio UIs may be browser-based: configure `starlette.middleware.cors.CORSMiddleware` with an explicit `CORS_ORIGINS` env variable; fail startup if it is unset in production.
3. Add a permissive wildcard CORS header now and tighten later.

**Recommended default:** Option 1 if dashboard is served from the same origin or as a file; Option 2 if the admin UI ever runs on a different domain. Wildcard CORS (Option 3) is not acceptable for an authenticated API.

**Unblocks:** D01-006 task; `server_ui/` rename decision (D-001).

**Answer:** option 1: the API is server-to-server only; add `CORS_ENABLED=false` and document it. Revisit only if a dashboard is ever served from another origin.

---

## D-005: LLM factory and distortion registry — OCP pattern

**Context:** D02-002 and D02-003 (P1): CLAUDE.md states "new backends and distortion types arrive as new files" (the OCP pattern). Neither is true today: all three LLM backends register inside `factory.py`; `distortion_strategy.STRATEGY_REGISTRY` is a hardcoded dict. Adding a new type requires editing an existing file in both cases. The claim in CLAUDE.md is false. Fixing this involves either (a) switching to entry-point self-registration (import-time side effect), or (b) updating CLAUDE.md and DECISIONS.md to say the pattern is aspirational/planned for 3+ types. DEC-042 covers the tick_scheduler size waiver; this is a separate question about the stated extensibility pattern.

**Options:**
1. Implement plugin-style self-registration for both LLM factory and distortion registry now. Each new type imports and calls `register()` once; `factory.py` becomes a pure dispatcher.
2. Update CLAUDE.md to remove the OCP claim for factories; add DECISIONS.md entry saying the pattern will be adopted at 3+ backends. Keep hardcoded dicts.
3. Remove the OCP claim only for distortion (too many types already); keep the factory claim and implement self-registration there alone.

**Recommended default:** Option 2. With two LLM backends and two distortion types, the DIP threshold (Rule 4) for Protocols is exactly met. Self-registration adds indirection cost with no current benefit. Update the docs to match the code.

**Unblocks:** D02-002, D02-003 tasks; CLAUDE.md accuracy.

**Answer:** option 1 (overrides the default): self-registration for both the LLM backend factory and the distortion strategy registry; `factory.py` becomes a pure dispatcher.

---

## D-006: Tick engine constructor and extensibility

**Context:** D02-001, D02-005, D02-006 (P1): Adding a new tick engine requires editing 5+ files: `tick_scheduler.py` (139-line `__init__`), `scheduler_config.py`, `TickConfig`, `tick_scheduler_factory.py`, and an ISSUES.md entry. The `TickScheduler.__init__` is 139 lines, violating the 40-line hard limit. DEC-042 waives the file-size limit for `tick_scheduler.py` as an orchestrator; it does not waive the 40-line function limit. The fix is to collapse the 24+ Optional kwargs into an `EngineRegistry` dataclass and pass that as one parameter.

**Options:**
1. Refactor `TickScheduler.__init__` to accept a single `EngineRegistry` dataclass; each engine type registers itself via `EngineRegistry.register()` called at module import. 5-file cost drops to 1-file cost (new engine file + one import in the registry).
2. Keep the current approach; add a code-generation helper that stamps the boilerplate for a new engine. Update DECISIONS.md to ratify the 5-file pattern.
3. Partial fix: collapse kwargs into a dict without self-registration; still requires 3-file edit but fixes the 40-line violation.

**Recommended default:** Option 1. The function-length violation has no waiver and must be fixed regardless. The registry collapse is mechanical and unblocks Rule 4 compliance and all future engine additions.

**Unblocks:** D02-001, D02-005, D02-006 tasks; DEC-042 reassessment; `check-dip-threshold` gate cleanliness.

**Answer:** option 1: `EngineRegistry` refactor with self-registration.

---

## D-007: Monolithic prompt hash vs per-engine prompt hashes

**Context:** D02-004 (P2): All evals share one `npc_engine_hash` computed from the entire `prompts/` tree. Any change to any prompt invalidates every eval run, even if only one engine's prompt changed. The proposal is to compute one hash per engine subdirectory and stamp it on each eval case, so a change to `dialogue/` does not orphan `gossip/` runs.

**Options:**
1. Implement per-engine hashes (`engines.dialogue_hash`, `engines.gossip_hash`, etc.) in the eval runner; phase out the monolithic hash.
2. Keep the monolithic hash but document the invalidation behaviour. Accept wider-than-necessary eval orphaning.
3. Add a "hash_scope" field to each eval case specifying which subdirectory it tracks.

**Recommended default:** Option 1. The orphaning problem grows with every new engine and every prompt edit. Per-engine hashes are low implementation cost.

**Unblocks:** D02-004 task; eval comparability across prompt-edit cycles.

**Answer:** option 1: per-engine prompt hashes; phase out the monolithic hash.

---

## D-008: 40-line rule exemption for orchestrators

**Context:** D03-src-engines-007 (P2) challenges the 40-line hard limit for orchestrator functions. CLAUDE.md states "no function over 40 lines" with no exception class. Several orchestrator functions (e.g. `advance()`, the gossip driver loop) are 50–80 lines of sequential step calls that cannot be meaningfully split without introducing wrapper functions that obscure the control flow. The question is whether CLAUDE.md should add an explicit orchestrator exemption, or whether these functions must be split regardless.

**Options:**
1. Add an explicit exemption to CLAUDE.md: orchestrator functions — defined as functions that call 5+ named sub-functions with no logic between calls — may be up to 80 lines. Gate: add an `--orchestrator-exempt` flag to `check_function_length.py`.
2. No exemption: split every function at 40 lines regardless of category. Use named private helpers even if they are thin wrappers.
3. Raise the universal limit from 40 to 60 lines.

**Recommended default:** Option 1. A named, gated exemption is better than silent violations or meaningless wrappers. Option 3 inflates the limit globally for a problem that is specific to one pattern.

**Unblocks:** D03-src-engines-007 task; DEC-042 reassessment; `check_function_length.py` gate.

**Answer:** no exemption and no forced splitting. The 40-line limit counts statements (AST), not physical lines: docstrings, comments and blank lines do not count, and a statement spread over several lines counts once. The limit stays 40 with no exemptions. Update `check_function_length.py` and the CLAUDE.md wording to match. 'Prefer the simpler, more legible version' stays a review principle (ungated).

---

## D-009: Judged eval layer survival and T17.1

**Context:** D08-004 (P2, weakens T17.1): The calibration, kappa, adjudication, and judge pipeline modules (~2,500 LOC) exist for the judged eval layer. D08-004 argues these cannot be published because the judge calibration is below trust threshold (insufficient inter-annotator agreement, no ground-truth corpus for FEEL pillar). Programme Rule 8 prefers deterministic assertions over model calls. T17.1 is an open task on the eval harness. Three additional findings weaken T17.1: D03-evals-001 (flat heap impedes extension), D04-evals-001 (calibration imports from wrong path), D04-evals-002 (DEC-226 not updated for new evals/ files). **Question:** does T17.1 plan to repair the judged layer, or accept deletion and replace with deterministic assertions?

**Options:**
1. Repair: allocate time in T17 to build a human-annotated ground-truth corpus for the FEEL pillar; use it to calibrate judges and re-enable publication. Keep all 2,500 LOC.
2. Delete the judged layer now: remove calibration/kappa/adjudication modules (~2,500 LOC); replace with deterministic assertion checks in the eval runner. Amend T17.1 to reflect the new scope. Update DEC-226.
3. Freeze the judged layer without deletion: keep the code, mark it `# NOT_FOR_PUBLICATION`, and exclude it from eval reports. Revisit in phase 3.

**Recommended default:** Option 2. The LOC ratchet favours deletion. Rule 8 favours deterministic. The ground-truth corpus work is unbounded in scope. Option 3 creates dead code that future agents will need to re-investigate.

**Unblocks:** D08-004 task; D03-evals-001, D04-evals-001, D04-evals-002 cleanup; T17.1 scope; DEC-226 update; `check-loc-ratchet` delta.

**Answer:** repair, do not delete (overrides the default). Ground truth is the existing `evals/calibration/labels_v1.jsonl` (393 owner labels + 354 Opus labels); Opus labels count as ground truth alongside the owner's, and each record keeps its labeller so agreement can also be shown on owner labels only. Keep it simple and owner-editable: one human-readable ground-truth file per judge (record id, player message, NPC output, criteria, label, labeller, note) that the owner edits by hand, and ONE make target that re-runs the current judges over every ground-truth record and prints per-judge agreement and kappa against the labels. No new labelling pipeline: delete the import/prelabel/adjudication/stratification machinery and artefacts that the single editable file makes redundant (raw_labels*, *.bak, label_order*, coverage_gaps, superseded label prompts and their make targets) where nothing else reads them. Judges must not run on an Opus model (the labeller). Amend T17.1 only where it conflicts with this.

---

## D-010: API response convention — OkEnvelope vs flat

**Context:** D09-003 (P1): The API has three inconsistent response patterns across endpoints: `{"ok": true, "data": {...}}` (most routes), `{"result": {...}}` (some action routes), and flat objects with no envelope (a few read routes). Studios integrating the API see different shapes from different endpoints. D09-003 proposes committing to `{"ok": bool, "data": T | null, "error": str | null}` universally, as stated in `docs/API.md`.

**Options:**
1. Enforce OkEnvelope universally: audit all routes, wrap any bare responses, update tests and SDK. Update `docs/API.md` to show the canonical shape.
2. Leave the envelope optional for idempotent GET routes (they may return bare objects); enforce it only for POST/PATCH/DELETE.
3. Adopt a different convention (JSON:API, RFC 7807 problem detail, etc.) and migrate to it.

**Recommended default:** Option 1. The current inconsistency is a studio integration friction point. OkEnvelope is already the stated standard; the fix is normalisation, not a new convention.

**Unblocks:** D09-003 task; OpenAPI artefact (D-011); SDK generation.

**Answer:** option 1: enforce the OkEnvelope universally.

---

## D-011: Committed OpenAPI artefact

**Context:** D09-004 (P1): There is no `contracts/openapi.json` checked into the repo. Studios must run the server to introspect the API. DEC-254 is cited as agreeing with this proposal, but the file has not been generated. The question is whether to generate it at CI time (committed) or only at server startup (not committed).

**Options:**
1. Generate `contracts/openapi.json` via `make generate-openapi` and commit it. Add a CI step that regenerates and fails if the committed file differs from generated.
2. Generate at startup only; expose via `GET /openapi.json`. Document the URL in `docs/API.md`. Do not commit.
3. Use a third-party spec file (hand-authored) in `contracts/` instead of auto-generated.

**Recommended default:** Option 1. A committed artefact lets studios read the contract without running a server. The CI diff check prevents silent divergence.

**Unblocks:** D09-004 task; SDK generation; studio onboarding time.

**Answer:** option 1: commit `contracts/openapi.json`, regenerate via make target, CI fails on drift. Approved: CI config change.

---

## D-012: Tick replay dedup for 14 non-interval engines

**Context:** D10-tick-002 and D10-tick-003 (P1): On distributed retry, `DialogueEngine` deduplicates via `IdempotencyService` on `turn_id`. For the 14 non-interval engines (all tick-driven), no such dedup exists. ISSUE-165 tracks this. If a tick job is retried by the scheduler, those engines may apply their effects twice (double gossip, double emotion decay, etc.). The question is whether all 14 are idempotent by construction, or whether dedup infrastructure needs to be added.

**Options:**
1. Audit all 14 engines and classify each as idempotent (safe to retry) or non-idempotent. For non-idempotent ones, add a `tick_id` dedup check using `IdempotencyService`. Resolve ISSUE-165.
2. Make all tick engines idempotent by construction: use MERGE instead of CREATE for all graph writes, use arithmetic deltas for numeric fields. No dedup service needed.
3. Accept the current behaviour: add a note that tick schedulers must not retry on the current deployment model.

**Recommended default:** Option 2 where possible, Option 1 where MERGE semantics are genuinely ambiguous (e.g. emotion decay is not a pure set operation). Option 3 is not acceptable for middleware sold to studios with arbitrary deployment topologies.

**Unblocks:** ISSUE-165 closure; D10-tick-002, D10-tick-003 tasks; distributed deployment safety.

**Answer:** neither option as written: one scheduler-level dedup. After each engine finishes a tick, record the (tick, engine) pair with the existing `IdempotencyService`; when a tick range is retried, skip pairs already recorded. This covers all 14 engines in one place, with no per-engine audit and no MERGE rewrites. Log an ISSUE for the case it does not cover (an engine crashing part-way through its own writes). Resolves ISSUE-165.

---

## D-013: Quest slot-fill — deterministic scorer vs LLM

**Context:** D11-004 (P2): The quest slot-fill engine fires up to 3 LLM calls per NPC per quest evaluation cycle to determine whether a slot is filled. D11-004 argues this is covered by Programme Rule 8 (prefer deterministic): slot-fill is essentially a predicate check against graph facts that the retrieval layer already provides. A rule-based scorer over graph-state would be faster, cheaper, and testable with standard unit tests.

**Options:**
1. Replace LLM slot-fill with a deterministic graph-predicate scorer: define `SlotFillPredicate` as a typed rule evaluated against `NPCState`. Keep LLM for free-text slots only.
2. Keep LLM slot-fill but add a caching layer so repeated evaluations in the same tick do not repeat the calls.
3. Keep as-is; document the LLM-call budget in the system architecture notes.

**Recommended default:** Option 1. Rule 8 is explicit. The graph already holds the facts; the LLM is recapitulating them in natural language. The savings are ~3 LLM calls per NPC per quest cycle.

**Unblocks:** D11-004 task; tick latency improvement; eval coverage for quest slot transitions.

**Answer:** option 3: keep LLM slot-fill as is. Quests are meant to be chosen by the LLM from the graph, not bounded by pre-written rules. D11-004 is rejected; no task.

---

## D-014: `_svc` forwarding wrapper audit

**Context:** D04-src-graph-005 (P2): ~30 `_svc` methods across 15+ graph service files are single-line forwarding wrappers (`def _svc_foo(self, ...): return self._svc.foo(...)`). Rule 7 (one path per concept) suggests these wrappers are a second path. The question is whether they were added deliberately as an interface-narrowing pattern, or as accidental boilerplate from copy-paste.

**Options:**
1. They are deliberate: document the `_svc` narrowing pattern in PATTERNS.md; keep all wrappers.
2. They are accidental: delete all `_svc` wrappers; callers invoke `self._svc.foo(...)` directly.
3. Hybrid: keep wrappers that override or transform arguments; delete pure pass-throughs.

**Recommended default:** Option 3. Pure pass-throughs add indirection without narrowing. The fact that ~30 exist without documentation supports the "accidental" reading.

**Unblocks:** D04-src-graph-005 task; Rule 7 compliance; ~260 LOC potential reduction.

**Answer:** option 3: keep wrappers that transform arguments; delete pure pass-throughs.

---

## D-015: Node payload validation path

**Context:** D04-src-core-006 (P2): `NodePayloadValidator.validate()` returns `None` on unknown node types (silent passthrough) instead of raising a typed error. This means malformed payloads for unrecognised types reach the graph write layer without validation. The question is whether silent passthrough is an intentional extensibility mechanism (new node types are valid before they are registered) or a latent bug.

**Options:**
1. It is intentional: document in PATTERNS.md that unrecognised node types pass validation; add a warning log entry instead.
2. It is a bug: raise `UnknownNodeTypeError` from `utils/errors.py` for unrecognised node types.
3. Make behaviour configurable: `NodePayloadValidator(strict=True)` raises; `strict=False` (default) logs and passes through.

**Recommended default:** Option 2. Middleware sold to studios should fail fast on unknown types; silent passthrough produces ghost data in Neo4j that is hard to diagnose. If extensibility is needed, studios should register node types in `game_schema.yaml` first.

**Unblocks:** D04-src-core-006 task; graph correctness guarantee.

**Answer:** option 2: it is a bug; raise `UnknownNodeTypeError`.

---

## D-016: Root `seeds/` — server seeding data or demo fixture?

**Context:** D05-006 (P2): `seeds/` exists at the repo root alongside `demo_game/seeds/`. MAP.md cannot determine which is canonical. The root `seeds/` may be server-side seeding data (used by `make seed` to populate a production Neo4j), or it may be a stale copy of `demo_game/seeds/`. The falsifier could not verify this (banned-files constraint).

**Options:**
1. `seeds/` is server-side seeding data: keep it at root, rename to `server_seeds/` for clarity, document in `docs/overview.md`.
2. `seeds/` is a stale copy: delete it; `demo_game/seeds/` is canonical.
3. Merge both into `demo_game/seeds/`; rename to reflect that the demo scenario seeds the server on first run.

**Recommended default:** Option 2 if `make seed` does not reference root `seeds/`; Option 3 if it does. Run `grep -r "seeds/" Makefile` to confirm before deleting.

**Unblocks:** D05-006 task; MAP.md "could not place" entry.

**Answer:** option 3: root `seeds/` is not a stale copy (it holds the tavern and village world seeders used by `make seed-tavern-world` / `seed-village-world`). Merge it into `demo_game/seeds/` (worlds under `demo_game/seeds/worlds/`) and repoint the make targets and tests. Then make every test, e2e scenario, quickstart and demo use the seeds in `demo_game/seeds/`; delete duplicate world fixtures defined elsewhere. Approved: file-deletion of root `seeds/` after the move.

---

## D-017: Licence file

**Context:** D14-001 (P1): There is no `LICENSE` file. The middleware is described as licensed to game studios, implying it is not open-source, but there is no SPDX identifier, no copyright notice, and no machine-readable licence. Studios integrating the SDK cannot confirm IP provenance. If any dependency is LGPL (Qwen2.5-7B uses `qwen-research` licence, which restricts commercial use in some readings), the absence of a licence means the repo cannot be cleared by studio legal teams.

**Options:**
1. Proprietary / commercial licence: add a `LICENSE` file stating "All rights reserved. Commercial use requires a licence agreement with [company]." Add SPDX `LicenseRef-Proprietary` to pyproject.toml.
2. Open-source the middleware under Apache-2.0 or MIT; add `LICENSE` and SPDX identifier.
3. Add a `LICENSE` placeholder with a legal team review notice; unblock the CI check now and fill in later.

**Recommended default:** This is a legal/business decision; the agent cannot recommend one option over another. The minimum unblocking action is Option 3 (placeholder).

**Unblocks:** D14-001 task; studio legal review; Qwen2.5-7B commercial use clearance.

**Answer:** add a `LICENSE` file reading 'Copyright (c) 2026 Lohann Colle. All rights reserved.' and SPDX `LicenseRef-Proprietary` in pyproject.toml. The project is private; no commercial licence text.

---

## D-018: Lock file tooling

**Context:** D14-002 (P2): `pyproject.toml` uses floating version ranges (e.g. `fastapi>=0.110`). There is no `requirements.lock` or `uv.lock` file. Reproducibility across developer machines and CI depends on pip's resolver selecting the same versions. With `neo4j>=5.19` and `pydantic>=2.7`, a minor upstream release can silently change behaviour.

**Options:**
1. Add `uv lock` and commit `uv.lock`. Update CI to use `uv sync --frozen`.
2. Add `pip-compile` and commit `requirements.lock`. Update CI to use `pip install -r requirements.lock`.
3. Pin all versions to exact matches in `pyproject.toml` without a lock file tool.

**Recommended default:** Option 1 (`uv`). It is already a development dependency (`uv run pytest` is in the Makefile). No new tool introduction.

**Unblocks:** D14-002 task; reproducible CI builds; `pip-audit` scan (needs locked deps).

**Answer:** option 1: adopt uv and commit `uv.lock`. uv replaces pip, venv creation and version pinning everywhere it is coherent (Makefile, Dockerfile, CI, docs, README setup); CI uses `uv sync --frozen`. Use `uvx` for one-off tools (pip-audit, deptry) instead of adding them as dependencies. Note: uv is NOT already in the Makefile (the context above is wrong), so this introduces it. Approved: new-dependency (uv), CI config change.

---

## D-019: Drop Programme Rules 8 and 9

**Context:** D06-012 (P2) challenges Rules 8 and 9. Rule 9 ("net-negative phases") is redundant with the gated `check-loc-ratchet`. Rule 8 ("prefer deterministic over model") has no gate and is enforced only when an agent happens to read the CLAUDE.md list during a session — which DEC-249 explicitly identifies as not enforcement. The proposal is to drop both from the programme rules list.

**Options:**
1. Drop both Rule 8 and Rule 9 from CLAUDE.md. Rule 9's substance is already in `check-loc-ratchet`. Rule 8 becomes a code-review heuristic in PATTERNS.md.
2. Keep Rule 9 (belt-and-suspenders with the gate); drop only Rule 8 as unenforceable.
3. Keep both; add gates for each. Rule 8 gate: a linter pass that flags new non-async functions that contain literal calls to `LLMClient` without a `# justified:` comment.

**Recommended default:** Option 1. Nine programme rules is already the maximum this codebase can enforce credibly. Ungated rules that duplicate gated ones dilute the list. If Rule 8 is worth enforcing, gate it (Option 3) instead of relying on session state.

**Unblocks:** D06-012 task; CLAUDE.md accuracy; DEC-249 alignment.

**Answer:** option 1: drop Rules 8 and 9 from CLAUDE.md; Rule 8 becomes a PATTERNS.md review heuristic.

---

## D-020: Integration test isolation

**Context:** D07-b-006 (P2): All integration tests share the live Neo4j instance. Running `pytest -m integration` during a corpus generation pass (or eval run) may corrupt the eval snapshot. CLAUDE.md's memory notes this: "never run integration tests between a corpus freeze and its generation." The question is whether a separate test-only Neo4j is worth the operational cost.

**Options:**
1. Add a Docker Compose profile `test` that starts a separate Neo4j on port 7688; set `TEST_NEO4J_URI` env var; enforce in CI.
2. Keep shared Neo4j; add a pre-integration-test fixture that snapshots and restores the DB state (transaction rollback or full dump).
3. Keep the current arrangement; add a warning in the Makefile that `integration` tests must not run during eval generation.

**Recommended default:** Option 2 (transaction rollback fixture). It is cheaper than a second container and eliminates the data-corruption risk more precisely than a documentation warning.

**Unblocks:** D07-b-006 task; eval generation safety; CI integration test reliability.

**Answer:** option 2: transaction-rollback / snapshot-restore fixture for integration tests.

---

## D-021: HTTP vs WebSocket dual dialogue transport

**Context:** D09-011 (P2): Both `POST /v1/dialogue` and `WS /v1/ws/dialogue` call the same `DialogueHandler.handle()` function. Rule 7 says one path per concept. The question is whether the two transports are genuinely distinct (WS adds token streaming and proactive drain — different client protocol) or whether one should be deleted.

**Options:**
1. Keep both; write a DECISIONS.md entry ratifying transport duality: REST for studio backends (request/response), WS for in-game clients (streaming + proactive). Rule 7 does not apply to transport adapters.
2. Delete the REST endpoint; migrate all callers to WebSocket. One transport, one implementation.
3. Delete the WebSocket endpoint; add server-sent events (SSE) for streaming on the REST path.

**Recommended default:** Option 1. The two transports serve distinct integration patterns. A studio backend polling for completed turns uses REST; an in-game UI streaming tokens uses WS. Deleting either constrains studio integration options. Write the DECISIONS.md entry to ratify the split and satisfy Rule 7 review.

**Unblocks:** D09-011 task; DECISIONS.md accuracy; Rule 7 audit result.

**Answer:** keep a route only if a real consumer calls it: demo_game runtime code (including its seeders) or the dashboard (`server_ui/`), plus `/health`, `/readiness` and `/setup/*`. The dashboard uses the same routes as the game wherever it shows the same data (one route per concept, Rule 7): where a dashboard-only route duplicates data a game route already serves, repoint the dashboard and delete the duplicate. A dashboard-only route survives only for an operator function a game never performs, and it lives on the internal admin port (D-003). Delete every other route with its tests, and repoint quickstart, `make hello` and the e2e scenarios to the surviving routes, so tests exercise only what a real game or the operator dashboard uses. Both dialogue transports survive (the demo uses REST via `demo_game/dialogue.py` -> `client.py` and WebSocket via `dialogue_ws.py`); record the split in DECISIONS.md. Approved: public-interface (route removal).

---

## D-022: `judge_prompt` strings in case YAML

**Context:** D08-005 (P2): 43 eval case YAML files contain inline `judge_prompt` strings passed verbatim to the LLM judge. CLAUDE.md's prompt-placement rule states: "no prompt strings outside `prompts/`." The question is whether per-case judge criteria are prompts (must move to `prompts/eval/criteria/`) or fixture data (can stay in case YAML).

**Options:**
1. They are prompts: move all 43 `judge_prompt` strings to `prompts/eval/criteria/<case_id>.yaml`. Update the eval runner to load from that path. Update CLAUDE.md to note that per-case criteria live in `prompts/eval/criteria/`.
2. They are fixture data: add a DECISIONS.md entry exempting per-case evaluation criteria from the prompt-placement rule. The rule was designed for LLM runtime prompts, not eval fixtures.
3. Hybrid: `judge_prompt` in case YAML is allowed when it is 1–2 sentences; longer judge prompts must be externalised.

**Recommended default:** Option 2. The prompt-placement rule targets runtime prompts that are versioned and tracked for behaviour changes. Per-case eval criteria are test fixtures; moving them to `prompts/` creates a confusing mix of runtime and eval content. Add a DECISIONS.md exemption to ratify the distinction.

**Unblocks:** D08-005 task; `check-dead-surface` cleanliness; CLAUDE.md precision.

**Answer:** option 2: per-case judge criteria are fixture data; exempt them in DECISIONS.md.

---

## D-023: `dependency_singletons.py` and re-export `__init__` migration

**Context:** D04-src-api-002 and D03-src-api-005 (needs-care): The falsifier confirmed that `dependency_singletons.py` has 20+ live callers and cannot be deleted without a migration, and that `src/npc_engine/api/__init__.py` re-exports symbols used by 5+ callers outside the module. D03-src-api-004 was refuted. The question is the migration strategy: when and how to dissolve the indirection layers.

**Options:**
1. Keep both indefinitely; they are legitimate convenience re-export patterns.
2. Migrate `dependency_singletons` callers to import from the canonical module in one task; mark as a T-phase blocker.
3. Keep `__init__` re-exports (acceptable Python pattern); dissolve `dependency_singletons` by inlining FastAPI `Depends()` at each call site.

**Recommended default:** Option 3. `__init__` re-exports are idiomatic Python; they do not create hidden coupling the way `dependency_singletons` (a module-level mutable state bag) does. Prioritise dissolving `dependency_singletons` before any further API refactoring.

**Unblocks:** D04-src-api-002, D03-src-api-005 tasks; API layer refactoring safety.

**Answer:** option 3: keep `__init__` re-exports; dissolve `dependency_singletons` by inlining `Depends()`.

---

## D-024: Stale eval report deletion sequence

**Context:** D08-002 (needs-care, P2): 779 committed eval report JSON files and 14 `.bak` files add ~15,000 lines to the repo. The falsifier flags this as needs-care because `check-cited-reports` in `make check` currently passes by counting these files; deleting them before removing the gate would red the build. The correct sequence is: (1) delete `CODEBASE_REVIEW.md` or its cite list, (2) remove or update `check-cited-reports`, (3) delete the reports.

**Options:**
1. Execute the sequence in the next phase: D06-001 (delete `CODEBASE_REVIEW.md`) → D06-011 (remove `check-cited-reports` from `make check`) → D08-002 (delete eval reports). Block D08-002 on D06-001.
2. Remove `check-cited-reports` from `make check` immediately (D06-011 is a decision in D-019 scope); then delete reports.
3. Keep the reports indefinitely as historical record; accept the 15,000-line LOC overhead.

**Recommended default:** Option 1. The sequence is mandatory to avoid a red build; commit the ordering to the ROADMAP.

**Unblocks:** D08-002 task; `-15,000` LOC ratchet delta; `make check` time (currently 483 s).

**Answer:** option 1: D06-001 -> D06-011 -> D08-002, in that order. Approved: file-deletion.

---

## D-025: Move distortion YAML and quest template files out of `prompts/`

**Context:** D11-006 and D11-007 (needs-care): `prompts/distortion/distortion.yaml` is loaded via a hardcoded path in `prefix_loader.py:32`. `prompts/dialogue/quest_templates/` has hardcoded paths in `quest.py:138–139`. If these files are moved as part of the layout cleanup (D-001), those hardcoded paths must be updated simultaneously or the server will fail to start. The needs-care flag means these cannot be moved atomically in a large layout commit without updating the loaders.

**Options:**
1. Move the files and update the loaders in the same commit; treat as a single atomic task.
2. Replace hardcoded paths with `Settings.distortion_yaml_path` and `Settings.quest_template_dir`; then move files freely.
3. Leave both files in `prompts/`; do not move them in the layout cleanup.

**Recommended default:** Option 2. Config-driven paths are more robust and unblock future moves without code changes. The `Settings` additions are small and gated by `check-dead-surface`.

**Unblocks:** D11-006, D11-007 tasks; layout cleanup atomicity.

**Answer:** option 2: Settings-driven paths, then move the files freely.

---

## D-026: One short README per top-level folder

**Context:** Owner request during answer review: make navigation easier for humans and models. Per-folder docs that list files go stale quickly (the reason CLAUDE.md points to sources instead of copying them, DEC-249). `src/npc_engine/` packages already carry a mandatory `__init__.py` module docstring with a "Does NOT" line, which is the per-package doc.

**Options:**
1. One `README.md` per top-level folder (30 lines or fewer: purpose, what belongs and what does not, entry points, where to read more; never a file listing), none inside `src/npc_engine/` packages or test folders that mirror `src/`, plus a gate that every top-level folder has one under the line cap. Root CLAUDE.md names the convention.
2. A README in every folder and subfolder.
3. Nested `CLAUDE.md` files (auto-loaded by Claude Code, but read only by models).

**Recommended default:** Option 1, written after the D-001/D-002 moves so each README is written once.

**Unblocks:** layout-sprint README tasks; a new `check-folder-readmes` gate.

**Answer:** default (option 1)

---

## D-027: One tick-dedup path — `IdempotencyService`, not `TickLease` (S6b backlog)

**Context:** D10-graph-004 and D04-src-engines-006. `TickLeaseRepository` (`scheduler/tick_lease.py`, queries in `graph/scheduling/tick_lease_queries.py`) records claim/done/failed per (engine, tick) when `DISTRIBUTED_TICK_LEASE_ENABLED` is on, and never deletes its `:TickLease` nodes. T33.1 (DEC-339) will record the same (tick, engine) pair with `IdempotencyService`, which already has an atomic claim (`create_pending_if_absent`, `engines/idempotency/service.py:117`) and retention (`cleanup_expired`, `:192`). Two stores for one fact (rule 7). ISSUE-335, cited as the blocker, is actually closed (`ISSUES_RESOLVED.md:5463`). `TickLeaseRepositoryProtocol` (1 implementor, 1 caller) escapes `check-dip-threshold` only because the gate scans `engines/ports/` alone.

**Options:**
1. T33.1 uses `IdempotencyService`; delete `TickLeaseRepository`, its queries, protocol, constraint and the `DISTRIBUTED_TICK_LEASE_ENABLED` setting.
2. T33.1 reuses `TickLease` (always on), add retention, delete the protocol.
3. Finding as written: keep both, add `cleanup_old_leases`, delete the protocol.
4. Park.

**Recommended default:** Option 1. Retention and cross-worker claim come from the existing service; about −330 LOC.

**Unblocks:** T33.1 spec amendment; D10-graph-004 and D04-src-engines-006 closed by deletion; T37.8's D10-tick-006 item becomes moot.

**Answer:** option 1. Approved: file-deletion, public-interface (`TickScheduler(lease_repo=…)`, the setting).
**Agent note (not part of the answer):** proposed task guard — T33.1 first proves with a test that `IdempotencyService`'s pending timeout covers the lease TTL across two workers, and stops to re-ask if it cannot.

---

## D-028: Module docstring spec equals the gate; delegators exempt (S6b backlog)

**Context:** D03-src-api-007, D03-src-core-007 (and D03-src-core-008, obsolete as a rule challenge: the skill already allows one-line docstrings for simple functions, `SKILL.md:28`, and its Redis examples were deleted by T29.1). The npc-documentation skill prescribes Module/Layer/Purpose/Dependencies/Used by; files also carry Does NOT and Dependencies injected. `make check-docstrings` (`scripts/docstring_audit.py`) enforces only Layer + Purpose (+ Public surface for `__init__.py`). "Used by" rots (e.g. `engines/interaction/dispatch.py:12` names a caller that no longer exists). `config.py` holds 10 "Delegate to check_X" docstrings.

**Options:**
1. Module docstring = Layer, Purpose, optional Does NOT (`__init__.py` keeps Public surface); drop Module, Dependencies, Dependencies injected, Used by. One-call delegating functions are exempt from docstrings. One scripted sweep task strips the dropped fields.
2. Same rule, no sweep (trim on touch).
3. Delegator exemption only.
4. Keep the rule.

**Recommended default:** Option 1.

**Unblocks:** CLAUDE.md "Documentation" lines and the npc-documentation skill; one sweep task (net-negative LOC); D03-src-api-007, D03-src-core-007, D03-src-core-008 closed.

**Answer:** option 1: gate is the spec, plus one sweep task. Approved: CLAUDE.md rule change (Documentation), skill edit.

---

## D-029: Delete the unused synchronous trade-dispatch path (S6b backlog)

**Context:** D04-src-engines-003 (mutable `_trade_handler` global + `set_trade_handler`) and D04-src-engines-004 (`trade_handler_sync.py` mixes protocol, stub and real handler). Re-check on 2026-11-26: `dispatch_interaction` (`engines/interaction/dispatch.py:73`) has no production caller — only tests and the package `__init__` re-export; no route handles trades. `get_sync_trade_handler` (`api/dependencies.py:70`) and `main.py:120` both wire a handler nobody calls.

**Options:**
1. Delete `dispatch.py`, `trade_handler_sync.py`, `get_sync_trade_handler`, the `main.py` wiring, the `__init__` re-export and their tests (rule 2).
2. `DispatchService` refactor (finding 003).
3. Split the file only (finding 004).
4. Park.

**Recommended default:** Option 1 (about −250 LOC).

**Unblocks:** both findings closed by deletion; sequence against T32.5b (both edit `api/dependencies*.py`).

**Answer:** option 1. Approved: file-deletion, public-interface (`dispatch_interaction`, `set_trade_handler`, `get_sync_trade_handler`).

---

## D-030: Fold `mutation/` into `graph/relations/` (S6b backlog)

**Context:** D04-src-graph-001. `mutation/` (`delta_log_manager.py`, `modifier_bounds_validator.py`) has one non-test importer, `graph/relations/relation_delta_writer.py:23-24`. The finding cites rule 4, which is about Protocols; the real grounds are rules 2/7 and layer-list length. CLAUDE.md also says `services/` holds "mutation bounds", but `services/` holds only the two moderation modules.

**Options:**
1. Move both files to `graph/relations/`, delete `mutation/`, update the CLAUDE.md layer list, `scripts/check_layers.py`, `scripts/docstring_audit.py`; fix the stale `services/` line.
2. Keep `mutation/`; fix only the `services/` line.
3. Park.

**Recommended default:** Option 1.

**Unblocks:** one task; CLAUDE.md layer list one entry shorter; one fewer folder README for T31.6a.

**Answer:** option 1. Approved: file moves/deletion of `mutation/`, CLAUDE.md layer-list change, edits to `check_layers.py` and `docstring_audit.py`.

---

## D-031: Split `quest_generation_repository.py`? (S6b backlog)

**Context:** D03-src-graph-003. The file (216 lines) holds `Neo4jQuestGenerationRepository`, `Neo4jEventTriggerRepository`, `Neo4jNeedTriggerRepository` — all one SRP category (adapter), so CLAUDE.md's "one module, one category" is not broken. Two importers outside the module (`api/dependencies_engines/quest.py`, `graph/emotion/mood_queries.py`). LOC-neutral.

**Options:** 1. Reject (close the finding). 2. Approve the three-file split. 3. Park.

**Recommended default:** Option 1.

**Unblocks:** nothing; the finding closes.

**Answer:** option 1: reject; no task.

---

## D-032: Disperse `graph/graph_reader.py`? (S6b backlog)

**Context:** D03-src-graph-009. Eight readers (269 lines), all one category (reader); domain folders `graph/character/`, `location/`, `event/` exist. About seven importer files plus test monkeypatches through `context_graph_readers`. LOC-neutral; the gain would be discoverability only.

**Options:** 1. Reject. 2. Approve the dispersal. 3. Park until T31.6a's `graph/` README.

**Recommended default:** Option 1.

**Unblocks:** nothing; the finding closes.

**Answer:** option 1: reject; no task.

---

## D-033: Merge the two moderation modules (S6b backlog)

**Context:** D04-src-engines-010. `services/input_moderation.py` (89) and `services/output_moderation.py` (68) share the regex-compilation pattern, and output already imports `BLOCKLISTS` from input. Importers: `api/dependencies.py`, `engines/dialogue/dialogue_handler.py`, about ten tests.

**Options:** 1. Approve the merge into `services/moderation.py` (about −15 LOC). 2. Reject. 3. Park.

**Recommended default:** Option 1.

**Unblocks:** one task.

**Answer:** option 1. Approved: public-interface (import paths of `InputModerationService`, `OutputModerationService`, their builders and `BLOCKLISTS`), file-deletion of the two old modules.

---

## D-034: `evals/calibration.py` over 800 lines — delete the pre-label axis (S6b backlog)

**Context:** D03-evals-001, D04-evals-002. The stated blocker (T17.1) is done (ROADMAP T17.1 `[x]`). The file is 874 lines (R001 baseline 875). About 180 lines are the pre-label secondary axis (`pre_label_confusion_counts`, `pre_label_kappa`, `pre_label_kappa_interval`, `_secondary_axis_rows`, `_pre_label_stats`, `_print_secondary_matrix`), read only by `calibration.py` and its tests; `check_judge_agreement.py`, `dashboard/headline.py`, `battery_trust.py`, `trend_row_builder.py` use only the headline kappa and bootstrap.

**Options:**
1. Delete the pre-label secondary axis, reading D-009's "prelabel machinery" as covering it; remove the R001 entry.
2. Split bootstrap internals into `evals/bootstrap.py` (finding as written).
3. Park until O6.
4. Keep; R001 permanently.

**Recommended default:** Option 1.

**Unblocks:** one task; R001 entry for `calibration.py` removed from `scripts/evals_baseline.txt`; about −180 LOC.

**Answer:** option 1: delete the pre-label secondary axis (D-009 covers it). Approved: deletion of those functions and their tests.

---

## D-035: Cold-path context reads run concurrently (S6b backlog)

**Context:** D15-001, D15-009 (and D15-006, see D-039). On a context-cache miss, `retrieval/context/context_graph_readers.py` awaits about 20 graph readers one after another on one session (base reads `:93-98`, profile `:146-159`, beliefs/goals `:160-166`, player reads). Latency was never measured. A combined Cypher query would duplicate 10 readers that have callers outside `retrieval/context/` (e.g. `get_world_state` has 12), breaching rule 7; 7 readers are context-only.

**Options:**
1. Combined Cypher queries (findings as written), with sub-variants: shared Cypher fragments; combine only the 7 context-only readers; full combine with a waiver.
2. Run the independent reads concurrently — bounded `gather`, one session per read — keeping every reader as is.
3. Measure a live cold turn first, then pick 1 or 2.
4. Park.

**Recommended default:** Option 3 (then likely 2).

**Unblocks:** one task; D15-001 and D15-009 closed.

**Answer:** option 2: run the reads in parallel, each reader unchanged (no second query path). Measurement is not a precondition: any latency saved is budget the LLM prompt path needs. Approved: none needed beyond the task (no public-interface change).

---

## D-036: CI stale target count and dependency cache fold into O11 (S6b backlog)

**Context:** D06-013 (`.github/workflows/ci.yml:33` says "Full gate (19 targets)"; `check:` has 27, and the count rots) and D13-006 (six `setup-python` steps, no cache). O11 (DEC-345) already replaces `pip install` with `uv sync --frozen` after T33.3.

**Options:** 1. Fold both into O11: `astral-sh/setup-uv` with `enable-cache: true`; rename the step "Full gate (`make check`)" with no count. 2. Pip cache and comment fix now, redo for uv later. 3. Park.

**Recommended default:** Option 1.

**Unblocks:** O11 text amendment; no loop task (CI is owner work).

**Answer:** option 1: fold both into O11.

---

## D-037: Keep the Dockerfile HEALTHCHECK, delete the compose duplicate (S6b backlog)

**Context:** D13-009. The same `/health` probe is at `Dockerfile:37` and in the `app` service healthcheck of `docker-compose.yml`. `tests/.../test_container_hardening.py` pins the Dockerfile one as hardening. Compose inherits the image's HEALTHCHECK when it defines none.

**Options:** 1. Keep the Dockerfile copy; delete the compose `app` healthcheck. 2. Finding as written: delete the Dockerfile copy and its test. 3. Keep both.

**Recommended default:** Option 1.

**Unblocks:** one small task (the neo4j service healthcheck stays).

**Answer:** option 1.

---

## D-038: Pin exact patch image tags (S6b backlog)

**Context:** D14-004. `docker-compose.yml:36` uses `neo4j:5`, `Dockerfile:1` uses `python:3.14-slim`. The finding's proposed `neo4j:5.28.2` is the Python driver's version, not a server image tag; real tags were not looked up during the walkthrough.

**Options:** 1. Pin exact patch tags, chosen from Docker Hub by the task at implementation time, with a one-line bump procedure in `docs/`. 2. Pin the minor line only. 3. Keep floating.

**Recommended default:** Option 1.

**Unblocks:** one small task.

**Answer:** option 1.

---

## D-039: Push the need filter into the shared reader (S6b backlog)

**Context:** D15-006. `_fetch_top_unmet_need` (`retrieval/context/context_graph_readers.py:61-91`) loads every need through `get_needs_for_character` and keeps one in Python. The reader has two other callers (`graph/repositories/planning_repository.py`, `graph/repositories/quest_generation_repository.py`). D-035's concurrency does not address it.

**Options:** 1. Optional `below` / `limit` parameters on `get_needs_for_character`; the context path asks for one row; other callers unchanged (one reader, rule 7 kept). 2. Leave it.

**Recommended default:** Option 1.

**Unblocks:** folds into the D-035 task; D15-006 closed.

**Answer:** option 1.

---

## D-040: Keep the scorer trust policy; archive the next-generation case-set record (S6b backlog)

**Context:** D08-007. The finding's premise (the judged layer cannot be published) no longer holds: D-009 repairs it. `docs/SCORER_TRUST_POLICY.md` is cited by 28 files (O7, `DECISIONS.md`, `evals/scorer_trust_policy.py`'s policy). `docs/EVAL_NEXT_GENERATION_CASE_SET.md` is the decision record for a run that did happen (`evals/generations/k3_61b01dad_negadv`, 2026-09-04, per its own addendum) although its header still says "unrun"; its only code-adjacent reader is `evals/calibration/case_strata.yaml`, which O14 deletes by hand.

**Options:** 1. Keep the policy doc; archive the case-set record after O14 and fix its header. 2. Keep the policy; delete the record. 3. Finding as written (merge + delete). 4. Keep both.

**Recommended default:** Option 1.

**Unblocks:** one small docs task, after O14.

**Answer:** option 1. Approved: file move (archive) of `docs/EVAL_NEXT_GENERATION_CASE_SET.md`.

---

## D-041: Do not split `evals/cases/` (S6b backlog)

**Context:** D05-011. 108 flat files already prefixed `case_pos_` / `case_neg_` / `case_adv_`. `case_set_version` hashes each file's relative path (`evals/_run_config_hashing.py:96`), so a move orphans every past run's comparability; `evals/runner.py:60` globs non-recursively and would load no cases after a split.

**Options:** 1. Reject. 2. Split, switch to `rglob`, hash basenames. 3. Split and accept orphaning.

**Recommended default:** Option 1.

**Unblocks:** nothing; the finding closes.

**Answer:** option 1: reject; no task.

---

## D-042: Keep the chapter LLM call; check whether chapters have a consumer (S6b backlog)

**Context:** D11-003. The finding says `label_chapter_by_rules` fully covers the LLM; it does not — it reads only `events[0]`'s type and returns one of six fixed titles. Rule 8 is a heuristic now (DEC-346), and DEC-340 kept the comparable quest LLM call. No consumer of chapter titles was found in `demo_game/`, `server_ui/` or the API routes; graph RAG traverses `PART_OF_CHAPTER` edges, unverified whether a title reaches a prompt.

**Options:** 1. Keep the LLM call and log an ISSUE to find any consumer of chapter output; if none, the chapter engine is a rule-2 deletion candidate. 2. Delete the LLM path. 3. Keep, no follow-up.

**Recommended default:** Option 1.

**Unblocks:** one ISSUE entry (not a task); D11-003 rejected.

**Answer:** option 1.
