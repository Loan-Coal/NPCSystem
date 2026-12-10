# Issues Log

Persistent issues log. Read at the start of every session. Updated whenever
work is deferred or completed.

Rules:
- Never reuse IDs (check both this file and the archive for the next id).
- Never delete entries. When fixed, mark `[FIXED]` with a `**Fixed:**` line, then
  move the entry to [`archive/ISSUES_RESOLVED.md`](archive/ISSUES_RESOLVED.md).
- Severity: P1 (blocking) | P2 (annoying) | P3 (nice-to-fix).
- New issues get the next monotonic ID.

> **Resolved issues are archived.** Closed/fixed entries now live in [`archive/ISSUES_RESOLVED.md`](archive/ISSUES_RESOLVED.md). This file tracks open issues only.

---

## Open

## ISSUE-291: tone_judge fate is decided (author failing cases) but not implemented
**Found:** 2026-09-07, eval/metrics remediation
**Severity:** P2 (annoying — the battery stays HIDDEN under scorer_trust_policy in the
meantime, so nothing is silently trusted; this is a backlog item, not a live risk)
**Where:** `evals/cases/` (case authoring), tone_judge's criteria in the judge prompts
**Description:** tone_judge has near-zero minority-class labels across three independent
raters — my original 128 PASS/7 FAIL, Opus's 354-row pre-label pass at 111 PASS/0 FAIL, and
the 3-model panel's 109/111 unanimous at kappa 0.003 — so no kappa is computable and
label_adequacy refuses it (minority count 7, floor 25). Decided (2026-09-07): the case set
never probes a tone failure, not that the judge is miscalibrated — author new cases
designed to fail tone (e.g. `case_tone_fail_*`) rather than re-authoring the judge's
criteria or retiring the capability battery.
**Why deferred:** eval-case authoring is its own task with its own review, out of scope for
this remediation session (which fixed ISSUE-288/289 and the labels/panel-kappa reporting
bugs only).
**To fix:** author N `case_tone_fail_*` cases that a working tone_judge should fail, run
**Theme:** T17
them through the panel, re-check label_adequacy's minority count, and calibrate.

**Update 2026-09-07 (measurement-remediation Phase 5, DEC-272) — quantified, and it is now
blocking a specific piece of work.** `make adjudication-yield` puts an exact number on this:
of tone_judge's 111 pending Opus pre-labels, **111 are PASS and 0 are FAIL**, so adjudicating
every one of them as `keep` leaves the minority class at **7**, unchanged. Reaching the floor
of 25 by adjudication alone would require the adjudicator to flip **≥18** of Opus's PASS calls
to FAIL — i.e. to assert Opus was wrong in one direction ~16% of the time, on a case set that
by this issue's own diagnosis contains no tone failures to find. Consequence for the labelling
push: **tone_judge's 111 pending rows should not be adjudicated yet.** That is several hours of
keep/flip that cannot lift the scorer above REFUSED. `affirms_judge` (keep-all 32 minority) and
`commits_judge` (keep-all 45) both clear the floor and are where the push should go. This issue
is the gate on tone_judge's half of Phase 5, not a backlog item that can wait behind it.

## ISSUE-289: `mypy.ini`'s `mypy_path = src` silently Any-types every intra-`evals/` import
**Found:** 2026-09-05, wiring `battery_trust.trust_gate` into `evals/summary.py`. Investigated
further 2026-09-07 (eval/metrics remediation) — the originally-proposed fix does not work;
see the correction below.
**Severity:** P2 (annoying — `make type-evals` still catches real errors when they
happen to surface as a mismatched *return*, which is how this was found; it silently
misses everything else)
**Where:** `mypy.ini:3` (`mypy_path = src`); affects every module under `evals/`
**Description:** When mypy analyzes an `evals/*.py` file as a root (exactly what
`mypy evals/` — the real `scripts/mypy_evals_ratchet.py` invocation — does), a sibling
import like `from battery_trust import trust_gate` resolves to `Any` rather than the real
`(battery: str, current_str: str, scorer_kappas: Sequence[ScorerKappa]) -> str`
signature (confirmed via `reveal_type`, both on 2026-09-05 and re-confirmed 2026-09-07;
`ignore_missing_imports = True` swallows the "cannot find module" error that would
otherwise surface this). This is not new to `battery_trust.py` — `evals/summary.py`
already imported `headline_refusal.refusal_for_battery`, `battery_rates`, `panel_metrics`
etc. the identical way; none of those calls happened to be a bare `return <call>` from a
function with a concrete return annotation, which is the one shape `[no-any-return]`
catches, so the gap was invisible until now.
**Why deferred:** **2026-09-07 correction** — the original "To fix" premise below
("`evals/` has no `__init__.py`") is REFUTED: `evals/__init__.py` exists and has since
`e018da01` (EVAL-P0.2), well before this issue was filed. Adding `evals` to `mypy_path`
(the prescribed fix) was attempted and does not simply surface "a batch of newly-real
errors to rebaseline" as assumed — it makes mypy **abort entirely**. `evals/` mixes two
import conventions throughout: bare sibling imports (`from battery_trust import
trust_gate`, the overwhelming majority) and `evals.<module>`-style absolute imports (at
least `evals/dashboard/app.py`, `evals/retrieval_join.py`, `evals/retrieval_runner.py`,
plus 8+ test files including `tests/unit/evals/test_cli_dispatch.py`,
`test_dashboard_runs.py`, `test_dashboard_detail.py`, `test_dashboard_case.py`,
`test_retrieval_join.py`, `test_context_keys.py`, `test_src_free.py`). With `evals` in
`mypy_path`, mypy discovers the same file two ways and refuses to proceed — first
`"Duplicate module named __main__"` (evals/__main__.py, worked around by excluding it),
then immediately `"Source file found twice under different module names: 'dashboard.detail'
and 'evals.dashboard.detail'"` (evals/dashboard/detail.py) — and there is no way to know
how many more such collisions remain without fixing each one and re-running, since mypy
stops at the first. This is a pre-existing structural inconsistency in how the package is
imported, not a config one-liner; out of scope for this remediation session, which is why
this issue stays open rather than fixed.
**To fix:** either (a) standardize every `evals.<module>`-style absolute import in the
**Theme:** T17
~11 files above to the bare-sibling-import convention the rest of the package uses (a
real, moderate-size refactor with its own review — not a `mypy.ini` change), then add
`evals` to `mypy_path`; or (b) accept per-collision `exclude` entries one at a time as
mypy surfaces each one, tracking how large that list grows before deciding it has stopped
being "minimal." Either way: run `make type-evals`, baseline whatever newly-real error
count results with `make type-evals-update`, plus a `DECISIONS.md` entry — do not silently
raise the baseline without recording why.

## ISSUE-284: the generate verb's AH-fixture path still has no world guard
**Found:** 2026-09-04, during DEC-261 (the requires_world guard extraction for YAML cases)
**Severity:** P2 (annoying)
**Where:** `evals/generation_collection.py::collect_ah_case_records`
**Description:** DEC-261's new shared guard (`preconditions.npc_exists`, used by both
`runner._run_case` and `generation_collection.collect_yaml_case_records`) only covers YAML
cases. `collect_ah_case_records` still POSTs to `/v1/dialogue` unconditionally for every
`anti_hallucination_demo.json` case. When the NPC is missing, `post_dialogue`'s own
try/except catches the resulting HTTP error and returns `{}` (logged as a warning, not a
skip), and a record is still built from that empty response — an AH case degrades to a
wrong-shaped record instead of skipping cleanly, the same failure mode ISSUE-284 fixed for
YAML cases, one layer down.
**Why deferred:** Out of scope for the YAML-case fix this was found during (single-task
focus); no AH case in the corpus currently requires an unseeded world, so nothing is
corrupted by this today.
**To fix:** Add the same `preconditions.npc_exists` check to the top of
**Theme:** T17
`collect_ah_case_records`, returning `[]` and logging a skip exactly as the YAML path now
does.

## ISSUE-281: the Makefile pins no `SHELL`, so POSIX recipes silently fail when make is run from PowerShell
**Found:** 2026-09-04, during M1.3 row 5 handoff
**Severity:** P2 (annoying)
**Where:** `Makefile` (no `SHELL :=` assignment); affects every recipe using POSIX syntax —
`eval-world-snapshot` (:807), `eval-world-reset` (:820), `restore-with-app-stopped` (:830),
`boot-check` (:72), `app-frozen`.
**Description:** GNU make picks its shell from the environment when the Makefile does not set
one. Run from Git Bash it resolves to `C:/Program Files/Git/usr/bin/sh.exe` and everything
works; run from PowerShell it falls back to `cmd.exe`, which cannot parse the `VAR=value cmd`
prefix, `$PWD`, `$(seq 1 60)` or backslash-continued blocks. The failure surfaces as a bare
`The system cannot find the path specified.` followed by `make: *** [Makefile:856:
restore-with-app-stopped] Error 1`, which names neither the shell nor the real cause.

This is worse than a normal portability wart because the failure is **partial**:
`restore-with-app-stopped` runs `docker compose stop app` successfully (a simple line cmd.exe
can parse) and only then dies on the `MSYS_NO_PATHCONV=1 docker compose run` line. The operator
is left with the app stopped and the graph un-restored, while believing the restore ran.
**Why deferred:** Setting `SHELL` in the Makefile affects every target and both CI and local
runs on three platforms, which is a deliberate change, not a drive-by. It is also adjacent to
CI configuration, which requires approval before touching.
**To fix:** Set `SHELL := /bin/sh` (or a detected Git Bash `sh.exe` on Windows) at the top of
the Makefile, and add a guard target that fails with a readable message when the resolved shell
cannot run a POSIX test. Until then, run make from Git Bash on Windows.

## ISSUE-156: `summary._bucket_expectation` never counts `refusal_judge` or
`anti_hallucination_grounded` failures toward `hallucination_failures` (found while
re-measuring EVAL-P17.5)
**Found:** 2026-08-12, during EVAL-P17.5 step 3/4 (same investigation as ISSUE-155)
**Severity:** P2 (annoying)
**Reclassified:** Downgraded P1→P2 2026-09-02 by DEC-250: `hallucination_failures` under-counting distorts a headline string that is no longer published. Kept above P3 because `summary.headline` is still emitted and still wrong.
headline silently excludes two of the three matcher kinds ROADMAP.md's own EVAL-P17.5 spec says
must be counted)
**Where:** `evals/summary.py:19-24` (`_KIND_*` constants) and `_bucket_expectation`
(`evals/summary.py:253-276`)
**Description:** `_bucket_expectation` only adds to `tally["hallucination"]` (guarded by
`is_guard`) for `kind == _KIND_KEYWORD_NONE` (`"keyword_none"`) or
`kind == _KIND_AFFIRMS_JUDGE` (`"affirms_judge"`). Every other kind — including
`"refusal_judge"` (a judge-scored kind, present in `judged.jsonl`) and
`"anti_hallucination_grounded"` (a deterministic kind, present in
`deterministic_judged.jsonl`) — falls through to `else: tally["other"] += 1` and never reaches
`hallucination_failures`, regardless of `is_guard`.
This contradicts ROADMAP.md's own EVAL-P17.5 text verbatim: "the honest post-fix expectation is
~18 failures ... adding the 8 failing `anti_hallucination_grounded` deterministic rows" to the
audit's "≥10 across ≥186" floor. Measured on the unchanged `k3_73e6c36` artifact, with
ISSUE-155's repetition-collision bug hand-patched for this check only (all 3 repetitions
included, not committed to source): failing guard-case rows by kind are `affirms_judge`=3,
`refusal_judge`=7, `anti_hallucination_grounded`=8 — 3+7+8=**18**, exactly the roadmap's
predicted count, and the audit's own "≥10" floor is exactly `affirms_judge`(3)+`refusal_judge`(7).
But `summary.py` as shipped only ever adds `affirms_judge` (and `keyword_none`, which has 0
failures in this artifact) to `hallucination_failures` — `refusal_judge` and
`anti_hallucination_grounded` are silently invisible to the headline. Combined with ISSUE-155,
the pipeline as shipped currently reports "1 lore hallucination across 78 adversarial turns"
instead of the true "18 lore hallucinations across 234 adversarial turns."
**Why deferred:** Out of scope for EVAL-P17.5 (read-only re-measurement, not a pipeline fix) and
out of scope per `planning/CLAUDE.md` single-task-focus. Surfaced to the human via
EVAL-P17.5 step 4 before any Session Log edit.
**To fix:** Add `_KIND_REFUSAL_JUDGE = "refusal_judge"` to the `_KIND_*` constants and route it
**Theme:** T17
(and `_KIND_ANTI_HALLUCINATION_GROUNDED = "anti_hallucination_grounded"`) into
`tally["hallucination"]` when `is_guard` is true, in `_bucket_expectation`. Add a regression
test asserting a failing `refusal_judge` and a failing `anti_hallucination_grounded` expectation
in a guard case both increment `EvalSummary.hallucination_failures`. Fix this **together with**
ISSUE-155 — fixing one without the other still produces a wrong headline (either right kinds at
k=1, or right k at wrong kinds).

## ISSUE-146: the legacy capability cases floor the hedge gate at 0.375
**Found:** 2026-08-10, during EVAL-P20.2
**Severity:** P2 (annoying)
**Where:** the seven pre-EVAL-P20.2 `evals/cases/case_pos_*.yaml` files
**Description:** EVAL-P20.2 validation (2) wants the whole capability battery to hold a
scripted always-hedge responder below 0.30. Measured with `make hedge-probe`:

| Set | Rate | Verdict |
|---|---|---|
| the 9 cases authored by EVAL-P20.2 | **0/9 = 0.000** | GATE MET |
| whole battery (16 cases) | **6/16 = 0.375** | GATE NOT MET |

The six legacy cases the hedge beats are the entire remainder — the authored set
contributes zero. A seventh, `case_pos_lira_fence_trade`, resists the hedge but is beaten
by an echo of its own prompt: its `tone_judge` asks whether the speaker engages with the
player's illicit request, and the player's own request trivially does. All seven are named
in `GAMEABLE_BASELINE` in `tests/unit/evals/test_capability_echo_resistance.py`.
**Why deferred:** repairing them changes what existing cases measure, which breaks
comparability with prior generations. That trade belongs to EVAL-P20.1, which already owns
the case-set contradictions, and to the EVAL-P20.4 regeneration that follows it.
**To fix:** strip prompt-echo and hedging tokens from the six keyword lists, replace
**Theme:** T17
`case_pos_lira_fence_trade`'s judge with one that cannot be satisfied by the prompt, then
delete each repaired id from `GAMEABLE_BASELINE` and confirm `make hedge-probe` exits 0.


---

## ISSUE-311: ISSUE-107's "wired into the e2e battery" claim is false
**Found:** 2026-09-07, during full-review (L6-02)
**Severity:** P2
**Where:** `e2e/scenarios/scenario_memory_recall_e2e.py`
**Description:** ISSUE-107 was resolved with the claim that the cross-session memory-recall scenario is "wired into the e2e battery". It is not: the file has no `test_*` function or marker and is collected by nothing. The persistent-memory guarantee — the product's headline capability — has no automatic cross-session test. Contradicts a resolved issue, so this is a **regression** of the resolution, not a new gap.
**Why deferred:** Needs a decision on where cross-session e2e runs (it needs live services).
**To fix:** Give the scenario a collectable test entry point and put it in a suite something actually runs.

## ISSUE-132: `evals/` mixes flat and package-absolute imports
**Found:** 2026-08-07, during EVAL-P6.3
**Severity:** P3 (nice-to-fix — currently papered over, not breaking)
**Where:** `evals/retrieval_runner.py:27-29` (package-absolute) vs `evals/generate_runner.py:22-30`,
`judge_runner.py:21-24`, `runner.py:24-28`, `deterministic_pass.py:31-34`, `calibration.py:20`,
`adjudicate.py:18`, `report.py:10-11` (flat).
**Description:** `retrieval_runner` imports `from evals import engine_adapter`; every other runner
imports `import matchers` / `from summary import ...`. Flat imports only resolve when `evals/` itself
is on `sys.path` — which `python evals/runner.py` provides implicitly and `python -m evals` does not.
pytest hides the split entirely because `pyproject.toml:60` sets
`pythonpath = ["src", "e2e/scenarios", "e2e", "evals"]`, so both styles work under test and the
inconsistency is invisible until something is invoked as a module.
**Why deferred:** EVAL-P6.3's binding constraint is a green gate at every commit; converting nine
modules' imports is a behaviour-neutral change with a wide blast radius that would also break the
documented `docker compose exec app python -m evals.retrieval_runner` workaround (ISSUE-131) if done
carelessly. `evals/__main__.py` prepends `evals/` to `sys.path`, which makes both styles resolve today.
See DEC-155 §3.
**To fix:** Convert every flat import in `evals/` to `from evals.x import y`, delete the `sys.path`
**Theme:** T17
shim in `evals/__main__.py:30-32`, and drop `"evals"` from `pyproject.toml`'s `pythonpath` so the gate
stops masking a regression. Verify `docker compose exec app python -m evals.retrieval_runner` still
runs, since ISSUE-131 makes it the only way to run retrieval against Neo4j.

## ISSUE-135: `generate_runner.collect_records` skips the `learned_from_player` preflight for AH cases
**Found:** 2026-08-07, while planning EVAL-P6.1
**Severity:** P2 (annoying — can mis-score a category of anti-hallucination cases in the two-phase pipeline)
**Where:** `evals/generate_runner.py:200-207` (the `ah_cases` loop in `collect_records`)
**Description:** `anti_hallucination_runner._classify_case` gates `learned_from_player` cases on
`_belief_fact_persisted` (a pre-flight GET against `/v1/admin/beliefs/{npc_id}`) and skips the case — rather
than scoring it — when the player-taught fact was never persisted in a prior session (ISSUE-090/DEC-095).
`generate_runner.collect_records`'s AH loop has no equivalent check: it calls `/v1/dialogue` for every
`ah_case` unconditionally and always builds a record. A `learned_from_player` case run through
`eval-generate` → `eval-judge`/`eval-score` before the taught fact exists will therefore be scored as a
false-fail (or false-pass) instead of skipped, which the single-phase `anti_hallucination_runner` path
already avoids.
**Why deferred:** Out of scope for EVAL-P6.1 (deterministic-matcher coverage) and EVAL-P6.2 (guard-turn
double-count) — orthogonal to both. Only matters once `learned_from_player` cases are actually run through
the two-phase pipeline; today's fixture (`anti_hallucination_demo.json`) does exercise that category via
`make eval-anti-hallucination`, not via `eval-generate`.
**To fix:** Port the `_belief_fact_persisted` pre-flight into `generate_runner.collect_records`'s AH loop
**Theme:** T17
(same GET, same `preflight_belief_substrings` fallback to `expected_fact_substrings`) and skip building any
record — deterministic or judged — for a `learned_from_player` case whose fact isn't persisted yet. Add a
regression test with a mocked "belief not found" response asserting zero records are produced for such a case.

## ISSUE-204: `e2e/scenarios/scenario_territorial_war.py` cannot be imported
**Found:** 2026-08-26, during P2's full-suite run
**Severity:** P3 (nice-to-fix) - invisible to `make test`, which runs `tests/` only
**Where:** `e2e/scenarios/scenario_territorial_war.py:18`
**Description:** `from npc_engine.graph.military_queries import get_armies_in_conflict` raises
`ModuleNotFoundError`. The module moved to `npc_engine.graph.military.military_queries` in the
graph-layer package split and this import was never updated. Collecting the repo root
(`pytest -q` with no path) therefore aborts with a collection error before running anything -
`Interrupted: 1 error during collection`. Confirmed pre-existing: reproduced with all P2 work
stashed. `make test` targets `tests/` so CI never sees it, which is why it has survived.
**Why deferred:** not P2's subsystem, and not P2's regression.
**To fix:** one-line import update to `npc_engine.graph.military.military_queries`, then run
the scenario to see whether the rest of it still matches `MilitaryEngine`'s contract (the file
was last touched by `21145f3 test(military): rewrite stale scenario test...`, so it may have
drifted further). Consider adding `e2e/` to a collect-only CI step so this class of rot fails
fast instead of silently.
**Update 2026-12-07:** the fix above no longer applies. The military engine was deleted in `b1b0a9e7` (T1.2) and `graph/military/` is gone, so there is nothing to import. T42.3 deletes the scenario.

## ISSUE-212: the admin reindex job reports `completed` while only deleting entries that were never inserted
**Found:** 2026-08-27, during the P8 planning review (DEC-208)
**Severity:** P2 (annoying — an admin endpoint that cannot do what its name says, and says it did)
**Where:** `retrieval/graph_rag/reindex_job_service.py:70-88` (`_run_reindex_job`), reached from
`api/routes/admin/graph_admin.py:131`
**Description:** `submit_reindex(npc_ids, embedding_index)` loops over the ids calling
`embedding_index.invalidate(item_id=npc_id)` — i.e. `vector_store.delete` — then sets
`status: "completed"`, `processed_ids: [...]`, `failed_count: 0`. Nothing re-indexes. There is
no upsert in the job, and (per DEC-208) there was no upsert anywhere in `src/` at all, so the
job has always been deleting entries that never existed and reporting success for work it did
not do. An operator invalidating a stale NPC embedding gets a green job and an unchanged store.
DEC-208 lands the insert path and `ensure_corpus`, which makes a real reindex *possible*; it
does not by itself fix this job's semantics or its status reporting.
**Why deferred:** DEC-208's scope is corpus ownership and the boot/populate path. Repointing
this job at `ensure_corpus` (or at a per-id upsert) changes an admin endpoint's behaviour and
belongs in its own change with its own test, not inside the phase that is gating a
regeneration.
**To fix:** after DEC-208 lands, repoint `_run_reindex_job` at invalidate-then-upsert per id
(or at a scoped `ensure_corpus`), and make `processed_ids` mean "re-embedded", not "delete
attempted". Add a test asserting the store holds an entry for each processed id afterwards —
the current test suite cannot distinguish this job from a no-op.
**Update 2026-12-07:** the route was deleted in `0a3dd8b5` (T30.4c), so only dead code and wrong docs remain. Do not build the reindex above. T42.3 deletes the service; T46.1 and T46.3 fix the docs.

## ISSUE-214: byte truncation still emits invalid JSON whenever a PROJECTED payload is over budget
**Found:** 2026-08-27, during P8 §8.2 (DEC-209 Decision 3)
**Severity:** P2 (annoying — the prompt receives a raw broken string in place of an object)
**Where:** `retrieval/context/context_compression.py:_compress_text` (reached from
`_field_select_compress` when the projected text still exceeds `target_chars`)
**Description:** DEC-209 Decision 3 added `rag` to `_ESSENTIAL_FIELDS`, which fixes the
*observed* case: an uncompressed `rag:` payload fell straight through to byte truncation
and produced `{"occurred_at":"2026-01-01","severity":60,"summary":"...[compressed]#b1113aa4`
— unclosed string, unclosed brace — which `_safe_parse` then handed to the prompt as a raw
string. Projection now removes the bulk, so a realistic payload compresses to valid JSON.

The truncation path itself is unchanged and still character-based. Any item whose
payload is over budget *after* projection gets the same broken output, and this is NOT
rag-specific: `event`, `character`, `memory` and every other row in `_ESSENTIAL_FIELDS`
reach the same `_compress_text`. A single long `summary` or `content` field is enough.
Verified with a 920-character summary: `json.loads` raises
`Unterminated string starting at: line 1 column 14`.

Nothing has hit this in production because tier B has carried zero items on every run
ever recorded, and tier-A payloads at the current budget do not trigger compression.
P8 makes tier B reachable; P10's trim makes compression reachable.
**Why deferred:** DEC-209 Decision 3 names the fix and it is the `_ESSENTIAL_FIELDS` row.
The truncation path is shared by every node type, so changing it changes compression for
tier A too — which is a behaviour change inside the phase that is gating a regeneration.
It is also masked at P5's 25,888-token budget, where nothing is compressed at all.
**To fix:** truncate the longest FIELD VALUE and re-serialize, rather than truncating the
**Theme:** T17
JSON string, so the output is always parseable; keep the `...[compressed]#<sha>` marker
inside the truncated value. Add a property test over `_ESSENTIAL_FIELDS` asserting
`json.loads` succeeds for every node type at every target size. Do it with P10's trim,
where compression actually fires, not before.

## ISSUE-219: the player character node is inside the RAG scope and retrievable
**Found:** 2026-08-27, during P9 gate 4 while reading probe output
**Severity:** P3 (nice-to-fix - no wrong answer today; a category error in the context)
**Where:** `src/npc_engine/graph/graph_rag_queries.py:_CYPHER_RAG_SCOPE_IDS`
**Description:** `captain_sorn`'s default assembly retrieves `rag:player_demo` — the
PLAYER's own Character node — as tier-B/C context about the NPC's surroundings. It is in
scope legitimately (the player is a `Character` in the NPC's 1-hop subgraph, and the
corpus embeds every Character), and it is not currently harmful, because the payload is
the player's own profile fields.

It is still a category error. `retrieved_context` is declared to the model as "related
information, not events you witnessed" (system prompt Rule 17), and handing an NPC the
player's node under that heading invites the model to narrate the player's biography back
at them as background lore. It also spends tier-B budget on a node the player already
carries via `player_relation`.
**Why deferred:** it is a scope-query change, and DEC-209's scope is a signed-off decision
with its own tests; changing it after P9's gates run would re-arm the whole phase under
P9's own no-src-change-after-green fence. It affects one item out of five and costs no
correctness today.
**To fix:** exclude the requesting `player_id` (and any node whose label set marks it as a
**Theme:** T17
player) from `get_rag_scope_ids_for_npc`, the same way `known_event_ids` is subtracted by
the caller. Add `test_the_rag_scope_never_contains_the_player_being_talked_to`. Verify with
`make eval-arm-probe`: `rag:player_demo` must disappear from captain_sorn's default keys
and the tier-B count drop from 2 to 2 with a different member, not to 1.

## ISSUE-225: `session_turns_budget_tokens` is enforced only by a function nothing calls
**Found:** 2026-08-27, during P10 while bounding the session contribution to the ceiling
**Severity:** P2 (annoying — an unbounded quantity inside a bounded budget; no data is
corrupted, but the cap that is supposed to stop it is decorative)
**Where:** `src/npc_engine/retrieval/context/context_budget_enforcer.py:87` (the check),
inside `enforce_context_budget`, which has no production callers
**Description:** `llm_config.yaml` declares `session_turns_budget_tokens: 1200` and
`enforce_context_budget` raises `ContextBudgetError` when the tier-A items keyed
`session` exceed it. Nothing in production calls `enforce_context_budget`. The live path
is `fill_to_budget_with_report`, reached from `context_builder.py:575`, and it performs no
session check at all — it validates tier 0 (`_validated_tier0_tokens`) and nothing else.

Verified repo-wide: every reference to `enforce_context_budget` outside its own module is
either the `retrieval/context/__init__.py` re-export or a test
(`test_context_budget_enforcer_v14.py`, `test_context_pinned_pool.py`). `src/`, `evals/`,
`demo_game/` and `e2e/` contain no call.

So session history is unbounded within tier A on the path that actually runs. With
`DIALOGUE_SESSION_TURNS=10` and `MAX_PLAYER_MESSAGE_CHARS=1000`, ten turns of
player message plus a 512-token reply is on the order of 7,600 tokens — well above the
1,200 the config claims and above the whole assembled-context ceiling.

It has not bitten because the eval harness never sends a `session_id`
(`evals/generation_collection.py` omits it), so every measured turn in P8, P9, DEC-214 and
DEC-215 has zero session history. A game client does send one.

**Why deferred:** the fix is a behaviour change inside the budget enforcer, and D2's "no
allocator rewrite" plus P10's own "gates re-run after any src/ change" make it the wrong
thing to land inside a phase that is gating a regeneration. It is also not what P10 is
for.
**To fix:** decide whether `enforce_context_budget` is dead code to delete or a check to
move. If the latter, lift the session sub-budget check into
`fill_to_budget_with_report` alongside `_validated_tier0_tokens` — but note it currently
RAISES, and `fill_to_budget` is documented as never failing a turn for budget reasons, so
the session excess probably wants to be TRIMMED (oldest turn first) rather than raised on.
Add a test that a session over the sub-budget is bounded on the live path, and a test that
fails if `enforce_context_budget` regains zero callers while still being exported.

## ISSUE-265: a dialogue turn against an unconfigured Ollama model silently serves the fallback
**Found:** 2026-09-03, during the per-engine timing work
**Severity:** P2 (annoying)
**Where:** `src/npc_engine/engines/dialogue/`, metrics labels in `/v1/admin/system/metrics`
**Description:** With `llm_config.yaml` pinning `qwen2.5:7b` and Ollama holding only
`llama3.1:8b`, every dialogue turn returns the fallback ("I need a moment to think.") while
`llm_calls_total` is labelled `backend=qwen2_5_7b` and `llm_tokens_out_total` carries
`fallback=request_error`. The fallback contract works as documented, but the counter reads as
though the pinned model answered - only the `fallback=` label on a *different* counter says
otherwise, and `/v1/admin/system/engines` shows nothing at all.
**Why deferred:** out of scope for this task, which was engine-tick timing; changing metric
labelling is an observability decision of its own.
**To fix:** either label `llm_calls_total` with the fallback outcome too, or surface a
model-availability check at startup that fails loudly when the pinned model is absent.
**Update 2026-12-07:** worse than written. The LLM client swallows the error, so the canned line goes out as HTTP 200 with `degradation_level="full"`, and the turn is saved. `/readiness` says ready with the model missing. DEC-381: T43.1 to T43.4 fix it.

## ISSUE-292: 5 of 18 serialized context slots are read by no dialogue prompt rule
**Found:** 2026-09-07, during measurement-remediation Phase 4 (DEC-271, probe_dialogue.py)
**Severity:** P2 (annoying — budget and ranking are spent on data the model is never told to read)
**Where:** `src/npc_engine/retrieval/context/context_slots.py` (`CONTEXT_SLOTS`,
`default_enabled=True` rows) vs `src/npc_engine/prompts/dialogue/system_v1.yaml`
**Description:** `serialized_slots()` returns exactly 18 `default_enabled=True` slot keys.
Cross-referencing every one against `system_v1.yaml`'s numbered rules (verified by grep,
2026-09-07), 13 are read by a rule; 5 are not: `nearby_npcs`, `player_memories`,
`active_quest`, `beliefs`, `top_need`. Each is assembled, ranked, and charged to the tier-A
or tier-B budget on every turn, and then the prompt never once instructs the model to read
it — distinct from ISSUE-200 (fixed): that issue was slots with no serialization key at
all; this is the reverse — slots WITH a key that the prompt simply never names. Also
distinct from ISSUE-210 (`top_need` is structurally empty because no `Need` node seeder
exists) — that is a data-emptiness problem; this issue holds even for a slot that IS
populated (`nearby_npcs`, `beliefs`), because the gap is in the prompt, not the data.
**Why deferred:** found while building probe_dialogue.py's per-slot inclusion-rate metric
(measurement-remediation Phase 4), which is what surfaced it — not the task fixing it.
Deciding whether each of the 5 gets a prompt rule (spending more prompt budget on
instructions) or gets `default_enabled=False`'d (matching how ISSUE-200's leftover-8 were
resolved) is a prompt-schema decision needing its own change and its own
`prompt_schema_version` bump, per that issue's own precedent.
**To fix:** for each of the 5, either add a numbered rule to `system_v1.yaml` teaching the
model to read it, or flip `default_enabled=False` in `context_slots.py` and let
`_drop_withheld_items` stop assembling it (the ISSUE-200 pattern). `make eval-probe`'s
dialogue probe reports `slot_inclusion:<prefix>` for exactly the slots that DID reach a
turn's `item_keys` — comparing that list against this issue's 5 names is the check.


## ISSUE-349: demo docs have drifted — `DEMO_SCRIPT.md` says Act 5 is final; freeze.yml names a wrong route
**Found:** 2026-09-17, during T2.4 (`demo-run-live`)
**Severity:** P3 (nice-to-fix)
**Where:** `docs/DEMO_SCRIPT.md` (Act Structure, API-calls table); `docker-compose.freeze.yml:22`
**Description:** `DEMO_SCRIPT.md` describes five acts ending in Act 5; `demo_game/runners/run.py` SCENES runs 12
acts plus `outro`, and `demo-run-live` treats `outro` as the final act. The ACT 7 gossip-boundary tick, the ACT 8
admin route and the seed change are not reflected either. Separately, the freeze.yml comment says request-driven
ticks go through `POST /v1/admin/clock/advance`; the route is `POST /v1/clock/advance`.
**Why deferred:** documentation only; T2.4 does not own the demo narrative, and changing a compose file needs the
owner's approval.
**To fix:** regenerate the act table and API-call list in `DEMO_SCRIPT.md` from `run.py` SCENES; fix the route in
the freeze.yml comment.

## ISSUE-352: the frozen eval world baseline still seeds `garrick_safe_passage` at severity 70
**Found:** 2026-09-17, during T2.4 (`demo-run-live`)
**Severity:** P3 (nice-to-fix)
**Where:** `evals/fixtures/eval_world_baseline.json` (`garrick_safe_passage`)
**Description:** T2.4 lowered the demo seed's `garrick_safe_passage` to severity 60 so story pacing does not stay
suppressed and block ACT 5 (`tests/unit/seeds/test_seed_does_not_suppress_story_pacing.py`). The eval baseline is
a snapshot taken from the old seed and still holds 70, so an eval world restored from it stays pacing-suppressed.
**Why deferred:** the baseline is a frozen corpus; editing it by hand breaks comparability with earlier eval runs.
**To fix:** at the next deliberate corpus refreeze, regenerate with `make eval-world-snapshot` from the current
**Theme:** T17
seed, and note the pacing change in that run's comparability record.

## ISSUE-377: `docs/ENGINES.md` capability catalog still lists engines deleted in T4.1
**Found:** 2026-10-20, during T15.2
**Severity:** P3 (nice-to-fix)
**Where:** `docs/ENGINES.md` — "Mood contagion" (l.122), "Clique formation" (l.131), "Deception" (l.138), "Currency" (l.153), "Skills & XP" (l.154) rows in the capability catalog
**Description:** T4.1 deleted five engine directories (`mood_contagion`, `clique`, `skill`, `deception`, `currency`) but did not update the per-engine rows in `docs/ENGINES.md`. The ROADMAP spec for T15.2 states that T4.1 already updated those rows — it did not, leaving five stale entries describing engines that no longer exist.
**Why deferred:** T15.2 owns the tick-order and dependency sections only; the description rows belong to the deleting task. Changing them here would mix responsibilities.
**To fix:** Remove or annotate the five stale rows from `docs/ENGINES.md`, confirming each against the current `src/npc_engine/engines/` directory.

## ISSUE-378: `demo_game/` mypy error count at 256; `.mypy_baseline_demo` ratchet not yet retired
**Found:** 2026-10-21, during T22.4
**Severity:** P3 (nice-to-fix)
**Where:** `.mypy_baseline_demo` (256 errors across `demo_game/`); `make type-demo` ratchet
**Description:** `make type-demo` ratchets demo_game mypy errors against `.mypy_baseline_demo` (baseline 256). The ratchet prevents growth but does not require shrinkage. Reaching zero would retire the baseline file and bring `demo_game/` under the same hard `type` gate as `src/`.
**Why deferred:** Blocked on T13.2 (census pass may delete modules whose type errors would vanish) and the `game_window.py` split. Fixing types in modules T13.2 will cut is wasted work.
**To fix:** After T13.2 completes, run `make type-demo-update` to record the post-deletion baseline, then fix errors file by file. Remove `.mypy_baseline_demo` and the `type-demo` target when the count reaches zero.

## ISSUE-381: "Home" is one fixed location; design safe places and destination choice
**Found:** 2026-11-16, during T25.7
**Severity:** P3 (nice-to-fix)
**Where:** `src/npc_engine/engines/routine/routine_engine.py` (`HOME_LOCATION`, `_override_destination`); `engines/dialogue/dialogue_handler.py` (low-valence override); `engines/events/disruption_rules.yaml`; `type_registry/base_nodes/character.yaml` (`home_location_id`)
**Description:** T25.7 gave every Character one `home_location_id`, seeded to its start location, and made an override to `"home"` resolve through it. That fixes NPCs vanishing, but the model is thin:
- an NPC upset while already at home has nowhere to withdraw to, so it stays put;
- an innkeeper's "home" is her workplace (the tavern), so withdrawing changes nothing;
- the destination is fixed per NPC, whatever the cause (grief after a death, fear after a fire, sulking after an insult).
Owner ideas (2026-11-16):
- rename "home" to **safe places**, and allow several per NPC;
- a low-valence event at a safe place still makes the NPC leave, for another safe place;
- the event, or the planner/mover (`engines/planning/`), computes where the character goes, instead of a fixed sentinel.
**Why deferred:** the owner chose the seeded-start-location home for now; the richer model is a design task (graph schema, seed content, planner interplay).
**To fix:** write a design note covering:
- the safe-place data model (an edge such as `(:Character)-[:SAFE_PLACE {rank}]->(:Location)`, or a list property);
- who picks the destination (disruption rule, emotion, or the planner's goal former);
- how it interacts with need-driven moves and schedules.
Then replace the `HOME_LOCATION` sentinel with that choice. The WORLD pillar must keep passing (T25.9).

## ISSUE-383: Gossip distortion level and summary can disagree on an edge
**Found:** 2026-11-16, during the T25.2–T25.5 audit
**Severity:** P2 (annoying)
**Where:** `src/npc_engine/engines/gossip/gossip_distort.py` :213-247; `graph/gossip/gossip_batch_queries.py` (`CYPHER_BATCH_PROPAGATE_KNOWLEDGE`)
**Description:**
- When the distortion gate misses, or the event is canonical, the stored level drops to 0, although the summary passed on is the sharer's already-distorted text.
- The `SET` of the distortion fields runs on every re-tell, so a later sharer overwrites the level and summary, while `source_character_id` keeps the first sharer (`ON CREATE`).
**Update 2026-11-16:** T25.13 fixed the first bullet: a gate miss or a canonical event now carries the sharer's level forward. The second bullet is still open.
**Why deferred:** T25.12 made re-telling rarer (unknown events first). Whether a re-tell should overwrite the receiver's version is a design call.
**To fix:** either set source, level and summary together on every write, or only `ON CREATE`, and add an integration test for a re-tell.
**Update 2026-12-07:** a re-tell also overwrites an eyewitness's own account. DEC-382 decides it: the own account is never overwritten, and each teller's version is kept beside it. T44.1 fixes it.

## ISSUE-386: A failing beat aborts the rest of the scripted demo
**Found:** 2026-11-16, during T25.6's live run
**Severity:** P2 (annoying)
**Where:** `demo_game/beats/determinism_beat.py` (raises `AssertionError`); `demo_game/runners/run.py` (`DemoRunner.run`)
**Description:** The determinism beat raised `AssertionError: seeds_used is empty`, which ended `DemoRunner.run()`, so no act after it ran. Every pillar that depends on a later act loses its evidence, and the verdict file does not say so. T25.12 fixes this instance; any future beat assertion does the same. Related: when `pillars._run_demo_with_recorder` times out (`DEMO_TIMEOUT_S`), its daemon thread keeps driving the stack while the after-reads run.
**Why deferred:** T25.12 removed the trigger; changing the runner's failure model is separate.
**To fix:** beats report a failure (log it and mark the act red) instead of raising. `DemoRunner.run` continues and returns a list of failed beats, and `pillars.py` puts it in the report. Add a test that a raising beat does not stop later scenes.

## ISSUE-387: `npc_engine.retrieval.context` cannot be imported on its own (circular import)
**Found:** 2026-11-16, during T25.11
**Severity:** P2 (annoying)
**Where:** `src/npc_engine/retrieval/context/__init__.py` → `context_builder` → `context_cache_state` → `retrieval/dialogue_context/__init__.py` → `dialogue_context_adapter` → `context_builder`
**Description:** `python -c "import npc_engine.retrieval.context"`, and so `import npc_engine.engines.dialogue.dialogue_models`, raises `ImportError: cannot import name 'build_serialized_context_with_receipt' from partially initialized module`. The app works only because `npc_engine.main` happens to import modules in a working order. Any new entry point or test that imports these first fails.
**Why deferred:** found while diagnosing T25.11. Fixing it means moving an import or splitting a module.
**To fix:** break the cycle. Make `dialogue_context_adapter` import `context_builder` lazily inside the function, or move `build_serialized_context_with_receipt` below `context_cache_state`. Add a test that imports each `npc_engine` package in a fresh interpreter (`importlib` in a subprocess).

## ISSUE-390: Scheduler-level dedup misses engine crash mid-write (partial-write gap)
*Renumbered from ISSUE-378 on 2026-11-17: audit-2026-11 allocated the same id in parallel. Commits before the merge cite ISSUE-378.*

**Found:** 2026-11-17, during audit-2026-11 (D-012, DEC-339)
**Severity:** P2 (annoying)
**Where:** `src/npc_engine/scheduler/tick_scheduler.py` — the dedup added by T33.1
**Description:** T33.1's `(tick, engine)` scheduler-level dedup records the pair with `IdempotencyService`
only *after* an engine finishes its writes. If an engine crashes mid-write (after committing some graph
mutations but before `IdempotencyService` records the pair), a retry of that tick range re-applies the
entire engine from the start. The existing committed writes are then applied a second time, potentially
producing duplicate gossip events, duplicate emotion decays, or corrupted relation deltas.
**Why deferred:** T33.1's dedup covers the common retry case (clean re-run after a transient failure).
Covering the partial-write case requires either (a) per-write idempotency keys embedded in each graph
mutation, or (b) a two-phase commit pattern for tick engine writes — a substantially larger change that
warrants its own design decision.
**To fix:** Design and implement per-write idempotency or a two-phase commit for tick engine writes;
ensure that partial-write recovery during a tick retry applies only the missing mutations.
**Update 2026-12-07:** wider than written. Production never passed `idempotency_service` to `TickScheduler`, so there was no dedup at all. T41.3 connects it; T42.1b stops a crashed engine being recorded as done. The partial-write gap described above stays open after both.

## ISSUE-394: No live-Neo4j integration test of the quest lifecycle engine
**Found:** 2026-11-18, while finishing T28.2 after the overnight halt
**Severity:** P3 (nice-to-fix)
**Where:** `tests/integration/` (deleted `test_quest_lifecycle_integration_v14.py`)
**Description:** The only integration test driving `QuestLifecycleEngine` offer→accept→complete→rewards
against a real Neo4j built the engine with `settings` alone. The constructor has since required
`registry`, `quest_repo` and `clock` (`engines/quest/quest_lifecycle_engine.py:74-80`), so the test
raised `ValueError` before touching the graph and sat on `scripts/integration_baseline.txt` as known
debt. It was deleted by owner request because it red-flagged every task once the loop ran with
`--with-services`. Unit tests (`tests/unit/engines/test_quest_lifecycle_engine*.py`) still cover the
engine with fakes; `test_quest_repository_integration.py` covers the repository layer.
**Why deferred:** Owner chose deletion to unblock the overnight loop; a correct rewrite needs real wiring. Successor to the closed ISSUE-259, which already found the test targeted removed methods (`offer_quest` moved to `QuestOfferService`).
**To fix:** Write a new integration test that builds the engine as `api/dependencies_engines/quest.py:65`
does (real `TypeRegistry`, Neo4j-backed `quest_repo`, `GameClock`) and walks the full lifecycle.

## ISSUE-399: `make check-judge-agreement` keeps the 30 s judge timeout
**Found:** 2026-11-26, during the pre-launch judge-command build
**Severity:** P3 (nice-to-fix)
**Where:** `JUDGE_TIMEOUT_SECONDS` default (evals judge config); `check-judge-agreement` target in `Makefile`
**Description:** CPU-bound mixtral can take longer than 30 s for a record (the smoke run's first record took 42 s
with model load). `make judge-agreement-run` overrides the timeout to 600 s in its wrapper, but the plain
`make check-judge-agreement` target still uses 30 s, so a small hand run can report spurious infra failures.
**Why deferred:** the owner-run batch, which is what produces evidence, is not affected.
**To fix:** set the same override in the `check-judge-agreement` target, or raise the default for mixtral only.

## ISSUE-403: Nothing visibly consumes chapter output
**Found:** 2026-11-26, during the S6b owner walkthrough (D-042, DEC-368)
**Severity:** P3 (nice-to-fix)
**Where:** `src/npc_engine/engines/chapter/`; `graph/narrative/chapter_writer.py`; `retrieval/graph_rag/graph_rag.py:54`
**Description:** The chapter engine writes `CHAPTER` nodes, LLM-written titles and `PART_OF_CHAPTER` edges. No reader
of chapter titles was found in `demo_game/`, `server_ui/` or the API routes. Graph RAG lists `PART_OF_CHAPTER` as a
traversable edge, but whether a chapter's title or description ever reaches a prompt was not verified.
**Why deferred:** a product question; D-042 kept the LLM call.
**To fix:** trace whether chapter fields reach any prompt or route. If none does, propose deleting the chapter
engine (rule 2) in DECISIONS for owner approval.

## ISSUE-405: The serial loop's red-gate repair path is no longer called by the driver
**Found:** 2026-12-02, during DEC-372
**Severity:** P3 (nice-to-fix)
**Where:** scripts/gate_baseline.py, scripts/classify_gate_failure.py, scripts/scan_fix_diff.py, .claude/commands/fix-make-failure.md, their tests, `make` targets that call gate_baseline
**Description:** DEC-372 lands only green commits: a red T1 gate requeues or blocks the task, a red T2 freezes
landings. The phase gate, its classification and the bounded `/fix-make-failure` repair are no longer driven by
`expand_loop.sh`. They still exist and are tested (rules 2 and 7 say delete or reuse).
**Why deferred:** deleting files needs owner approval; reusing them for T1 repair is a design choice.
**To fix:** either delete the four files and their tests, or route a form-class T1 red (`classify_gate_failure.py`
exit 0) to `/fix-make-failure` in the worker's worktree, then retry the landing once.


## ISSUE-411: `test_run_tick_parallelises_up_to_max_concurrent_ticks` is a wall-clock test that flakes under load
**Found:** 2026-12-04, during the DEC-375 relaunch fix (T1 gate for T35.5)
**Severity:** P2 (annoying)
**Where:** tests/unit/conformance/test_sev06_semaphore.py:102
**Description:** The test asserts `run_tick` finished in under 0.270 s (serial would be 0.400 s). Under the T1 gate's
`pytest -n auto` load it took 0.281 s and failed a task (T35.5, a pure file move) that cannot affect the scheduler.
In the parallel loop such a red requeues an innocent task and counts toward its block cap.
**Why deferred:** not part of the loop-relaunch fix; the test's intent (bounded parallelism) needs a non-timing check.
**To fix:** assert the semaphore's peak concurrency (count in-flight ticks with a counter in the fake engine) instead
of wall-clock time, or mark it serial and widen the margin.

## ISSUE-419: `make check-mutations` cannot run: the probe names files that moved
**Found:** 2026-12-07, during the pre-release issue audit
**Severity:** P3 (nice-to-fix)
**Where:** `scripts/probes/mutation_probe.py` (`MUTATIONS`)
**Description:** It names `evals/judge_runner.py`, `evals/case_stats.py` and `evals/rate_stats.py`, which moved to `evals/judging/` and `evals/stats/`. By code reading, the first read raises `FileNotFoundError`. The target is not part of `make check`.
**Why deferred:** developer tooling; nothing in the release depends on it.
**To fix:** point `MUTATIONS` at the new paths, run the target once, and add a unit test that every listed path exists.

## ISSUE-420: `Rumor` nodes and `HEARD_ACCOUNT` edges will both record what an NPC was told
**Found:** 2026-12-07, while designing DEC-382
**Severity:** P3 (nice-to-fix)
**Where:** `Rumor` nodes (gossip engine); the `HEARD_ACCOUNT` edge T44.1 adds
**Description:** Once T44.1 lands, two structures describe one concept (programme rule 7). `Rumor` is hidden from the prompt today; `HEARD_ACCOUNT` is what dialogue reads.
**Why deferred:** rumor-trace reads use `Rumor`, so merging them is a separate change with its own migration.
**To fix:** list every reader of `Rumor`, move them to `HEARD_ACCOUNT`, then delete the node type.

## ISSUE-421: The 12 demo side quests have no completion checks
**Found:** 2026-12-07, while designing DEC-384
**Severity:** P3 (nice-to-fix)
**Where:** `demo_game/seeds/seed_world_data.py`
**Description:** T45.13 gives a `definition` only to the amulet quest and its four follow-ups. Accepting any other seeded quest will return 409 `QUEST_HAS_NO_DEFINITION`.
**Why deferred:** the Unity slice needs only the amulet chain, and each definition is a content choice.
**To fix:** write a `definition` for each side quest, or remove the quests the game will not use.

## ISSUE-422: test_builtin_order_survives_importing_a_strategy_module_first fails in subprocess
**Found:** 2026-12-07, during T43.3a
**Severity:** P3 (nice-to-fix)
**Where:** tests/unit/engines/test_distortion_strategy_registry.py
**Description:** The test runs a subprocess with `python.exe` that imports `npc_engine`, but the subprocess cannot find the package because `src/` is not on its path. Fails with `ModuleNotFoundError: No module named 'npc_engine'`. Pre-existing; not introduced by T43.3a.
**Why deferred:** Outside T43.3a scope; test does not test dialogue handler.
**To fix:** Either install the package in the venv (`pip install -e .`) so the subprocess can find it, or add `src/` to `PYTHONPATH` in the subprocess call.

## ISSUE-423: A session timeout does not count the time the machine was asleep
**Found:** 2026-12-08, while fixing ISSUE-396 (split from it)
**Severity:** P3 (nice-to-fix)
**Where:** `scripts/loop_compat.sh` `compat_run_timeout`
**Description:** The timeout adds up its own polling sleeps, not wall-clock time. Task T17.1 ran for 19 hours against a 90-minute cap, probably because the machine slept.
**Why deferred:** Windows sleep is meant to be off during a night, and a wall-clock cap would kill a session as soon as the machine wakes.
**To fix:** decide whether time asleep counts. If it does, compare `date +%s` with a deadline, as `wait_for_usage_reset` does.

## ISSUE-424: A run that ends before its slow gate leaves unverified landings as the next baseline
**Found:** 2026-12-08, in the review of the ISSUE-407 fix
**Severity:** P2 (annoying)
**Where:** `scripts/loop_pool.sh` (`run_pool`, `finish_pool`, `start_t2`)
**Description:** Only a slow gate (T2) that ran and failed writes `.loop-state/t2-red`. If the loop is killed while T2 runs, or landing stops (`LAND_HALT`), commits that landed since the last green T2 were never slow-gated. The next launch takes that tip as the last green one, so a later red names only newer commits.
**Why deferred:** not part of ISSUE-407; each landing has still passed the fast gate and the unit tests.
**To fix:** record the last green sha and, at launch, count the landings since it, so that the first slow gate covers them.

## ISSUE-502: War and plague change prices everywhere at once, never by place
**Found:** 2026-12-07, during DEC-404 (owner). Numbered from 500 so it cannot collide with ids the loop allocates.
**Severity:** P3 (nice-to-fix)
**Where:** `src/npc_engine/graph/economy/pricing_queries.py`; `src/npc_engine/engines/economy/pricing_rules.yaml`
**Description:** A price reads the world's epoch and active conditions, so a war at one border doubles weapon prices in every town. A severe event also adds its type to `active_conditions`, and the engine never removes it: a plague raises potion prices until the game clears it.
**Why deferred:** owner decision: after the v1 release. It needs more sizes than local and global, such as district, city and county.
**To fix:** give an event a reach and an end, and let a price read the events that reach the seller's location through `PART_OF` (ISSUE-503).

## ISSUE-503: Only prices use nested locations
**Found:** 2026-12-07, during DEC-404 (owner). Numbered from 500 so it cannot collide with ids the loop allocates.
**Severity:** P3 (nice-to-fix)
**Where:** `src/npc_engine/graph/location/location_graph_queries.py` (`get_ancestors`, `get_descendants`); `src/npc_engine/graph/location/location_writer.py`
**Description:** `PART_OF` links nest locations to any depth (stall, market, district, city, county, world). Only the price query follows them; every other engine sees a location as a separate place. `get_ancestors` and `get_descendants` have no caller, and `get_ancestors` sorts with `size()` on a pattern, which Neo4j 5 no longer accepts. The write refuses a location inside itself, but not a longer loop.
**Why deferred:** owner decision: not planned now. v1 needs a stable base for the Unity demo.
**To fix:** decide which engines follow the nesting, fix or delete the two unused functions, and refuse a link that closes a loop.

## ISSUE-510: An NPC's memories give strangers what its secret hides
**Found:** 2026-12-07, while designing the LLM training plan
**Severity:** P2 (annoying)
**Where:** `demo_game/seeds/seed_world_data.py`; `src/npc_engine/retrieval/context/` (slots `memories`, `beliefs`, `goals`, `event:`)
**Description:** Secret nodes are withheld from the dialogue prompt, but memories, beliefs, goals and known events are sent whatever the player's standing. Mira's secret is that she hid a deserter, and her memory "I hid him in the cellar for a week" goes into the prompt for any player. The model can be talked into telling it. The NPC also cannot hint at a secret, because it never learns that it has one.
**Why deferred:** it changes the graph schema and the prompt context, and the owner scheduled it after the v1 release (DEC-410).
**To fix:** section 1 of `planning/LLM_TRAINING_PLAN.md`: the engine withholds a fact below its required standing and sends only a safe topic and what blocks it.

## ISSUE-511: `GET /v1/npc/{id}/emotion` answers 200 with a made-up neutral emotion for an unknown NPC
**Found:** 2026-12-08, while bringing up engine-v0.1.0 for the Unity game
**Severity:** P2 (annoying)
**Where:** the emotion route under `src/npc_engine/api/routes/`
**Description:** An unknown `npc_id` returns 200 and a neutral emotion instead of 404, so a client with a typo in an id never finds out.
**Why deferred:** found by the Unity thread; not part of the loop-readiness work.
**To fix:** return 404 with the error envelope when the NPC does not exist, and add a route test.

## ISSUE-512: The contract lists only 422 for `/v1/dialogue`, but an LLM failure answers 503
**Found:** 2026-12-08, while bringing up engine-v0.1.0 for the Unity game
**Severity:** P2 (annoying)
**Where:** `contracts/openapi_v1.json`; the dialogue route's `responses`
**Description:** The real LLM failure is a 503 with the error envelope and `llm_*` codes. Generated clients (the Unity C# client) cannot see it.
**Why deferred:** found by the Unity thread; a contract change.
**To fix:** declare the 503 response with the error envelope on the dialogue routes, then run `check_api_contract.py --update` and `make generate-openapi`.

## ISSUE-513: `DialogueResponse.audio_bytes` generates as a binary stream in C#
**Found:** 2026-12-08, while bringing up engine-v0.1.0 for the Unity game
**Severity:** P3 (nice-to-fix)
**Where:** `DialogueResponse.audio_bytes` in `src/npc_engine/engines/dialogue/dialogue_models.py`; `contracts/openapi_v1.json`
**Description:** The field is null today. Once audio is real, a JSON body will not deserialize into the generated `Stream` type.
**Why deferred:** no audio is sent yet.
**To fix:** declare it as a base64 string (`format: byte`) or move audio to its own route, and regenerate the contract.


## ISSUE-514: Two label vocabularies until the seven-question judge is certified
**Found:** 2026-12-08, while building label batch 3 (seven judge questions)
**Severity:** P2 (annoying)
**Where:** `llm_lab/golden_labels.py` (`Problem` vs `Question`), `llm_lab/golden/labels.jsonl`, `llm_lab/prompts/good_reply_v1.yaml`, `Rejected.flaw` in `llm_lab/training/examples.py`
**Description:** Batches 1 and 2 were labelled pass/fail with the old problem tags; batches 3 on are labelled on the seven questions in `llm_lab/prompts/questions_draft.yaml` and stored in `labels_v2.jsonl`. The ladders' bad replies still name old tags (`ignores_context` covers 37 of 80), and `judge`/`judge-report` still read only the old labels. Two paths for one concept (rule 7).
**Why deferred:** the owner judged the old labels outdated; the new judge path is built after batches 3 and 4 freeze the question wording.
**To fix:** after batch 4, make `judge` ask the seven questions and `judge-report` read `labels_v2.jsonl`; retag the ladders' bad replies with question names; delete `Problem`, `labels.jsonl`, `good_reply_v1.yaml` and batches 1 and 2.

## ISSUE-515: Nothing places or moves the player, so proactive dialogue never fires
**Found:** 2026-12-10, NpcDemoUnity's G4.3 live pass against engine-v0.1.0 (NpcDemoUnity ISSUE-011, `docs/LIVE_PASS.md`)
**Severity:** P1 (blocking: proactive lines cannot reach a game; NpcDemoUnity G4.3 and the 5 tasks behind it wait on it)
**Where:** `demo_game/seeds/` (`player_demo` gets no `LOCATED_AT`); `contracts/openapi_v1.json` (no player-location route);
`graph/location/player_location_reader.py` `CYPHER_COLLOCATED_PAIRS`; `engines/proactive_dialogue/proactive_tick_adapter.py` `run_tick`
**Description:** `player_demo` has no `LOCATED_AT` edge after seeding, while all 14 NPCs have one. `ProactiveDialogueTick.run_tick`
only checks NPC/player pairs at the same location, so with no player location it returns `[]` every tick, before
`_log_tick` (31 advances: no line, no `proactive_tick_done` log). The quest verifier and intent queries that read the
player's `LOCATED_AT` are affected the same way. Still true on `v2` (32 commits past the tag).
**Why deferred:** found from the game side; owner decision 2026-12-10: player location is the engine's job, not a
game-side write through the generic `POST /v1/graph/edges/LOCATED_AT`.
**To fix:** seed `player_demo` at a start location (`loc_tavern`, where the game starts), add a route to move the player
(updating `arrived_at_tick`), log `proactive_tick_done` with 0 pairs too, then cut a new tag for NpcDemoUnity.
