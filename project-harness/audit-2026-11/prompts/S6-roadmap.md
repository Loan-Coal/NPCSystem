# S6 — Roadmap merge (Stage 6, run by `run_audit.sh --stage roadmap`)

Inputs: `AUDIT/REPORT.md`, the **answered** `AUDIT/OWNER_DECISIONS_2026-11.md`, `project-harness/ROADMAP.md`, `project-harness/DECISIONS.md`.
Also read the grammar sources: `scripts/roadmap_cursor.py` (what the loop reads), `.claude/commands/expand-linear-next.md` (what a task session expects),
the whole "LOC policy" and "How to execute a task" sections of `ROADMAP.md`, and one complete recent phase (e.g. Phase T29) as the format model.
Tasks must be consumable by `scripts/expand_loop.sh` and `/expand-linear-next` **as-is**.

**Do NOT commit, stash, reset or touch git state.** The runner verifies and commits. You may edit only `project-harness/ROADMAP.md`,
`project-harness/DECISIONS.md`, `project-harness/ISSUES.md` and files in `AUDIT/`. Any other write is reverted. (This overrides the common brief's "write only inside AUDIT/" for those three ledgers only.)

## Order of work
1. **Record decisions.** Every entry with a non-blank `**Answer:**` becomes a `DECISIONS.md` entry in the existing format (see DEC-326/327: Date, Status
   ACCEPTED (owner, audit-2026-11), Challenge/Context, Decision, Rejected, Owner notes). `default` means the entry's recommended default. Use the next free ids
   (check the highest DEC id in the file and `make check-ledger-ids`). Group closely related answers into one DEC only if they are one decision.
2. **Build tasks, only from decided entries and from findings that need no decision** (confirmed by C1, no `needs_decision`). A finding that is refuted by C1, or whose
   decision is blank, is **never** a task. Undecided items and refuted findings go to a "Waiting on owner" note, below.
3. **Tasks contain no decisions.** Every choice is already made; each task's `Spec:` cites the DEC id(s) and the audit finding ids it implements. If you must choose, you
   have an undecided item: move it to "Waiting on owner".
4. **Merge rule — do not endanger or weaken the open roadmap.** Existing open tasks are untouched, **except** where an answered decision explicitly says to amend or supersede one;
   then make the smallest edit, cite the DEC on the task (`Amended by DEC-nnn (audit-2026-11): …`), and keep the grammar valid. Never delete, reorder or loosen a task, a gate, a
   Done-when or a RED anchor for any other reason. Where a new task overlaps an open one, do not duplicate: add nothing, or sequence yours after it.
5. **Shape.** Append new sprints/phases in the exact grammar, inside the `LOOP:QUEUE` fence, **after** the existing phases. Order **cleanup and deletion first, strengthening after**.
   Each task is small enough for one loop session (split otherwise), has the five lines (`Files:`, `Spec:`, `RED anchor:`, `Validation:`, `Done when:` naming an artefact),
   an honest `LOC:` line, and a `Pre-approved:` line only for a class (`file-deletion`, `public-interface`, `graph-schema`, `new-dependency`) that an answered decision explicitly approved.
   TDD and the gates the loop requires apply (`make check`; deletions anchor on a grep/`git ls-files` that prints today and must print nothing). Respect Rules 1 and 9: each phase is
   **net-negative** in non-test LOC and its last task lowers `scripts/loc_baseline.txt` as the LOC policy says. Respect the frozen paths in "How to execute a task".
6. **Deferred backlog / owner-work items** that an answered decision now makes loop-doable become tasks; everything else stays under "Owner work".
7. **Waiting on owner.** Add a subsection "Waiting on owner (audit-2026-11)" under "Owner work" (outside the fence) listing each undecided entry (`D-nnn`, one line) and each refuted finding worth a second look.
8. Update the "Fence size" line in "Carry-forward notes" to the new recount (keep that block ≤ 10 lines).
9. Run `make roadmap-verify` and `make check-ledger-ids` yourself and fix until both pass. Run `make check-loc-ratchet` if you touched anything it reads.

## Output marker
Write **`AUDIT/roadmap/STAGE6.md`** with exactly these three headings, each followed by a list: `## Decisions recorded` (D-nnn → DEC-nnn), `## Tasks added` (task id, one line, the finding ids),
`## Waiting on owner` (undecided entries and why they produced no task). Also mention any existing task you amended or superseded and under which DEC.
Last message: `DONE S6-roadmap: <n> tasks, <m> DECs`.
