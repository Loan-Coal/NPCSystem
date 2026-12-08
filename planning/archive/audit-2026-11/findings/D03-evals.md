# D03-evals: Maintainability audit — evals/ and prompts/eval/

**Scope:** `evals/` (274 tracked files, 19 k code LOC) and `prompts/eval/` (1 file, clean).
**Measurements used:** largest.json, loose_files.json, loc.json, make_check.txt, baselines.json, reference_orphans.json, coverage_by_tree.json, inventory/MAP.md.

---

## Top findings

### P1 — calibration.py violates the 800-line hard limit (875 lines)

`evals/calibration.py` is 875 lines against the project's unwaivable 800-line ceiling. It is frozen at this count in `scripts/evals_baseline.txt` (R001 entry), meaning it cannot grow further — but it is already over the limit and will stay there indefinitely without active work. The module's own docstring identifies the fix: extract the bootstrap CI computation into `evals/bootstrap_ci.py`. That is a straight extraction of ~150 lines of cluster-resampling and percentile logic; the data types (`KappaCI`, `ConfusionCounts`) can follow into `evals/calibration_types.py`. Net LOC change is zero; the file just becomes three cohesive modules instead of one large one.

### P1 — runner._run_case is 163 lines at nesting depth 4

`_run_case` mixes five distinct concerns: (1) skip-when-no-input, (2) skip-when-NPC-not-found, (3) HTTP call, (4) expectation evaluation loop, (5) result assembly. The two skip paths (lines 71-92 and 94-122) produce identical dict shapes via copy-pasted literals. The fix is three helpers — `_build_skip_result`, `_send_dialogue`, `_score_expectations` — leaving `_run_case` as a 30-line coordinator. `runner.main` (93 lines, complexity 21) has the same structure problem; extract `_print_case_result` and `_make_client`.

### P2 — evals/ is a 121-file flat heap

The measurements show 121 tracked files directly inside `evals/` with 7 subfolders. The inventory agent rated it "Partly — depth and scope are not obvious" to a new engineer. The files span at least five logical domains: CLI runners (8 files), expectation matchers (5 files), record models (12 files), statistical tools (10 files), and calibration infrastructure (6 files). These domains are currently undifferentiated in one flat directory. Restructuring requires updating ~120 intra-evals imports; that decision is marked `needs_decision` because of the import churn cost.

### P2 — Orphaned labeling artifacts in git (1 200 config LOC)

Three families of intermediate run artifacts from a specific labeling pass (sha `77688e7`, dated 2026-08-31 to 2026-09-06) are committed and have no live Python readers:

- `evals/calibration/label_order_k3_77688e7_regen1.order.txt` — 975 lines
- `evals/calibration/label_order_k3_77688e7_regen1.coverage_gaps.txt`
- `evals/calibration/raw_labels_negadv.jsonl`
- 16 JSON batch files in `evals/calibration/stratified_batches_negadv/`

Confirmed by exhaustive grep across all `.py`, `.yaml`, `.json`, and `Makefile` files in the repo. Git history preserves them; `delete` is safe.

### P2 — 29 R006 violations grandfathered with no shrink path

`make check-evals-rules` reports 66 grandfathered evals violations; 29 of them are R006 (function over 40 lines). The baseline mechanism protects against *new* violations but provides no path to shrink existing ones. The 40-line function rule is effectively dead for all currently-oversized evals functions. The proposal adds a phase-level ceiling on the R006 count in `evals_baseline.txt` so the debt must decrease each phase. This is a `challenges_rule` finding: the reverse-LOC ratchet guards file growth but not function-size debt accumulation.

---

## Could not check

- **Integration tests** — `measurements/integration.json` says they were skipped because the eval stack containers were running (possible corpus freeze). Cannot verify runtime path coverage or eval-run correctness.
- **DECISIONS.md / ISSUES.md / ROADMAP.md** — blind audit; DEC/ISSUE references in code comments (DEC-169 for calibration.py, DEC-269 for refusal_judge retirement, DEC-226 for the baseline system) could not be cross-referenced.

---

## Clean areas

`prompts/eval/` has exactly one file (`tone_judge.yaml`, 25 lines). It is referenced by both `evals/matchers.py` and `e2e/helpers/llm_judge.py`. The retired `refusal_judge.yaml` is already gone. This area requires no action.

Coverage for `evals/` is 90.2 % (5 980 / 6 627 statements), well above the 80 % floor.

`make check` exits 0. Ruff, mypy, and layer checks are all green for evals.
