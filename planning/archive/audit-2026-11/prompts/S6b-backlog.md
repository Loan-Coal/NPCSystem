# S6b — Backlog merge (supplementary Stage 6 pass)

Stage 6 (`S6-roadmap`, commit `76578fbc`) turned the 26 owner decisions into DEC-329..DEC-353 and phases T30–T33. It
skipped the findings that needed **no** decision. You add those now, so that the roadmap is complete and ready for
`scripts/expand_loop.sh`. Note: `project-harness/` has just been renamed to `planning/`; use `planning/` paths everywhere.

## Inputs
- `planning/audit-2026-11/roadmap/backlog_input.json`:
  - `task_candidates` (147): confirmed or unchallenged findings with no `needs_decision`, not cited in `ROADMAP.md`, not tagged
    "already covered" by C2. Each has evidence, proposal, C1 verdict/note (`needs-care` = follow the note), C2 tags, `weakens_open_task`.
  - `rule_challenges_undecided` (17): findings that challenge a project rule.
- `planning/audit-2026-11/REPORT.md` (ranked, deduplicated view; use it to merge duplicates), `roadmap/STAGE6.md`.
- `planning/ROADMAP.md`: read "LOC policy", "How to execute a task", the T30–T33 phases just added (your format model), and
  the open phases T21–T29. `planning/DECISIONS.md`: grep only (≈11k lines), especially DEC-329..DEC-353.
- Grammar sources: `scripts/roadmap_cursor.py` and `.claude/commands/expand-linear-next.md`.

## Rules
1. **Verify before you task.** For each candidate, check the evidence still holds at HEAD with a quick grep/read. Drop it (list it under
   "Dropped" in the marker with a reason) if it is stale, already fixed, already done by a T21–T33 task, or superseded by a DEC-329..353
   decision (e.g. D11-004 is rejected by DEC-340; tick-scheduler `__init__` is T31.2; route deletions are T30.4; label artefacts are T30.2).
2. **Merge duplicates** (same root cause across shards/dimensions) into one task citing every finding id. Group small related fixes into
   one task when one loop session can do them (e.g. all wrong-doc fixes in `docs/API.md` + `INTEGRATION.md`; all dead-code deletions in
   `schema/`). Split anything too large for one session (the `evals/` and `scripts/` heap splits are several tasks each).
3. **Rule challenges:** a `rule_challenges_undecided` item becomes a task only if a DEC-329..353 already decides that rule (cite it).
   Otherwise it goes to "Waiting on owner (audit-2026-11)" under "Owner work", one line each. Never decide a rule change yourself.
4. **Tasks contain no decisions.** If a fix needs taste, a public-interface change, a graph-schema change, a new dependency, or a deletion
   you cannot prove safe, and no DEC-329..353 approves it, it goes to "Waiting on owner", not into the queue. Layout moves are approved by
   DEC-329 (`Pre-approved: file-deletion`); route removal by DEC-348.
5. **Do not endanger the open roadmap.** Never edit, reorder, loosen or delete an existing task (T17–T33), gate, Done-when or RED anchor.
   Where a candidate overlaps an open task, add nothing or sequence yours after it. A `weakens_open_task` candidate goes to "Waiting on owner".
6. **Shape.** Append new phases **T34, T35, …** inside the `LOOP:QUEUE` fence after T33, in the exact grammar of T30–T33. Order:
   (a) confirmed deletions (old process docs in `planning/`, dead code, dead tests, committed artefacts);
   (b) the DEC-329 layout moves not yet tasked: `evals/` heap split, `scripts/` heap split, `packaging/` → `scripts/`, `prompts/canned/` →
       `demo_game/fixtures/`, loose test files, the demo_game top-level heap; each move repoints every reference in the same task;
   (c) P1 security and correctness fixes (body-size cap, input caps, rate-limit validator, non-atomic `write_session_turns`, …);
   (d) simplification, merges and splits that remove LOC or fix 800-line / 40-line / depth-3 violations;
   (e) tests, gates and documentation fixes.
   Every task has `Files:`, `Spec:` (finding ids + DEC ids if any), `RED anchor:` (a command that prints/fails today and must not after;
   deletions anchor on `git ls-files`/`grep`), `Validation:` (ends in `make check`), `Done when:` naming an artefact, and an honest `LOC:`.
   Each phase ends with the LOC-ratchet task the LOC policy prescribes and is net-negative in non-test LOC; if a strengthening phase cannot
   be, bundle deletions into it rather than raising the baseline. Respect the frozen paths in "How to execute a task".
7. Update the "Fence size" line in "Carry-forward notes" (keep that block ≤ 10 lines) and the programme LOC table if T30–T33 updated it.
8. Update `_EXPECTED_PHASE_IDS` in `tests/unit/harness/test_roadmap_cursor.py` to the final phase list (T21 … T33, your new phases), and
   only that constant; it is a deliberate tripwire for exactly this change.

## Write fence
Edit only `planning/ROADMAP.md`, `planning/ISSUES.md` (only for an issue you discover and do not task), `planning/DECISIONS.md` (only if
strictly needed; you should not need a new DEC), `tests/unit/harness/test_roadmap_cursor.py` (rule 8 only), and files in
`planning/audit-2026-11/roadmap/`. Do NOT commit, stash, reset, or touch git state; do not run `make check`.

## Finish
Run until all pass, fixing your own edits:
`make roadmap-verify`, `make check-ledger-ids`,
`.venv/Scripts/python.exe -m pytest tests/unit/harness/test_roadmap_cursor.py -q --no-cov -p no:cacheprovider`.

Write `planning/audit-2026-11/roadmap/STAGE6b.md` with headings `## Tasks added` (task id → finding ids, one line each),
`## Dropped` (finding id → reason), `## Waiting on owner` (finding id → why), and a final line with the counts: tasks added, findings
covered, dropped, waiting. Every one of the 164 input ids must appear exactly once across those three lists.
