# D04 Simplicity Audit — evals/ + prompts/eval/

**Agent:** D04-evals | **Shard:** evals/ and prompts/eval/ | **Findings:** 8

---

## Summary

The eval harness is functionally correct and passes `make check`. Its simplicity debt falls into
two categories: structural legibility (a flat directory holding 121 files, three functions over
100 lines, one file over the 800-line hard limit) and accumulated artifacts from completed
labeling runs that were never cleaned up (~1750 lines of data files with no live reader).
No dead abstractions or Rule 7 duplications were found. `prompts/eval/` is clean — one file,
two active readers.

---

## Structural findings

**D04-evals-001 (P2 / L):** `evals/` holds 121 files directly — the largest heap in the
repo; the threshold is 12. The harness has grown organically into a flat pile. Twelve or so
distinct concerns are identifiable (runners, label pipeline, stats, calibration, probe
infrastructure, dashboard). Whether to organize into subdirectories or treat the whole harness
as one conceptual unit with intentional flatness is an owner decision; the audit flags it as
deliberate rather than accidental.

**D04-evals-002 (P2 / M):** `evals/calibration.py` is 875 lines — the only R001 hard
violation in evals (grandfathered at line 4 of `scripts/evals_baseline.txt`). The file's own
docstring proposes the fix: extract bootstrap internals (~300 lines of CI helpers and constants)
into `evals/bootstrap.py`. Doing so removes the grandfathered entry, cures the violation, and
brings the file inside the advisory limit.

**D04-evals-003 (P2 / M):** `runner.py::_run_case` is 163 lines / complexity 16 / depth 4;
`::main` is 93 lines / complexity 21. Both are in `evals_baseline.txt`. Extracting the
per-expectation scoring block into `score_one_expectation(...)` and the CLI/case-loading logic
into `_load_cases(args)` removes both grandfathered entries and brings nesting to ≤3.

**D04-evals-004 (P2 / M):** `summary.py::summarize` is 92 lines / complexity 27 — the highest
complexity ratio in evals. Two nested accumulation loops account for most of it. Extracting
`_accumulate_scorer_stats` and `_bucket_expectation` as named helpers makes each independently
testable and removes the complexity-27 entry from `evals_baseline.txt`.

---

## Artifact findings

**D04-evals-005 (P2 / S / decide):** 13 files from the negadv calibration run are tracked in
git: `evals/calibration/stratified_batches_negadv/` (11 JSON batch files) plus
`raw_labels_negadv.jsonl` (354 lines) and `raw_labels_negadv.log`. No code reads any of them.
630 of 747 records in `labels_v1.jsonl` carry neg/adv in their `record_id`, confirming the
labels merged. The decision needed: are the intermediate artifacts required for auditability, or
can they be deleted now that the final verdicts are in the gold file?

**D04-evals-006 (P3 / S):** `evals/calibration/label_order_k3_77688e7_regen1.order.txt` (975
lines) and its `.coverage_gaps.txt` sibling are pipeline-output artifacts committed to git.
`tests/unit/scripts/test_run_eval_harness.py:286–307` explicitly exempts these files from the
clean-tree precondition because they are generated outputs, not source. The labeling run they
tracked is complete. Delete both; add `evals/calibration/label_order_*.txt` to `.gitignore`.
Estimated removal: ~1025 lines.

**D04-evals-007 (P3 / S / decide):** `evals/calibration/p04_grounded_responses.json` (77
lines) appears in `measurements/reference_orphans.json` with no code references. It contains
NPC dialogue samples from phase 4. A single grep confirms whether any test or script reads it
by path; if not, delete.

---

## Gate finding

**D04-evals-008 (P3 / M):** `evals_baseline.txt` holds 59 grandfathered violations (20 R002, 38
R006, 1 R001) with no CI gate preventing new violations from being added silently. The
`check-evals-rules` target reports "no new violations" but the baseline absorbs new ones by
count. Extending `check_rules.py --evals` to treat R001 and R006 as hard failures for files
not already listed in the baseline — mirroring the existing src/ gate — stops the count from
growing without requiring existing violations to be fixed immediately.

---

**Could not check:** integration tests (containers running); exact LOC of negadv batch files
(estimated ~24 lines each from log output); whether `p04_grounded_responses.json` is referenced
in gitignored scripts.
