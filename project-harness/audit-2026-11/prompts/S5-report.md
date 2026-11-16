# S5 — Report and owner decisions (Stage 5)

Inputs: all valid `AUDIT/findings/*.json`, `AUDIT/challenge/C1.json` (falsifier verdicts) and `C2.json` (reconciler tags),
`AUDIT/inventory/MAP.md`, `AUDIT/measurements/`, `AUDIT/STATUS.md` and `AUDIT/state/_inputs_stage5.json` (which agents are valid / failed or missing),
and the per-agent `findings/*.md`. Some agents may have failed: say exactly what is missing and what that leaves unchecked.
Findings flagged `fence_violation` or `blind_violation` are tainted: keep them, mark them, never rank them above clean ones on that flag alone.

## 1. `AUDIT/REPORT.md`
Sections, in this order, with these headings:
1. **Executive summary** — ≤ 250 words: the state of the repo against the legibility bar; the 5 highest-leverage moves; total
   `loc_delta_estimate` achievable; what is unsafe today (P0s).
2. **Findings** — deduplicated across dimensions and shards (merge findings with the same root cause; keep all source ids), ranked by
   **severity, then leverage, then LOC removed**. Respect C1: a `refuted` removal is listed under "Refuted by the falsifier", not as a recommendation;
   `needs-care` removals are marked. Apply C2 tags next to each finding. Table: `rank | ids | title | sev | effort | LOC | verdict/tags`.
3. **Target repo layout** — from D05 (and D06). The proposed top-two-level tree, purpose per folder, old → new mapping, constraints that cannot move.
   If D05 failed, derive it from `inventory/MAP.md` and say so.
4. **Challenged rules** — every `challenges_rule` finding grouped by rule/DEC, with the cost the rule imposes (measured) and the proposed change.
5. **Open-task conflicts** — findings whose C2 `weakens_open_task` is set.
6. **Could not check** — union of every agent's `could_not_check`, failed agents, skipped measurements (`measurements/skipped.json`, integration tests), blind/fence flags.

## 2. `AUDIT/OWNER_DECISIONS_2026-11.md`
The owner answers this file; Part 2 turns the answers into roadmap tasks. It follows the *spirit* of `project-harness/OWNER_DECISIONS_2026-10-21.md`
(context, choices, rejected options) but adds an answer line per entry. Start with this preamble verbatim, then the entries:

```
# Owner decisions 2026-11: audit-2026-11

**How to answer.** Under each entry write on the `**Answer:**` line: `default` to accept the recommended default, or free text to override it.
A blank answer means undecided: undecided entries produce no roadmap tasks and are listed under "Waiting on owner".
```

**One entry per:** every distinct `needs_decision` question; every rule challenge (`challenges_rule`) — merge findings that challenge the same rule;
every `needs-care` removal; every conflict with an open task (C2 `weakens_open_task`) — the question is "amend or supersede T-x?"; and the approval of the
target repo layout. Merge duplicates; do not create an entry for things that are plain tasks (confirmed, no decision needed: Part 2 will make those tasks).
Order by leverage. Each entry has exactly this shape (the validator checks these labels):

```
## D-001 — Short title
**Context:** what was found, with source finding ids and the key evidence (≤ 6 lines).
**Options:** (a) … (b) … (c) … — each with its cost; include the "do nothing" option when it is real.
**Recommended default:** one option, with the reason.
**Unblocks:** finding ids and the kind of roadmap tasks that follow (class pre-approvals needed: file-deletion, public-interface, graph-schema, new-dependency).
**Answer:**
```

Entries are numbered `D-001…` in the order written. Keep each entry tight; the owner will read all of them.

Validate: `.venv/Scripts/python.exe project-harness/audit-2026-11/validate.py S5-report` until `VALID`. Last message: `DONE S5-report: <n> decisions`.
