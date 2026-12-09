# NPCSystem — Engine Roadmap

> **Retired 2026-12-09.** Tasks live in `planning/specs/` (one file per task; schema in `../Orchestrator/docs/SPEC_SCHEMA.md`), organised by the milestones M1-M7 (each has a `Showcase` spec). Do not add or tick tasks here: this file is kept only for its decisions, milestones and history.

**Status (2026-10-21): the T programme's Sprints 0-8 are complete and archived** at
`archive/ROADMAP_T-programme_2026-10-21.md` (C1, DEC-310). This roadmap is the **drain programme**
(Sprints 11-20). It is built from the 2026-10-21 review (`archive/REVIEW_2026-10-21.md`), the owner's decisions
(DEC-296..DEC-315) and the challenge session that amended them (DEC-316..DEC-327). The handoff is
`archive/OWNER_DECISIONS_2026-10-21.md`.

## The goal

The owner starts `scripts/expand_loop.sh` overnight, possibly over several nights. It drains the queue
below until `roadmap_cursor.py --ready` prints `ALL_DONE`, and leaves a strong, clean, simple build:
- NPCs that **remember, feel and gossip**, proved by a pillar eval over the public HTTP/WS routes;
- a demo cut down to text;
- one engine-owned contract;
- a lighter harness.

**Simple beats clever. Fewer moving parts wins every tie.**

**Inside the fence:** only work the loop can do unattended. **Outside it:** the owner's work, with dates
(see "Owner work").

## Milestones (owner, 2026-12-09)

- **Engine 1.0: dialogue works.** Shipped as `engine-v0.1.0` (7d8940f1). The Unity MVP runs on it.
- **Engine 2.0: T45 to T47, the model improvements, and the owner's fine-tuned model serving dialogue.**
  - T45 to T47: actions, quests, the API docs and bargaining.
  - T48 to T51: the dataset format, the judge and the training tooling.
  - Outside the fence: owner rows O17 to O22 (judge certification, the validation and test sets, baselines, SFT and DPO
    nights). O22 ships: `llm_config.yaml` switches to the trained model.
- **Tags (owner, 2026-12-09):** `engine-v0.2.0` after T47 (T46.7's changelog; Unity's G0.4 waits for it), and
  `engine-v2.0.0` when O22 ships the fine-tuned model.

## LOC policy (DEC-379, replacing DEC-313 and DEC-320)

- **Growth is logged, not blocked.** A finished task lands whatever its LOC delta. The integrator writes the change
  to `planning/loc_log.csv` in the task's own commit.
- **Still prefer net-negative work** in the rule-1 count (`src/npc_engine/`, `scripts/`, `evals/`, `demo_game/`;
  `.py` only, tests excluded). `python scripts/check_loc_ratchet.py --report` lists the largest increases for a
  revision pass.
- The per-phase "Update LOC baseline" tasks from T35 on are superseded.

The table below is the 2026-10-21 plan; its numbers are not re-measured. The current baseline lives in
`scripts/loc_baseline.txt`. Estimates from `wc -l` of the files each task deletes or touches:

| Phase | Theme | Est. delta | Running total | Net-negative? |
|---|---|---:|---:|---|
| (start) | — | — | 121,674 | — |
| T21 | Loop bootstrap | −321 | 121,353 | yes |
| T22 | Harness cuts | −200 | 121,153 | yes |
| T23 | Demo shrink | −13,500 | 107,653 | yes |
| T24 | Pillar eval | −1,200 | 106,453 | yes |
| T25 | Pillar fixes | −120 | 106,333 | yes (thin; deletions first) |
| T26 | Contract + ledger truth | −340 | 105,993 | yes |
| T28 | Seams + dead surface | −700 | 105,293 | yes |
| T17 | Judge repair, loop half | −340 | 104,953 | yes |
| T19 | Prompt parts | −320 | 104,633 | yes |
| T29 | Latency | −265 | 104,368 | yes |
| T30 | Audit-2026-11 cleanup | ~−2,350 | ~102,018 | yes |
| T31 | Code quality | ~−160 | ~101,858 | yes |
| T32 | API hardening | ~−130 | ~101,728 | yes |
| T33 | Infrastructure | ~−60 | ~101,668 | yes |
| T34 | Backlog deletions (S6b) | ~−375 | ~101,293 | yes |
| T35 | Layout moves outside `evals/` | ~−14 | ~101,279 | yes (thin; T35.1 funds it) |
| T36 | `evals/` heap split | ~−12 | ~101,267 | yes (thin; T36.1-T36.2 fund it) |
| T37 | Security + correctness | ~−21 | ~101,246 | yes (thin; T37.1-T37.2 fund it) |
| T38 | Functions inside limits | ~−16 | ~101,230 | yes (thin) |
| T39 | Tests + gates | ~−145 | ~101,085 | yes (T39.1 funds it) |
| T40 | Docs truth | ~−15 | ~101,070 | yes (T40.1 funds it) |
| **Programme** | | **≈ −20,604** | **≈ 101,070** | |

T25 also gained T25.7–T25.12 on 2026-11-16 (stabilisation after an audit); the T25 row predates them.

T27 is unused, because its ledger-truth tasks live in T26 (DEC-323). T25 has the thinnest margin.
Its first task is a pure deletion (about −270), so its four fixes share about 270 LOC. A fix that needs
more pulls a deletion from the T28 pool forward into its own commit, rather than raising anything.

---

## Carry-forward notes

*Cheap context for the next session. Keep this to 10 lines or fewer, and delete a line once it is consumed.*

- **Flagged tasks:** **0** tasks in the fence are flagged; all are loop work. Work needing a person is under "Owner work".
- **What is left (2026-12-08):** `engine-v0.1.0` is tagged for the Unity game. T45 to T47 are 0.2.0: actions, quests, the API
  docs and bargaining (DEC-389, DEC-403). T48 then starts the LLM work (DEC-410, DEC-411).
- **LLM training (T49-T51, DEC-416):** merge `llm/labels-v2` into `v2` before T49 starts; the loop builds the tooling,
  the owner runs each training night (O17-O22).
- **Docker must stay up for T42-T46:** most T44 and T45 tasks check their Cypher on the eval stack, one at a time.
- **The app image is not bind-mounted.** Every live check first runs
  `bash scripts/eval_stack_at.sh HEAD --reset && make eval-stack-seed`, then checks `:8001` and bolt `:7688`.
  Nothing that must survive lives in the eval Neo4j.
- **Integration tests write to whatever `NEO4J_URI` names** (ISSUE-277). The driver exports the default stack's
  `:7687` (`loop_compat.sh:170`), so keep nothing you need in that Neo4j.
- **Use Git Bash for `make`.** Bare `bash` on this machine is WSL (ISSUE-281).
- **Every open task has a `Deps:` line** (DEC-372, backfilled 2026-12-02; `make check-roadmap-dag`). The loop runs
  independent tasks side by side with `--workers N`; check a new task's deps before you add it.

## Deferred backlog — the loop will NOT do these

`roadmap_cursor.py --ready` never returns a flagged task. The drain programme keeps **no** flagged task inside the
fence: work that needs a person sits outside it, under "Owner work", with a date. This table is kept
because `tests/unit/scripts/test_roadmap_audit.py` reads it. It must list exactly what
`make roadmap-audit` reports, which today is nothing.

| Task | Why it cannot be automated | Blocks | Owner | Due |
|---|---|---|---|---|

---

## How to execute a task in this roadmap

1. **One task per session.** Every task has six lines, and they are the whole specification:
   - **`Files:`** what you may touch, as backticked paths (the scheduler reads them: two tasks naming one
     existing path never run at once);
   - **`Deps:`** the task ids (or a phase or group id) that must be ticked first, or `Deps: none`. Mandatory on
     every open task (DEC-372, `make check-roadmap-dag`). Name every task whose output this one reads, edits
     or deletes. When unsure, depend;
   - **`Spec:`** the problem, with file:line evidence;
   - **`RED anchor:`** the check that must fail first;
   - **`Validation:`** the exact commands;
   - **`Done when:`** the finish line.
   
   Implement to those. Notice something else? A loop worker writes it to `planning/inbox/<task>.md` (the
   integrator numbers it into `ISSUES.md`); by hand, log it in `ISSUES.md`. Carry on.
2. **RED first.** Run the anchor and watch it fail *for the stated reason*. A deletion's anchor is
   usually a grep or `git ls-files` that prints something today and must print nothing afterwards.
3. **Done when names an artefact** (DEC-318): a named test, a command's output, or a committed file
   with an exact path and the content it must hold. Produce that artefact before you tick.
   "Verified" without an artefact is not done. For a live task, the artefact is a committed file.
   Never tick on prose.
4. **The gates are tiered (DEC-372).** A loop worker runs the task's targeted `pytest` and `make check-fast`, then
   commits on its own branch and never ticks; the integrator ticks it when it lands the commit behind
   `make check-fast` + `make test`, and `make check` + `make test-integration` run every few landings. By hand,
   `make check` must be green before you tick. `make roadmap-verify` is not part of `make check`, so run it
   yourself after any roadmap edit.
5. **Baselines.**
   - If a deletion resolves baselined violations, update the baseline in the **same** commit and
     state N: `make check-rules-update`, `make type-demo-update`, or the test-quality baselines.
   - LOC needs no baseline edit (see the LOC policy).
6. **Pre-approval.** A `Pre-approved:` line names exactly the classes the owner approved for that task:
   `file-deletion`, `public-interface`, `graph-schema` or `new-dependency`. Do not halt for a class it
   names, and name the approval in your commit body. A class it does not name still halts.
7. **Live checks** are loop work. A task that drives the eval stack is exclusive: the loop runs it alone. Rebuild first with
   `bash scripts/eval_stack_at.sh HEAD --reset && make eval-stack-seed`. If the stack cannot be built,
   halt `blocked-prerequisite eval-stack <cause>` and never tick.
8. **Frozen paths (DEC-316, from T21.4 on).** A task session must never write:
   - `evals/calibration/`;
   - `evals/generations/k3_73e6c36/`;
   - the loop's own machinery and its instructions (`scripts/expand_loop.sh` and the files listed in T21.4).
   
   The driver resets a session that does and blocks its task (DEC-379). New generation runs go in a **new**
   `evals/generations/<id>/` dir, and label exports go to `evals/label_batches/`.
9. **Task size.** A task must fit one session (`CLAUDE_TIMEOUT`, 5400 s, including `make check`). T19.2 timed out on
   2026-11-19 running an open-ended census, so 17 tasks were split that day (T19.2 itself was finished by hand) into lettered subtasks (`T30.4a`-`d`).
   A split task keeps its parent id as a group name: "after T30.4" means after every `T30.4x`. A new task names
   its exact files or symbols; a census is its own task that commits its list, never a step inside a deletion.

### History

| What | Where |
|---|---|
| The T programme, Sprints 0-8 (T0-T16), as of `3bc86199` | `archive/ROADMAP_T-programme_2026-10-21.md` |
| The M programme + R6 | `archive/ROADMAP_M-programme_2026-09-08.md` |
| The 2026-08 remediation programme (R0-R5) | `archive/ROADMAP_remediation-2026-08_2026-09-03.md` |
| Pre-remediation roadmap (phases 0-26, eval P0-P31) | `archive/ROADMAP_pre-remediation_2026-08-28.md` |
| The 2026-10-21 review, and the decisions that shaped this programme | `archive/REVIEW_2026-10-21.md`, `archive/OWNER_DECISIONS_2026-10-21.md`, DEC-296..DEC-327 |

<!-- LOOP:QUEUE start -->
<!-- Everything between these markers is the overnight loop's work queue.
     scripts/roadmap_cursor.py sees NOTHING outside these markers.
     Scope 2026-10-21: only work the loop can do unattended. Owner work sits below the end marker. -->

---

# SPRINT 11 — Make the loop safe to leave alone

**Self-contained goal:**
- the driver refuses to let a task write the human labels or the loop's own machinery;
- a bad night cannot carry over silently into the next;
- the unused gate machinery is gone.

Run this sprint **alone on night 1** (`--max-phases 1`). The frozen-path check lands in it and takes
effect only when the driver next starts.

### Phase T21

Every task here edits the driver, before T21.4 freezes it. **T21.4 must stay last.**

- [x] **T21.1** Delete the HUMAN GATE machinery
Pre-approved: file-deletion · owner 2026-10-21 · DEC-311
Files: delete `scripts/check_human_gates.py` and `tests/unit/scripts/test_check_human_gates.py`.
Edit:
- `Makefile`: `.PHONY` :18, `check-human-gates` :327-328, `check-blocking` :334, and the `check` prerequisite list :489;
- `scripts/expand_loop.sh`: the `gates()` wrapper :174 and the `--check` call :827-835;
- `planning/HARNESS_GATES.md`: rows naming either target.
Spec: DEC-317.
- The roadmap holds 0 `#### HUMAN GATE` blocks.
- `TASK_ID_RE` (`check_human_gates.py:34`) reads only `EVAL-P` ids, so the gate blocks nothing.
- A closed gate would end the run (`break`, `expand_loop.sh:833`) rather than skip a task.
- File order already sequences the queue.

Delete the script, both targets, the test and the driver call. Change no other driver logic.
`.github/` references neither target (checked 2026-10-21).
RED anchor: `grep -n "check_human_gates\|check-human-gates\|check-blocking" Makefile scripts/expand_loop.sh`
prints lines today, and must print none afterwards.
Validation:
- the grep above;
- `bash -n scripts/expand_loop.sh`;
- `pytest tests/unit/scripts -q`;
- `make check`.

Done when:
- the grep prints nothing;
- `git ls-files scripts/check_human_gates.py tests/unit/scripts/test_check_human_gates.py` prints nothing;
- `bash -n scripts/expand_loop.sh` exits 0;
- `make check` is green.

LOC: −321 non-test (scripts). ✅ AUTO (T21.1, 2026-10-21)

- [x] **T21.2** Stop committing night-shift reports (C10)
Pre-approved: file-deletion · owner 2026-10-21 · DEC-311
Files:
- `scripts/loop.config.sh` :14-15 (`HUMAN_VERIFICATION_FILE`, `SOFT_REVIEW_FILE`);
- `scripts/expand_loop.sh` `checkpoint_reports()` :376-390;
- `.gitignore`;
- `git mv` `planning/human_verification.md` and `planning/soft_review.md` into `planning/archive/`;
- `planning/OVERNIGHT_LOOP.md`, the lines naming the report paths.
Spec: C10 (DEC-310). 58 `chore(loop): checkpoint night-shift reports` commits added +1,362 lines
(review §8.1), and 293 of `human_verification.md`'s 858 lines are pasted coverage rows. Do this:
- point both report variables at `overnight_logs/human_verification.md` and `overnight_logs/soft_review.md`;
- add `overnight_logs/` to `.gitignore`;
- make `checkpoint_reports()` stage `ROADMAP.md` only, which keeps the next task's clean-tree preflight passing;
- archive the two tracked reports verbatim;
- remove the pasted coverage rows from the archived copy (they are reproducible with `make test-cov`).
RED anchor: `grep -n "HARNESS_DIR/human_verification\|HARNESS_DIR/soft_review" scripts/loop.config.sh`
prints 2 lines today and must print 0.
Validation:
- the grep;
- `bash -n scripts/expand_loop.sh scripts/loop.config.sh`;
- `git check-ignore overnight_logs/x.md` exits 0;
- `pytest tests/unit/scripts -q`;
- `make check`.

Done when:
- the grep prints nothing;
- `git check-ignore -q overnight_logs/human_verification.md` exits 0;
- `git ls-files planning/human_verification.md` prints nothing;
- `make check` is green.

LOC: 0 non-test (bash and markdown only). ✅ AUTO (T21.2, 2026-10-21)

- [x] **T21.3** Guard between nights: night tag, UNVERIFIED refusal, gate-baseline hash
Files: `scripts/expand_loop.sh` (preflight near :241-252, `run_one_task`, the run end near :866-870),
`scripts/loop.config.sh`, and a new test `tests/unit/scripts/test_expand_loop_night_guard.py`.
Spec: DEC-319. Three checks, all in bash:
1. **Night tag.** At the run's end, `git tag -f loop-night-$(date +%F)`.
2. **UNVERIFIED refusal.** Preflight exits non-zero with a clear message while any task line
   carries the cursor's unverified tick marker, unless `--ack` is passed. The marker is the
   prefix of `UNVERIFIED_TEMPLATE` (`_roadmap_cursor_core.py:47`), so match that prefix
   (`AUTO ⚠️ UNVERIFIED`) on task lines only (`^- \[x\]`). Never match the bare word: this
   roadmap's prose names it, and the old count at `:870` read 2 on a clean queue for that reason.
   Fix `:870` to use the same match. `--ack` is a new flag, parsed beside the others at :129-140.
3. **Gate-baseline hash.** Take `sha256sum planning/.loop-state/gate_baseline.json`
   before and after every task session. If the two differ, call `flag_for_human` and return 2,
   which ends the night. The file is gitignored (`.gitignore:89`), so no diff would ever show a
   session laundering its failures into it.

Follow the pattern in `tests/unit/scripts/test_expand_loop_execution_error.py:25-62`: source the script
under Git Bash with `main` guarded, and call the functions directly.
RED anchor: the new test fails on all three behaviours today:
- the preflight helper passes with an unverified tick line present (made by `--mark T --date D --unverified r` on a fixture); the test also asserts it still passes on a fixture that mentions the word only in prose;
- the baseline-hash helper does not exist;
- no tag is written.

Validation:
- `pytest tests/unit/scripts/test_expand_loop_night_guard.py -v`;
- `bash -n scripts/expand_loop.sh`;
- `make check`.

Done when: `pytest tests/unit/scripts/test_expand_loop_night_guard.py` passes with 3 or more tests, one per
behaviour, and `make check` is green.
LOC: 0 non-test (bash); about +80 test. ✅ AUTO (T21.3, 2026-10-21)

- [x] **T21.4** Task-session frozen-path check, fixed in the driver
Files: `scripts/expand_loop.sh` (`run_one_task` near :720-770), and a new test
`tests/unit/scripts/test_expand_loop_frozen_paths.py`.
Spec: DEC-316, which supersedes DEC-309's mechanism.
1. **The regex.** Define `TASK_FROZEN_RE` in `expand_loop.sh` itself, not in Python, so it is fixed for
   the run. It covers:
   - `^evals/calibration/`;
   - `^evals/generations/k3_73e6c36/`;
   - `^scripts/(expand_loop\.sh|loop\.config\.sh|loop_compat\.sh|loop_gates\.py|scan_fix_diff\.py|gate_baseline\.py|gate_attribution\.py|gate_confirm\.py|classify_gate_failure\.py|worktree_guard\.py|_roadmap_cursor_core\.py|roadmap_cursor\.py)$`;
   - `^\.claude/commands/expand-linear-next\.md$`;
   - `^\.claude/settings`.
2. **Record the start.** Before the session, set `before=$(git rev-parse HEAD)`.
3. **Collect hits.** After the session:
   - `{ git diff --name-only "$before"; git ls-files --others --exclude-standard; } | grep -E "$TASK_FROZEN_RE"`;
   - plus a hit if `git merge-base --is-ancestor "$before" HEAD` fails.
4. **On any hit:**
   - `git reset --hard "$before" && git clean -fd`;
   - `flag_for_human "frozen path written by <task>" "<paths>"`;
   - return 2, which ends the night.

Do **not** reuse `FROZEN_PATH_PREFIXES` (`loop_gates.py:105-144`). It freezes `tests/`, `Makefile` and
`loc_baseline.txt`, so it would halt every task. Do **not** use `scan_fix_diff.py` either: it diffs only the
working tree, which is empty after a task commits.
RED anchor: the new test fails today. It sources the script, runs the check against a temp repo where a
fake session committed `evals/calibration/x.jsonl`, and expects return 2 with HEAD reset. A second case,
committing only `tests/x.py`, expects return 0.
Validation:
- `pytest tests/unit/scripts/test_expand_loop_frozen_paths.py -v`;
- `bash -n scripts/expand_loop.sh`;
- `make check`.

This is the phase's last task, so it also runs `python scripts/check_loc_ratchet.py --update`.
Done when:
- the new test passes, with at least the calibration-hit case, the `tests/`-allowed case and a
  history-rewrite case;
- `scripts/loc_baseline.txt` total equals the `check_loc_ratchet.py` count;
- `make check` is green.

LOC: 0 non-test (bash); about +90 test. Phase T21 total ≈ −321. ✅ AUTO (T21.4, 2026-10-21)

---

# SPRINT 12 — Cut the harness down

**Self-contained goal:** every later session reads a lighter ledger, and every gate does a job (DEC-310,
DEC-323). C1 (archive Sprints 0-8) was done by hand on 2026-10-21.

### Phase T22

- [x] **T22.1** Delete the fence-snapshot tripwire test (C9)
Files: `tests/unit/harness/test_roadmap_cursor.py`.
Spec: C9. `test_real_roadmap_fence_state_tripwire` (`:241`) was the only failing test in 7 of the 11
historical `HALT FAILED_CHECK=tests` events (review §8.3).
- Delete it, and its history docstring.
- Move its two still-useful assertions into `test_real_roadmap_parses_and_verifies_clean`:
  - every phase has at least one task;
  - `sorted(pending) == actionable`.
- Keep `EXPECTED_FLAGS`: `tests/unit/scripts/test_roadmap_audit.py:28` imports it.
- Keep `_EXPECTED_PHASE_IDS`.
- Shorten the history comment above `_EXPECTED_PHASE_IDS` to 3 lines, pointing at the archives.

RED anchor: `grep -c "def test_real_roadmap_fence_state_tripwire" tests/unit/harness/test_roadmap_cursor.py`
prints 1 today and must print 0.
Validation:
- the grep;
- `pytest tests/unit/harness tests/unit/scripts/test_roadmap_audit.py -v`;
- `make check`.

Done when:
- the grep prints 0;
- `pytest tests/unit/harness/test_roadmap_cursor.py -k parses_and_verifies_clean` passes and asserts
  every phase has a task and `pending == actionable`;
- `make check` is green.

LOC: 0 non-test; about −150 test. ✅ AUTO (T22.1, 2026-10-21)

- [x] **T22.2** Merge the three ledger/report gates into one, and read the DECISIONS history (C7, DEC-327)
Pre-approved: file-deletion · owner 2026-10-21 · DEC-311
Files:
- `scripts/check_ledger_ids.py` (200);
- delete `scripts/check_cited_reports.py` (124) and `scripts/check_ceiling_baseline.py` (122);
- their tests under `tests/unit/scripts/`;
- `Makefile` :281, :382, :389 and the `check` list :489;
- `planning/HARNESS_GATES.md`.
Spec: C7.
- Fold the cited-report check and the ceiling-baseline check into `check_ledger_ids.py` as two more
  functions. They become one `make check-ledger-ids` target, and their tests move with them.
- Add `"archive/DECISIONS_history.md"` to `_DECISION_FILES` (`:36`) now. T22.3 creates that file, and
  this change keeps it from reading as undeclared citations (DEC-327).
- `check-ceiling-baseline` "does NOT re-measure" (`d331dd24`). If merging it adds nothing beyond a
  file-exists check, delete it outright and say so.

RED anchor: `ls scripts/check_cited_reports.py scripts/check_ceiling_baseline.py` succeeds today and
must fail afterwards. `grep -c "DECISIONS_history" scripts/check_ledger_ids.py` must go from 0 to 1.
Validation:
- `pytest tests/unit/scripts -q`;
- `make check-ledger-ids`;
- `make check`.

Done when:
- both files are gone;
- `make check-ledger-ids` runs all three checks and prints OK;
- `grep -c DECISIONS_history scripts/check_ledger_ids.py` is 1;
- `make check` is green.

LOC: about −200 non-test (scripts). ✅ AUTO (T22.2, 2026-10-21)

- [x] **T22.3** Move uncited DECISIONS to the history file (C2, DEC-327)
Files: `planning/DECISIONS.md`, and a new `planning/archive/DECISIONS_history.md`.
Spec: DEC-327.
1. **Find the uncited entries.** Take every `## DEC-NNN` heading in `DECISIONS.md` whose id is cited
   nowhere outside `DECISIONS.md` and `planning/archive/`. The test is
   `git grep -lw "DEC-NNN" -- . ':!planning/DECISIONS.md' ':!planning/archive/'` printing nothing.
2. **Move them verbatim**, in their current order, to `archive/DECISIONS_history.md`, under a 3-line
   header saying what the file is.
3. **Do not edit any entry's text.** Do not sort, and do not add Status lines.
4. **Keep in `DECISIONS.md`** everything that is cited, plus DEC-296..DEC-327.
5. Put a 2-line pointer to the history file at the top of `DECISIONS.md`.

RED anchor: `test -f planning/archive/DECISIONS_history.md` fails today.
Validation:
- `make check-ledger-ids`, which must report 0 undeclared citations and the same reused-id count as before (DEC: 4);
- `make check`.

Done when:
- the history file exists;
- `grep -c "^## DEC-" planning/DECISIONS.md` is below 200;
- `make check-ledger-ids` prints OK with `DEC: 4 reused id(s), 0 undocumented`;
- `make check` is green.

LOC: 0 non-test. ✅ AUTO (T22.3, 2026-10-21)

- [x] **T22.4** Apply the issue triage (C3, DEC-304)
Files: `planning/ISSUES.md` and `planning/archive/ISSUES_RESOLVED.md`.
Spec: DEC-304, executed from the verdict column of `REVIEW_2026-10-21.md` §6.1 (lines 380-551).
- **KEEP:** stays open.
- **LOOSE-KEEP:** stays open, with a one-line `**Theme:**` naming the drain task that will touch it
  (e.g. `T25.3`). The eval-layer LOOSE-KEEPs name `T17` or "Owner work: labels".
- **Every other verdict:**
  - prefix the heading with `[CLOSED — not scheduled 2026-10-21]`;
  - add `**Closed:** 2026-10-21, T22.4 triage (DEC-304); re-log if it bites`;
  - move the entry verbatim to `archive/ISSUES_RESOLVED.md`.
- Remove the misleading `## Closed` heading at `ISSUES.md:1463`.
- Before moving anything, confirm that `check_ledger_ids.py`'s declaration regex still matches the new
  heading prefix. If it does not, use `[FIXED]`-style wording that it does match.
RED anchor: `grep -c "^## ISSUE-" planning/ISSUES.md` is 165 today, and must drop to 50 or fewer.
Validation:
- `make check-ledger-ids`, which must report 0 undeclared citations;
- `make check`.

Done when:
- the count is 50 or fewer;
- `grep -c "^## Closed" planning/ISSUES.md` is 0;
- `make check-ledger-ids` prints OK;
- `make check` is green.

LOC: 0 non-test. ✅ AUTO (T22.4, 2026-10-21)

- [x] **T22.5** Archive the one-off files, delete the stale commands, fix CLAUDE.md's rule-5 line (C4, C11, C14)
Pre-approved: file-deletion · owner 2026-10-21 · DEC-311
Files:
- `git mv` into `planning/archive/`: `CODEBASE_REVIEW.md`, every `planning/PROMPT_*.md`,
  `EVAL_P25_TO_P31_PLAN.md`, `OVERNIGHT_LOOP_PLAN.md`, `BASELINE_2026-09*.md`, `REVIEW_FINDINGS.md`,
  `review-fixes/` and `roadmap-review/`;
- delete `.claude/commands/continue.md`, `fix-next.md`, `fix-parallel.md` and `full-review.md`;
- `planning/CLAUDE.md` :140, plus any file whose citation of a moved path breaks.
Spec:
- **C4.** Archive the one-off review and plan files.
- **C11.** Delete the four stale commands. `continue.md` reads a missing `NEXT_SESSION.md`; the other
  three drive the retired 2026-08 programme.
- **C14.** CLAUDE.md says rule 5 has "No gate on this tree". It has been gated since `3ab66da0`.
  Rewrite the line to name `make check-test-quality`.
- **Citations.** `check-cited-reports` (merged into `check-ledger-ids` by T22.2) globs `**/*.md`, so a
  moved file stays visible. Fix any citation whose path the merged check reports as missing.
RED anchor: `ls planning/CODEBASE_REVIEW.md .claude/commands/fix-next.md` succeeds today and must fail.
Validation:
- `make check-ledger-ids`;
- `grep -n "No gate on this tree" planning/CLAUDE.md` prints nothing;
- `make check`.

Done when:
- both paths are gone from their old locations;
- `git ls-files planning/archive/CODEBASE_REVIEW.md` prints the file;
- the CLAUDE.md grep prints nothing;
- `make check` is green.

LOC: 0 non-test. ✅ AUTO (T22.5, 2026-10-21)

- [x] **T22.6** Delete the unreferenced Makefile targets and fix HARNESS_GATES.md (C12)
Pre-approved: file-deletion · owner 2026-10-21 · DEC-311
Files: `Makefile`, `planning/HARNESS_GATES.md`.
Spec: C12, with one correction checked on 2026-10-21. Review §8.1 called 20 targets unreferenced, but
`.github/workflows/ci.yml` still runs five of them:
- `test-v13-contracts`, `test-v13-graph-admin` and `test-v13-retrieval` (ci.yml:129-131);
- `test-v14-p4` (ci.yml:184);
- `test-v14-p5` (ci.yml:205).

**Keep those five**: touching CI needs the owner. Delete these, and their `.PHONY` entries:
- `verify-v13` :491;
- `verify-v14-p0..p5` :493-503;
- `test-v14-p0..p3` :184-196;
- `type-ratchet`.

Fix HARNESS_GATES.md so every gate it lists exists in `make check` (`Makefile:489`). It contradicts
`Makefile:229,489` at `:29,32` today.
This is the phase's last task: run `python scripts/check_loc_ratchet.py --update`.
RED anchor: `grep -cE "^(verify-v13|verify-v14-p[0-5]|test-v14-p[0-3]|type-ratchet):" Makefile` is above 0
today, and must be 0.
Validation:
- the grep;
- for each target in `.github/workflows/ci.yml`, `make -n <target>` succeeds;
- `make check`.

Done when:
- the grep prints 0;
- every target `ci.yml` calls still exists;
- `scripts/loc_baseline.txt` total equals the measured count;
- `make check` is green.

LOC: 0 non-test (Makefile). Phase T22 total ≈ −200. ✅ AUTO (T22.6, 2026-10-21)

---

# SPRINT 13 — Cut the demo to text

**Self-contained goal:** `demo_game/` holds only the scripted runner, the seeder, the snapshot tools, the
scenarios and a thin text client (DEC-296, DEC-297). About 12.8k LOC of pygame UI is gone.

### Phase T23

- [x] **T23.1** Delete the pygame UI packages
Pre-approved: file-deletion · owner 2026-10-21 · DEC-311
Files: delete
- `demo_game/ui/` (7,989), `demo_game/pollers/` (2,168), `demo_game/graph_panel/` (562), `demo_game/workers/` (272);
- `demo_game/tests/ui/` and `demo_game/tests/pollers/`.

Edit any surviving import site.
Spec: DEC-297. A top-level-import closure on 2026-10-21 showed that none of these four packages is
reached by `make demo-run` (`runners/`, `beats/`, `branches/`, `client`, `config`, `constants`,
`dialogue_ws`, `encoding_utils`, `arc_choice`, `seeds/seed_npc_data`) or by `make demo-seed`
(`seeds/`). They are reached only through `demo_game/__init__.py:38,45`, which lazily imports
`start_menu` and `game_window`. Keep `scenarios/`, `snapshot.py`, `restore_guard.py`,
`derived_fields.py` and `quickstart.py`: other Makefile targets use them (:865, :900-937, :966-972).
RED anchor: `git ls-files demo_game/ui demo_game/pollers demo_game/graph_panel demo_game/workers | wc -l`
is above 0 today, and must be 0.
Validation:
- the count;
- `make test-demo`;
- `make type-demo`, then `make type-demo-update` in the same commit if the count dropped;
- `make demo-run ARGS=--dry-run`, or the closest offline form `Makefile:874` supports;
- `make check`.

Done when:
- the count is 0;
- `make test-demo` passes;
- `.mypy_baseline_demo` is no higher than 256;
- `make check` is green.

LOC: about −10,991 non-test (demo_game). ✅ AUTO (T23.1, 2026-10-21)

- [x] **T23.2** Delete the interactive root modules and their entry points
Pre-approved: file-deletion · owner 2026-10-21 · DEC-311
Files: delete
- `demo_game/game_controller.py` (556), `game_end_checker.py` (505), `quest_trade_controller.py` (329),
  `dialogue.py` (152), `world_objectives.py` (149), `knowledge_sidebar_fetcher.py` (53),
  `audio_player.py` (35), `__main__.py` (35), `intent_ui.py` (19);
- the ten interactive-only tests in `demo_game/tests/core/`: `test_action_workers`, `test_dialogue_logic`,
  `test_g1_wiring`, `test_g2_deception_tell`, `test_game_end_checker`, `test_gossip_chain`,
  `test_gossip_chain_distortion_type`, `test_quest_trade_controller`, `test_sev11_game_end` and
  `test_spread_rumor_worker`.

Edit `demo_game/__init__.py` (the FREE_PLAY dispatch branch), `Makefile` (`demo` :841-843,
`demo-stale` :846-848 and `.PHONY`), `docs/overview.md:42`, and `scripts/check_test_quality_demo_baseline.txt`.
Spec: DEC-297, continued. These nine modules are reachable only from `make demo` / `python -m demo_game`.
- Delete them, the two Makefile targets and the start-menu dispatch.
- Re-ratchet the demo test-quality baseline (a single number, now 50) to the new count.
- Do not touch `scenarios/`.

RED anchor: `ls demo_game/game_controller.py demo_game/__main__.py` succeeds today and must fail.
`grep -c "^demo:" Makefile` must go from 1 to 0.
Validation:
- `make test-demo`;
- `make type-demo`, updating the baseline downward if the count dropped;
- `make check`.

Done when:
- the files are gone;
- `grep -c "^demo:" Makefile` is 0;
- `python -c "import demo_game"` exits 0;
- `make test-demo` and `make check` are green.

LOC: about −1,833 non-test (demo_game). ✅ AUTO (T23.2, 2026-10-22)

- [x] **T23.3** Trim `client.py` to the methods the kept code calls
Pre-approved: file-deletion · owner 2026-10-21 · DEC-311
Files: `demo_game/client.py`, its tests under `demo_game/tests/`, `scripts/rules_baseline.txt`.
Spec:
1. **Dead methods.** `client.py` is 1,901 lines with 66 public methods, and it carries an R001 waiver
   (`rules_baseline.txt:4`). After T23.1-T23.2, about 27 methods (≈617 LOC) have no caller left, and 4
   more (≈103 LOC) never had one: `get_quest_drafts` :968, `post_quest_objective` :1113,
   `post_quest_evaluate` :1150 and `get_item_price` :1262.
2. **Delete every public method with no non-test caller in `demo_game/`, `scripts/` or `e2e/`.** Find them
   with `git grep -w <name> -- ':!demo_game/tests' ':!tests'`.
3. **Then the size cap.** If the file is still over 800 lines, split it by API domain into
   `demo_game/client/` modules behind the same `NpcEngineClient` import path, and delete the R001 row.
   If it is 800 lines or fewer, just delete the R001 row.

RED anchor: `grep -c "R001|demo_game/client.py" scripts/rules_baseline.txt` is 1 today, and must be 0.
Validation:
- `make test-demo`;
- `make check-rules`;
- `make check`.

Done when:
- the R001 row is gone;
- `wc -l` of every file holding the client is 800 or fewer;
- `make check-rules` reports no violation for it;
- `make check` is green.

LOC: about −700 non-test (demo_game). ✅ AUTO (T23.3, 2026-10-22)

- [x] **T23.4** Make `quickstart.py` the thin text client
Files: `demo_game/quickstart.py`, `Makefile` (the `hello` target :865-866), a new test
`demo_game/tests/core/test_quickstart_chat.py`, and `README.md` (the quickstart section only).
Spec: DEC-297 keeps "a thin text client". `quickstart.py` (177) already seeds one NPC and sends one
turn (`:136`). Extend it into a REPL:
- `python -m demo_game.quickstart --npc <id>` reads lines from stdin and sends each over the public WS
  dialogue route through the existing `dialogue_ws` helper;
- it prints `npc_response`, `emotion` and `relation_deltas`;
- it exits on EOF.

Add `make chat NPC=<id>` beside `make hello`. Add no new dependency.
This is the phase's last task: run `python scripts/check_loc_ratchet.py --update`.
RED anchor: the new test feeds two lines through a stubbed client and asserts two sends and two printed
replies. It fails today.
Validation:
- `pytest demo_game/tests/core/test_quickstart_chat.py -v`;
- `make test-demo`;
- `make check`.

Done when:
- the test passes;
- `grep -c "^chat:" Makefile` is 1;
- `scripts/loc_baseline.txt` total equals the measured count;
- `make check` is green.

LOC: about +40 non-test. Phase T23 total ≈ −13,500. ✅ AUTO (T23.4, 2026-10-22)

---

# SPRINT 14 — An eval that goes red when NPCs don't remember, feel or gossip

**Self-contained goal:** `make demo-run-live` drives the public HTTP/WS routes Unreal calls (DEC-299).
It writes a diffable JSONL transcript, and commits one verdict per pillar to `evals/pillar_verdicts.jsonl`
(DEC-301, DEC-321). It is expected to be red on first run (review §4). Every pillar fix in Sprint 15 is
done when its line turns green.

### Phase T24

- [x] **T24.1** Delete the dead eval probes
Pre-approved: file-deletion · owner 2026-10-21 · DEC-311
Files: delete
- `evals/probe_runner.py` (386), `probe_dialogue.py` (246), `probe_quest.py` (201), `probe_memory.py` (179),
  `probe_gossip.py` (170), `probe_events.py` (120), `probe_legacy_adapters.py` (112), `probe_protocol.py` (64);
- their tests.

Edit `evals/__main__.py:139-140` (the `probe` verb), `Makefile` (`eval-probe` :738-742 and `.PHONY` :25),
and `scripts/evals_baseline.txt:24`. Do **not** touch `arm_probe*` (`eval-arm-probe`, a separate live tool).
Spec: the probes measure nothing:
- ISSUE-336: `probe_events` 422s every POST;
- ISSUE-337: `probe_gossip` reads a key that does not exist;
- ISSUE-339: 10 of 11 probes ask for engine names the scheduler never registers.

The pillar eval replaces them. Close all three issues: mark each `[FIXED]` with a `**Fixed:**` line and
move it verbatim to `archive/ISSUES_RESOLVED.md`.
RED anchor: `ls evals/probe_runner.py` succeeds today and must fail.
Validation:
- `make check-evals-rules`;
- `make type-evals`;
- `make check-ledger-ids`;
- `make check`.

Done when:
- `git ls-files 'evals/probe_*.py'` prints nothing;
- ISSUE-336/337/339 appear only in `archive/ISSUES_RESOLVED.md`;
- `make check` is green.

LOC: −1,478 non-test (evals). ✅ AUTO (T24.1, 2026-10-22)

- [x] **T24.2** Give the scripted runner a transcript recorder and bounded waits
Files: `demo_game/runners/run.py` (`DemoRunner` :536-597, `LLMCache` :86-91),
`demo_game/runners/run_scenes.py` (:196, :229), `demo_game/dialogue_ws.py`, a new
`demo_game/runners/transcript.py`, and new tests in `demo_game/tests/runners/`.
Spec: DEC-321. The transcript is the eval's evidence.
1. **Recorder.** `DemoRunner` gains one more hook: a `TranscriptRecorder` passed in through the
   constructor, as `cache=` is today. It appends one JSON line per HTTP/WS request and response
   (method, path, status, body) and per graph read. Graph reads go through public or admin HTTP
   routes only (`api/routes/admin/graph.py`), never a Neo4j driver (DEC-299).
2. **ISSUE-348.** Change `if cached:` at `run_scenes.py:196,229` so that an empty cached reply is not
   treated as a hit.
3. **ISSUE-347.** Every WS `recv` in `dialogue_ws.py` gets a timeout (a named constant). Without one,
   an unattended run can hang until the 5,400 s session timeout ends the night.

RED anchor: three tests fail today:
- a recorder test, asserting one line per request on a stubbed client;
- a cache test, where an empty cached reply must miss;
- a WS test, where a stubbed socket that never answers must raise within the timeout.

Validation:
- `pytest demo_game/tests/runners -v`;
- `make test-demo`;
- `make check`.

Done when: all three tests pass, ISSUE-347 and ISSUE-348 are archived as `[FIXED]`, and `make check` is green.
LOC: about +120 non-test (demo_game). ✅ AUTO (T24.2, 2026-10-22)

- [x] **T24.3** Pillar assertions, replacing `demo_run_live.py`
Pre-approved: file-deletion · owner 2026-10-21 · DEC-311
Files:
- a new `demo_game/runners/pillars.py`;
- delete `scripts/demo_run_live.py` (338) and its tests;
- `Makefile` `demo-run-live` :882-884;
- `demo_game/beats/determinism_beat.py` :75-80;
- new tests in `demo_game/tests/runners/`.

Spec: DEC-301 and DEC-321. `pillars.py` reads a transcript and returns one verdict per pillar:
- **FEEL:** after the market-fire event, `GET /v1/npc/aldric_merchant/emotion` is not neutral 0/0;
- **REMEMBER:** after the dialogue beats, a relation edge has a non-zero delta, and after ACT 4 a
  `Memory` node exists;
- **GOSSIP:** the hop-2 `KNOWS_ABOUT` edge has `distortion_level > 0`, and `source_character_id` points
  back along the chain;
- **WORLD:** after ACT 1's ticks, each seeded NPC is at its seeded location (`seed_world_data.py:226-235`);
- **DETERMINISM:** two runs compare **non-empty** tables. Fix the vacuous `{} == {}` at
  `determinism_beat.py:75-80`.

FEEL, the REMEMBER delta and GOSSIP distortion are LLM-dependent. They repeat only their own beats, three
times, and pass on 2 of 3. Everything else runs once. `make demo-run-live`:
- keeps its name and its `DEMO_LIVE=` line, which the driver's nightly report reads (`expand_loop.sh:300-322`);
- prints `DEMO_LIVE=PASS` only when every pillar is green;
- writes `evals/pillar_verdicts.jsonl`, one line `{"pillar","verdict","repeats","evidence","sha"}` per pillar;
- exits 0 when pillars are red, and non-zero only on a harness or stack error.

Close ISSUE-351: the beats no longer claim what they do not show.
RED anchor: unit tests over recorded transcript fixtures, under `demo_game/tests/runners/fixtures/`, fail today:
- a fixture copying review §4's red facts must yield FEEL, REMEMBER, GOSSIP and WORLD red;
- a hand-made green fixture must yield all green;
- `{} == {}` must yield DETERMINISM red.

Validation:
- `pytest demo_game/tests/runners -v`;
- `make test-demo`;
- `make check`.

Done when:
- the fixture tests pass;
- `git ls-files scripts/demo_run_live.py` prints nothing;
- `make -n demo-run-live` names `pillars`;
- `make check` is green.

LOC: about +500 −338 non-test. ✅ AUTO (T24.3, 2026-10-22)

- [x] **T24.4** First pillar run on the stack, committed as the red baseline
Files: `evals/pillar_verdicts.jsonl` (new) and `planning/ISSUES.md`.
Spec: DEC-301 says the eval is expected to go red today. Make that a committed fact.
1. Rebuild with `bash scripts/eval_stack_at.sh HEAD --reset && make eval-stack-seed`.
2. Run `make demo-run-live`.
3. Commit the verdict file.
4. For every red pillar, check that an open issue names it: ISSUE-373 for WORLD, ISSUE-228 for GOSSIP,
   ISSUE-201 for FEEL. For a red pillar with no issue (REMEMBER's relation deltas; consolidation never
   firing), log a new issue with the evidence line.
5. The verdicts are data. Do not try to turn them green in this task.

This is the phase's last task: run `python scripts/check_loc_ratchet.py --update`.
RED anchor: `test -f evals/pillar_verdicts.jsonl` fails today.
Validation:
- `make demo-run-live`;
- `python -c "import json;[json.loads(l) for l in open('evals/pillar_verdicts.jsonl')]"`;
- `make check`.

Done when:
- `evals/pillar_verdicts.jsonl` is committed with 5 lines, each carrying the `sha` that `/health`
  reported for this commit;
- every red pillar is named by an open issue;
- `scripts/loc_baseline.txt` total equals the measured count;
- `make check` is green.

LOC: 0 non-test. Phase T24 total ≈ −1,200. ✅ AUTO (T24.4, 2026-10-22)

---

# SPRINT 15 — NPCs remember, feel and gossip

**Self-contained goal:** every pillar line in `evals/pillar_verdicts.jsonl` is green (DEC-315 #3).
Each fix is done when a fresh `make demo-run-live` at its own commit turns its line green, and the
re-run verdict file is committed with the fix. RED anchors reuse the committed red line from T24.4,
so a fix task needs no old-tree rebuild.

### Phase T25

- [x] **T25.1** Collapse the emotion-model protocol and delete the dead mood/routine surface
Pre-approved: file-deletion, public-interface · owner 2026-10-21 · DEC-311
Files:
- delete `src/npc_engine/engines/emotion/emotion_model_protocol.py` (68) and `emotion_model_factory.py` (76);
- `src/npc_engine/engines/emotion/emotion_updater.py` :17,42,56;
- `vad_emotion_model.py` :13,116;
- `src/npc_engine/api/dependencies_stores.py` :19,76-78;
- `src/npc_engine/config.py` :265-268,526-530;
- `src/npc_engine/graph/emotion/mood_queries.py`;
- delete `src/npc_engine/engines/routine/routine_queries.py` (23);
- `src/npc_engine/engines/relationship/relation_mutator.py`;
- `scripts/dip_waivers.txt`;
- the matching tests.

Spec: DEC-326, which supersedes DEC-303's emotion-registry reshape.
- `EmotionModelProtocol` has one implementor, and the registry holds only `"vad"` (`factory:76`). Inject
  `VadEmotionModel` concretely into `EmotionUpdater`, and delete the protocol, the factory, the
  `registered_emotion_models` config hook, and the stale `trait_modulated` mention.
- Delete the dead `mood_queries.py` symbols `get_co_located_affectionate_pairs` :48,
  `set_character_mood` :90 and `get_all_character_moods` :112, with their Cypher constants. Keep
  `get_character_mood` :70.
- Delete the importer-less `routine_queries.py` shim, and `relation_mutator.apply_dialogue_relation_deltas`
  (:31, no callers).
- Close ISSUE-362.

RED anchor: `git grep -n "EmotionModelProtocol\|registered_emotion_models" -- src` prints lines today and must print none.
Validation:
- `pytest tests/unit/engines -q`;
- `make check-dip-threshold`;
- `make check-dead-surface`;
- `make check`.

Done when:
- the grep prints nothing;
- the three dead `mood_queries` functions and `routine_queries.py` are gone;
- ISSUE-362 is archived;
- `make check` is green.

LOC: about −270 non-test (src). ✅ AUTO (T25.1, 2026-10-22)

- [x] **T25.2** WORLD: NPCs stay where they were seeded (ISSUE-373)
Files:
- `src/npc_engine/graph/scheduling/routine_queries.py` :39-46,81-85;
- `src/npc_engine/graph/planning/planning_repository.py` :79-85 (`move_character`);
- `src/npc_engine/graph/needs/need_queries.py` :110-131;
- `src/npc_engine/engines/routine/routine_engine.py` :92,113-142;
- tests in `tests/unit/graph/` and `tests/unit/engines/`;
- `evals/pillar_verdicts.jsonl`.

Spec: ISSUE-373. By tick 5, Sorn, Mira and Henryk are all at `loc_temple` with `arrived_at_tick 0`
(review §4). The best static cause:
- `move_character` omits `arrived_at_tick`, so it is always 0;
- its target comes from `get_satisfying_location_for_need`, which is `LIMIT 1` with no `ORDER BY`, so
  every NPC gets the same global location.

Fix it:
- pass the tick id through `move_character`;
- scope the satisfier query to locations the NPC's schedule or region allows, ordered deterministically
  (e.g. nearest, then id);
- make the routine engine keep the seeded location while no schedule entry or need applies.

Confirm the cause on the stack before fixing: if the first live run shows a different writer, fix that
writer and note it in the issue. No schema change is expected. If one proves necessary, halt
`needs-decision` rather than change the schema.
RED anchor: two things fail today:
- a unit test where two NPCs with different needs get different satisfier locations, and `move_character`
  records the tick;
- the WORLD line in `evals/pillar_verdicts.jsonl` (T24.4), which is red.

Validation:
- the targeted pytest;
- `make check`;
- rebuild with `bash scripts/eval_stack_at.sh HEAD --reset && make eval-stack-seed`;
- `make demo-run-live`.

Done when:
- the unit test passes;
- the re-committed `evals/pillar_verdicts.jsonl` has `"pillar": "WORLD"` with `"verdict": "green"` at this commit's sha;
- ISSUE-373 is archived;
- `make check` is green.

LOC: about +30 non-test. ✅ AUTO (T25.2, 2026-10-22)

- [x] **T25.3** GOSSIP: distortion compounds and edges point the right way (ISSUE-228)
Files: `src/npc_engine/graph/gossip/gossip_batch_queries.py` :36-62,
`src/npc_engine/engines/gossip/gossip_distort.py` :240, tests in `tests/unit/graph/` and
`tests/unit/engines/gossip/`, and `evals/pillar_verdicts.jsonl`.
Spec: ISSUE-228. Three bugs:
- **Mispairing.** `gossip_batch_queries.py:36-39` builds three separate `head(collect(...))` values.
  `collect()` drops nulls, so `best_distorted_summary` can come from a different event than `best_event`.
  Collect one map per row instead.
- **Overwrite.** `k.distortion_level` is never read. The level is recomputed from probability alone
  (`gossip_distort.py:240`), and an unconditional `SET` (`:56-62`) overwrites the seeded value. Read the
  prior level and compound it.
- **Backwards source.** `KNOWS_ABOUT/mira_innkeeper/northern_war_begins` carries
  `source_character_id: old_henryk` (review §4). Fix whichever write makes it point backwards.

Gossip stays deterministic and seeded (rule 8).
RED anchor: unit tests fail today:
- a batch where one candidate has a null summary must pair the summary with its own event;
- a hop-2 edge must have a level above the hop-1 edge's.

The GOSSIP line in `evals/pillar_verdicts.jsonl` is also red.
Validation:
- the targeted pytest;
- `make check`;
- rebuild with `bash scripts/eval_stack_at.sh HEAD --reset && make eval-stack-seed`;
- `make demo-run-live`.

Done when:
- the unit tests pass;
- the re-committed verdict file has GOSSIP `"green"` at this commit's sha;
- ISSUE-228 is archived;
- `make check` is green.

LOC: about +20 non-test. ✅ AUTO (T25.3, 2026-10-22)

- [x] **T25.4** FEEL: a world event moves the emotion of NPCs who witness it (ISSUE-201)
Files:
- the events/world-state route handler that `EventFire` calls (`demo_game/runners/run_scenes.py:91-104`
  shows which route; find its handler under `src/npc_engine/api/routes/`);
- `src/npc_engine/engines/emotion/emotion_updater.py` :101-124 (`apply_event_shock`);
- `src/npc_engine/engines/emotion/emotion_store.py` :26-40;
- tests;
- `evals/pillar_verdicts.jsonl`.

Spec: in review §4, Aldric stays `neutral 0/0` after the market fire. The cause:
- `EventFire` only PUTs world-state conditions;
- `apply_event_shock` has one caller, the gossip handler (`gossip_handler.py:338-346`), and that path
  covers gossip receivers only;
- `EmotionStore` is in-process memory with a neutral default, so nothing writes it on a world event
  (ISSUE-201).

Call `apply_event_shock` for NPCs at the event's location when a world event or condition is applied,
using the existing severity threshold. Add `npc_id` to the updater's signature only if this needs it
(DEC-326). Rules:
- it is deterministic, with no new LLM call (rule 8);
- it must go through the same route the demo and Unreal use (DEC-299);
- a `graph-schema` change is not pre-approved. If an emotion property must persist on the node, halt
  `needs-decision`.

RED anchor: a route-level unit test fails today: applying a severe event at Aldric's location must leave
his emotion non-neutral. The FEEL line in `evals/pillar_verdicts.jsonl` is also red.
Validation:
- the targeted pytest;
- `make check`;
- rebuild with `bash scripts/eval_stack_at.sh HEAD --reset && make eval-stack-seed`;
- `make demo-run-live`.

Done when:
- the test passes;
- the re-committed verdict file has FEEL `"green"`, at 2 of 3 or better, at this commit's sha;
- ISSUE-201 is archived;
- `make check` is green.

LOC: about +60 non-test. ✅ AUTO (T25.4, 2026-10-22)

- [x] **T25.5** REMEMBER: dialogue moves relationships
Files:
- `src/npc_engine/engines/dialogue/dialogue_models.py` :74-79,129;
- `src/npc_engine/engines/dialogue/dialogue_handler.py` :271-280;
- `src/npc_engine/graph/dialogue/dialogue_repository.py` :85-160;
- `src/npc_engine/prompts/dialogue/system_v1.yaml` :316;
- tests;
- `evals/pillar_verdicts.jsonl`.

Spec: all 11 live `llm_response` lines carried `relation_deltas {0,0,0}` (review §4). The evidence so far:
- the prompt rule at `system_v1.yaml:316` mentions only trust and affection;
- `RelationDeltas` defaults to 0 with a range of ±15;
- the application at `dialogue_handler.py:271-280` is skipped at canned degradation;
- an out-of-range value probably fails validation and falls back to zeros. This is unverified, so verify
  it first, on the stack, from the transcript.

Fix the root cause the transcript shows. The likely fixes:
- clamp instead of rejecting;
- give the prompt rule a concrete example per field, `fear` included.

The prompt edit moves `dialogue_prompt_hash`, which is expected (DEC-305).
RED anchor:
- a unit test fails today: an out-of-range delta from a stub LLM must be clamped and applied, not zeroed;
- the REMEMBER-delta part of the REMEMBER line in `evals/pillar_verdicts.jsonl` is red.

Validation:
- the targeted pytest;
- `make check`;
- rebuild with `bash scripts/eval_stack_at.sh HEAD --reset && make eval-stack-seed`;
- `make demo-run-live`.

Done when:
- the test passes;
- the re-committed verdict file shows the REMEMBER relation-delta check green at 2 of 3 or better,
  at this commit's sha;
- `make check` is green.

LOC: about +15 non-test. ✅ AUTO (T25.5, 2026-10-22)

- [x] **T25.6** REMEMBER: consolidation fires from config, and its failure is visible
Files:
- `src/npc_engine/api/dependencies_advanced/progression.py` :104;
- `src/npc_engine/api/routes/knowledge/memories.py` :93,283 (the route that ignores `body.turn_threshold`);
- `src/npc_engine/engines/memory_consolidation/memory_consolidation_engine.py` :112-114;
- `src/npc_engine/config.py` :269;
- `demo_game/runners/run.py` (`LLMCache`), `demo_game/runners/run_scenes.py` (`MemoryConsolidate`), `demo_game/runners/pillars.py`;
- tests;
- `evals/pillar_verdicts.jsonl`.

Spec: ACT 4 prints "Turn threshold not met" (review §4). Causes:
- the engine is built with a hard-coded `turn_threshold=5` (`progression.py:104`), while
  `CONSOLIDATION_TURN_THRESHOLD=10` (`config.py:269`) is read only by the dashboard;
- the route ignores `body.turn_threshold`, and the request model's own default (5) would override config;
- Mira has 1 dialogue before ACT 4, and a warm demo disk cache serves even that one without reaching the engine (DEC-354);
- the engine returns `None` on LLM failure, so the message conflates two causes.

Fix them:
- read the config value in `progression.py` (one source, rule 3); the request field defaults to `None`;
- honour `body.turn_threshold`;
- return a distinct status on LLM failure;
- pass `turn_threshold` in the scene's request, and make the pillar eval bypass the disk cache (DEC-354).

*Amended 2026-11-16:* finished interactively after the 2026-10-22 night was interrupted mid-task. The
LOC ratchet moves to the new last task of the phase (T25.10).
RED anchor: unit tests fail today:
- the route must pass `body.turn_threshold` to the engine, and `None` when omitted;
- an LLM failure must not report "Turn threshold not met";
- the pillar eval's runner must use a disabled cache.
Validation:
- the targeted pytest;
- `make check`;
- rebuild with `bash scripts/eval_stack_at.sh HEAD --reset && make eval-stack-seed`;
- `make demo-run-live`.

Done when:
- the tests pass;
- a live run with the cache bypassed prints "Memory node created" at ACT 4;
- `make check` is green.

LOC: about +10 non-test. Phase T25 total ≈ −120 (T25.1 funds T25.2-T25.10). ✅ AUTO (T25.6, 2026-11-16)

*T25.7–T25.10 were added on 2026-11-16, after an audit of T25.2–T25.5 (owner: fix the high findings before
relaunch). They are done interactively, not by the loop.*

- [x] **T25.7** WORLD: NPCs have homes, and a move to a missing location is a no-op
Files:
- `src/npc_engine/type_registry/base_nodes/character.yaml`;
- `src/npc_engine/graph/scheduling/routine_queries.py` (`CYPHER_UPDATE_LOCATED_AT`, `CYPHER_GET_SCHEDULED_CHARACTERS`);
- `src/npc_engine/engines/routine/routine_engine.py` (`_resolve_target`);
- `demo_game/seeds/seed_builders.py` (`build_npc_payload`), `demo_game/seeds/seed_world_data.py` (Nel's hunger);
- tests in `tests/unit/engines/`, `tests/integration/`, `demo_game/tests/seeds/`.

Spec: two writers send NPCs to the location id `"home"`: the low-valence dialogue override
(`dialogue_handler.py`) and the event disruption rules (`disruption_rules.yaml`). No Location `home` exists and
Characters had no home field. `CYPHER_UPDATE_LOCATED_AT` deleted the old edge before matching the destination,
so the NPC lost its `LOCATED_AT` edge for the override's duration, although its docstring promised a no-op.
T25.2 also raised Nel's hunger seed from 40 to 90 to keep her at the tavern. Her move to the market is correct
need-driven behaviour, and the bump did not hold (WORLD red at `90c800c6`).

Fix (owner, 2026-11-16):
- Character gains an optional `home_location_id`. The seed sets it to each NPC's seeded start location
  (`build_npc_payload` already receives it).
- The routine engine resolves an override to `"home"` through `home_location_id`. With no home, it skips the move.
- `CYPHER_UPDATE_LOCATED_AT` matches the destination before deleting anything.
- Nel's hunger seed returns to 40.

The richer design (several "safe places", leaving home when upset, a mover choosing the destination) is
recorded as an issue, not built.
RED anchor:
- a routine-engine unit test where an override to `"home"` moves the NPC to its `home_location_id`;
- an integration test where moving to a missing location keeps the old edge;
- a seed test where every NPC payload's `home_location_id` is its `LOCATED_AT` location.

Validation: targeted pytest; `make check`; the integration test against the eval Neo4j. Done when they pass.
LOC: about +15 non-test. ✅ AUTO (T25.7, 2026-11-16)

- [x] **T25.8** FEEL: shock only newly active events, and never 500 after the write
Files: `src/npc_engine/api/routes/admin/graph.py` (`patch_world_state`); `tests/unit/api/test_world_state_event_shock.py`.

Spec: T25.4 shocked NPCs for every condition in the PATCH body. `EventFire` resends the full list each time,
so repeated PATCHes stacked shocks. A shock failure escaped after the world-state write had landed (a 500,
and a client retry shocks again). `active_conditions` was read unchecked, so a string was iterated
character by character.

Fix:
- shock only the conditions absent from the node before the PATCH;
- validate `active_conditions` as `list[str]` (422 otherwise);
- return a shock failure as an `EVENT_SHOCK_FAILED` warning in `meta`, logged with the request id;
- use `removesuffix`.

RED anchor: unit tests for a repeated PATCH (one shock), an already-active condition (no shock), a failing
shock (200 plus a warning), and malformed conditions (422).
Validation: targeted pytest; `make check`. LOC: about +40 non-test. ✅ AUTO (T25.8, 2026-11-16)

- [x] **T25.9** Pillar checks that tell the bugs apart
Files: `demo_game/runners/pillars.py`; `demo_game/tests/runners/` (checks and fixtures); `evals/pillar_verdicts.jsonl`.

Spec: the audit found GOSSIP and FEEL green before T25.3 and T25.4 changed anything, and REMEMBER-delta green
on `interaction_count > 0`, which every turn increments. Each check reads one value after the run, so it cannot
see a change.

Fix:
- take baseline reads before the demo runs; the transcript order tells baseline from after;
- REMEMBER-delta: trust, fear or affection differ from the baseline;
- FEEL: the witness's emotion differs from the baseline;
- GOSSIP: hop-2 distortion is above 0 and at least hop-1's;
- WORLD (owner, 2026-11-16): every NPC is at its seeded location before the first tick. After the run, an
  NPC that moved has `arrived_at_tick > 0` and is not the global snap;
- `check_world` stays within 40 lines and 3 levels of nesting; `main()` loses its duplicate branch;
  `EXIT_HARNESS_ERROR` becomes reachable.

The verdict file records the sha the stack was built from, which is the parent of the commit that holds it.
A commit cannot contain its own sha (DEC-355).
RED anchor: fixture tests where a transcript showing each old bug is red, and a fixed one is green.

Validation: a live red→green proof. Run the working-tree `pillars.py` against stacks built at `72675ac7`
(pre-T25.2), `7d2103a1` (pre-T25.3/T25.4) and `2c939d5a` (pre-T25.5); each pillar is red where its fix is
missing, and every pillar is green at HEAD. Raw outputs are cited in the commit body. Done when that holds and
`make check` is green. ✅ AUTO (T25.9, 2026-11-16)

- [x] **T25.10** GOSSIP mispairing test that can fail, and the phase's LOC ratchet
Files: `tests/integration/` (gossip batch); `tests/unit/graph/test_gossip_batch_mispairing.py`; `scripts/loc_baseline.txt`.

Spec: `_MispairingAwareSession` picked its answer by matching the query string, so it could not catch a
mispairing. Replace it with an integration test against Neo4j: a batch where one candidate has a null summary.
Done when the integration test passes against the eval Neo4j and `make check` is green. ✅ AUTO (T25.10, 2026-11-16)

- [x] **T25.11** REMEMBER/FEEL: the model's grammar requires every field it authors
Files: `src/npc_engine/engines/dialogue/dialogue_models.py` (`generation_json_schema`), `engines/dialogue/llm_client.py`;
`tests/unit/engines/test_dialogue_generation_schema.py`.

Spec: found while writing T25.9's stricter REMEMBER check (DEC-356). Four live dialogues left Mira→player at
0/0/0. The grammar required only `npc_response`, and under the full prompt qwen2.5:7b skipped
`relation_deltas`, `mood_update` and `facial_expression` in 3 of 3 replays.
Fix: send a grammar whose `required` lists name every authored field, and the delta, expression and action
keys. The public `DialogueResponse` schema is unchanged.
RED anchor: the grammar's `required` covers every authored field, and the client sends that grammar.
Validation: targeted pytest; `make check`; the T25.9 live run (REMEMBER-delta green, canned replies counted). ✅ AUTO (T25.11, 2026-11-16)

- [x] **T25.12** GOSSIP: the allowlist applies before the pair cut, and a sharer tells something new
Files: `src/npc_engine/engines/gossip/pair_selector.py`, `engines/gossip/gossip_handler.py`,
`src/npc_engine/graph/gossip/gossip_batch_queries.py`; tests.

Spec: also found during T25.9.
- `run_tick` took the global top `max_pairs`, then filtered by `npc_ids`. The determinism beat
  (`npc_ids=[sorn, mira]`, `max_pairs=1`) therefore always got `[]`, and `seeds_used` was `{}` (ISSUE-380).
- `CYPHER_BATCH_EVENT_TRUST` picked the sharer's canonical, newest event whatever the receiver knew. Every NPC
  on the demo seed knows one public event, so pairs re-told it and the war rumour never left Mira.

Fix:
- filter by the allowlist before ranking;
- order a sharer's events by "the receiver does not know it" first; retelling still happens when nothing is new.

RED anchor: unit tests for the allowlist (selector and handler); an integration test in which the fresh event
beats the canonical known one.
Validation: targeted pytest; integration tests against the eval Neo4j; `make check`; the T25.9 live run
(DETERMINISM gets real seeds).

- [x] **T25.13** GOSSIP: a retelling carries the sharer's distortion forward
Files: `src/npc_engine/engines/gossip/gossip_distort.py` (`gossip_distort`); `tests/unit/engines/gossip/test_gossip_distort_compound.py`.

Spec: found by T25.9's live proof (2026-11-16). With T25.12 the war rumour spreads, but every retold hop stored
`distortion_level 0` while its source held 20 or 70 (Henryk 70 → Nel 0). `gossip_distort` returned level 0 on
both of its "no new distortion" paths, a canonical event and a missed gate, although the summary passed on is
the sharer's distorted text (`CYPHER_BATCH_EVENT_TRUST` coalesces it). T25.3 compounded only when the gate fired.
Fix: both paths return the sharer's `prior_distortion_level` (clamped 0–100), adding nothing new. This is the
level half of ISSUE-383.
RED anchor: a gate miss with prior 70 returns 70; a canonical event with prior 20 returns 20; a canonical
first-hand witness stays at 0.
Validation: targeted pytest; `make check`; the T25.9 live run (GOSSIP green).
This is the phase's last task: run `python scripts/check_loc_ratchet.py --update`; done when the baseline total
equals the measured count. ✅ AUTO (T25.12, 2026-11-16) ✅ AUTO (T25.13, 2026-11-16)

---

# SPRINT 16 — One contract Unreal can trust, and a ledger that tells the truth

**Self-contained goal:**
- one committed contract file, guarded by the existing type-level gate (DEC-324);
- one dialogue payload on HTTP and WS (DEC-325);
- `contract_version` served on every response (DEC-300);
- the three claims ticked without evidence are re-measured on the stack (DEC-308, DEC-318).

### Phase T26

- [x] **T26.1** Delete the unreachable `stream` chain and the docs that describe it (ISSUE-322, ISSUE-299)
Pre-approved: file-deletion, public-interface · owner 2026-10-21 · DEC-311
Files:
- `src/npc_engine/engines/dialogue/dialogue_handler.py` :371-391;
- `src/npc_engine/engines/dialogue/llm_client.py` :214-250;
- the `stream` methods in `admission_control.py` :219-247, `mock_adapter.py` :201-230,
  `ollama_adapter.py` :222-292 and `openai_adapter.py` :220-257;
- `LLMStreamProtocol` in `protocols.py` :111-125, and its use as a base of `LLMClientProtocol` (`protocols.py:147`);
- the matching tests;
- `docs/API.md` :138-149 and `docs/ARCHITECTURE.md` :508-512 (the streaming-frame sections).

Spec: ISSUE-322.
- `DialogueHandler.stream` has no caller. It is the only consumer of `stream_text`, which is the only
  consumer of the adapters' `stream` methods.
- The WS route awaits `handler.handle` in full (`dialogue_ws.py:293`).
- Delete the chain.
- Correct the docs. ISSUE-299 is already closed (T22.4 triage, DEC-304), but the docs are still wrong:
  `docs/API.md:144-148` shows `action` and `expression` frames and a bare `done`. They must describe the
  frames the code sends: `token`, `done`, `error` and `proactive_line`.

RED anchor: `git grep -n "def stream\b\|stream_text\|LLMStreamProtocol" -- src` prints lines today and must print none.
Validation:
- `pytest tests/unit -q -k "llm or dialogue"`;
- `make check-dip-threshold`;
- `make check`.

Done when:
- the grep prints nothing;
- ISSUE-322 is archived (ISSUE-299 is already closed: T22.4 triage, DEC-304);
- `make check` is green.

LOC: about −240 non-test (src). ✅ AUTO (T26.1, 2026-11-17)

- [x] **T26.2** One contract file under the existing gate (DEC-324)
Pre-approved: file-deletion · owner 2026-10-21 · DEC-311
Files:
- a new `contracts/openapi_v1.json`;
- `scripts/check_api_contract.py`, `scripts/api_contract_extractor.py`;
- delete `scripts/api_contract_baseline.json` and `scripts/check_api_stability.py` (163), plus its baseline
  file `scripts/api_stability_baseline.json` and its test `tests/unit/scripts/test_check_api_stability.py`;
- `Makefile` :19 (`.PHONY`), :387-392 (the `check-api-stability` target), :425-426 (the R1.8 comment) and
  :453 (the `check` aggregate);
- `docs/API_STABILITY.md`;
- `planning/HARNESS_GATES.md`.

Spec: DEC-324, superseding DEC-298's mechanics.
- `check-api-contract` is already type-level and additive-pass (DEC-254).
- Make the committed raw `app.openapi()` dump the gate's baseline: `--update` writes the dump, and the
  check extracts the baseline contract from the dump.
- Delete the second baseline file.
- Delete `check-api-stability`, a strict subset of this gate (ISSUE-269).
- Add no new dependency.

RED anchor: `test -f contracts/openapi_v1.json` fails today, and `ls scripts/check_api_stability.py` succeeds.
Validation:
- `make check-api-contract`;
- a scratch test that removes a field from a copy of `DialogueResponse` must make the differ report a break;
- `make check`.

Done when:
- `contracts/openapi_v1.json` is committed;
- `git ls-files scripts/api_contract_baseline.json scripts/check_api_stability.py` prints nothing;
- `make check-api-contract` passes;
- ISSUE-269 is archived;
- `make check` is green.

LOC: about −150 non-test (scripts). ✅ AUTO (T26.2, 2026-11-17)

- [x] **T26.3** WS `done.data` is the full `DialogueResponse` (DEC-325)
Pre-approved: public-interface · owner 2026-10-21 · DEC-311
Files: `src/npc_engine/api/routes/dialogue/dialogue_ws.py` :168-192,215,295-296,326, a new
`src/npc_engine/api/routes/dialogue/ws_frames.py`,
`src/npc_engine/engines/proactive_dialogue/models.py` :56-57, `scripts/api_contract_extractor.py`,
`contracts/openapi_v1.json`, and tests.
Spec: DEC-325, amending DEC-299.
1. **Delete the whitelist.** Remove `_build_done_data`'s hand-picked dict (`:168-192`). It drops
   `learned_facts` and `memories_recalled`.
2. **Type the frames.** Define them as one Pydantic discriminated union:
   - `TokenFrame`;
   - `DoneFrame`, whose `data` is `DialogueResponse` plus the WS-only `audio_bytes_b64`;
   - `ErrorFrame`;
   - `ProactiveLineFrame`.
3. **Send through the models.** Send every frame through `model_dump`.
4. **Export the schema.** Write the union's `model_json_schema()` into `contracts/openapi_v1.json`
   under `x-ws-frames`, via the extractor, so the existing differ guards it.
5. **Keep `DialogueGeneration` separate.**
6. **Additive only.** No existing field is removed.

RED anchor: a test fails today: a WS turn's `done.data` keys must equal `DialogueResponse`'s fields plus
`audio_bytes_b64`.
Validation:
- the targeted pytest;
- `make check-api-contract`, re-recorded with `--update` once, because the change is additive;
- `make check`.

Done when:
- the test passes;
- `grep -c "x-ws-frames" contracts/openapi_v1.json` is 1 or more;
- `make check` is green.

LOC: about +40 non-test. ✅ AUTO (T26.3, 2026-11-17)

- [x] **T26.4** Serve `contract_version` (DEC-300, DEC-324)
Pre-approved: public-interface · owner 2026-10-21 · DEC-311
Files: `src/npc_engine/api/routes/admin/system.py` :54, the app middleware module, `src/npc_engine/config.py`,
`contracts/openapi_v1.json`, `docs/API.md`, and tests.
Spec:
- Add `CONTRACT_VERSION = 1` as one named constant.
- Serve it as `contract_version` in the `GET /health` body, and as an `X-Contract-Version` header on every
  response, through one middleware (DEC-324).
- State the policy in `docs/API.md` in 3 lines: additive changes are free; removing, renaming or retyping
  bumps the version and needs a DECISIONS entry.

RED anchor: a test fails today: any route's response must carry `X-Contract-Version: 1`, and `/health`
must carry `contract_version: 1`.
Validation:
- the targeted pytest;
- `make check-api-contract`;
- `make check`.

Done when: the test passes, `contracts/openapi_v1.json` shows `contract_version` in the health schema, and
`make check` is green.
LOC: about +20 non-test. ✅ AUTO (T26.4, 2026-11-17)

- [x] **T26.5** Re-measure DEC-273 on the stack, with the raw output committed
Files: `planning/DECISIONS.md` (DEC-273) and a new `planning/evidence/T26.5_dec273.txt`.
Spec: DEC-308 and DEC-318 re-issue T16.1. T16.1's numbers were copied from
`archive/review-fixes/evidence/L9.md:128-134` (review §3.1), and nothing was measured.
1. Rebuild with `bash scripts/eval_stack_at.sh HEAD --reset && make eval-stack-seed`.
2. With the tick frozen and one session, send 4 dialogue turns.
3. Capture `GET /health` and `GET /v1/admin/system/metrics` before and after.
4. Commit the raw output, unedited, to the evidence file.
5. Amend DEC-273 with a new dated paragraph citing the file. Take the numbers from the file only.

RED anchor: `test -f planning/evidence/T26.5_dec273.txt` fails today.
Validation:
- `grep -c '"version"' planning/evidence/T26.5_dec273.txt` is 1 or more;
- `make check-ledger-ids`;
- `make check`.

Done when:
- the evidence file is committed and its `/health` `version` equals this task's parent sha;
- DEC-273 has an amendment citing `evidence/T26.5_dec273.txt`;
- `make check` is green.

LOC: 0 non-test. ✅ AUTO (T26.5, 2026-11-18)

- [x] **T26.6** Stale-image check and live `/standings` GET, with the raw output committed
Files: a new `planning/evidence/T26.6_live_checks.txt`, and `planning/ISSUES.md` (only if a
check fails).
Spec: DEC-308 and DEC-318 re-issue T16.4 and T15.4.
1. **Stale image.** Rebuild the eval stack at `HEAD~1` with `bash scripts/eval_stack_at.sh HEAD~1 --reset`.
   Run one eval resolution from HEAD (`resolve_run_config`) against it. Capture `git_sha` and
   `engine_build_sha` differing. Then rebuild at HEAD and capture them matching.
2. **Standings.** `GET /v1/admin/factions/{id}/standings` must return 200, with `target` as a string and
   `target_name` present (ISSUE-354's fix).
3. **Record.** Commit every command and its raw output to the evidence file. If a check fails, log an
   issue with the evidence and still commit the file. Tick only if both checks pass.

This is the phase's last task: run `python scripts/check_loc_ratchet.py --update`.
RED anchor: `test -f planning/evidence/T26.6_live_checks.txt` fails today.
Validation: the two checks above, then `make check`.
Done when:
- the evidence file is committed, holding both sha pairs (differing, then matching) and a `200` standings
  body with `target_name`;
- `scripts/loc_baseline.txt` total equals the measured count;
- `make check` is green.

LOC: 0 non-test. Phase T26 total ≈ −340. ✅ AUTO (T26.6, 2026-11-18)

---

# SPRINT 17 — Seams and dead surface

**Self-contained goal:**
- a node label is declared once;
- one fallback path for a failed LLM call;
- `graph/` carries no public symbol nothing calls (DEC-303, review §7.2).

### Phase T28

- [x] **T28.1** Delete the dead public symbols in `graph/`
Pre-approved: file-deletion · owner 2026-10-21 · DEC-311
Files: `src/npc_engine/graph/**`, the matching tests, and `scripts/rules_baseline.txt` if rows resolve.
**Excludes** the three political writer files, which T29.1 handles.
Spec: review §7.2 counts 68 dead public symbols (about 1,467 LOC), 50 of them in `graph/`.
- **Finding them.** For each module-level public `def` or `class` under `src/npc_engine/graph/`, check
  `git grep -w <name> -- src scripts evals demo_game e2e ':!<its own file>'`. No hit means dead.
- **Not dead:** names used through decorators, registries, `__all__` or string lookups. Check those by
  hand.
- Delete the dead ones, and any test that only exercises them.
- List every deleted symbol in the commit body.

RED anchor: before deleting, write the candidate list to the commit body draft. Each name's grep must
print nothing outside its own file today. This is a deletion anchor: the census is green before and after.
Validation:
- `make check-dead-surface`;
- `pytest tests/unit/graph -q`;
- `make check`.

Done when:
- the commit body lists the deleted symbols;
- `git grep -w <name> -- src` prints nothing for each;
- the phase's running LOC is at least 500 below its start;
- `make check` is green.

LOC: about −600 non-test (src). ✅ AUTO (T28.1, 2026-11-18)

- [x] **T28.2** One LLM-fallback path, one default payload
Pre-approved: file-deletion · owner 2026-10-21 · DEC-311
Files:
- `src/npc_engine/config.py` :128-129 (the two settings), :299 (`CLIQUE_FORMATION_TICK_INTERVAL`) and :500
  (the `LLM_FALLBACK_PATH` validator);
- `src/npc_engine/engines/dialogue/llm_client.py` :178-189;
- `src/npc_engine/engines/llm/mock_adapter.py` :18-24;
- `src/npc_engine/engines/dialogue/degradation.py` :44-70;
- `src/npc_engine/engines/dialogue/dialogue_handler.py` :179,221;
- `src/npc_engine/utils/errors.py` :308;
- `src/npc_engine/api/dashboard/dashboard_models.py` :62;
- `.env.example` :23 and `src/npc_engine/.env.example` :28 (the `LLM_FALLBACK_PATH` lines);
- delete `src/npc_engine/data/fallback_responses.json`, the file `LLM_FALLBACK_PATH` points at;
- tests.

Spec: rule 7. There are two "LLM failed → canned line" stores:
- `LLM_FALLBACK_PATH` (JSON, `llm_client.py:178-189`);
- `CANNED_RESPONSES_DIR` (YAML, `degradation.py:44-70`).

The default payload is also hand-written three times: `llm_client.py:183-189`, `mock_adapter.py:18-24`
and `degradation.py:62-69`. Make these changes:
- keep the YAML path and delete the JSON one with its setting;
- define the default payload once, in `degradation.py`, and import it in the other two places;
- delete `TokenBudgetExceededError` (no references);
- delete `CLIQUE_FORMATION_TICK_INTERVAL` and its dashboard row (its engine was deleted).

RED anchor: `git grep -n "LLM_FALLBACK_PATH\|TokenBudgetExceededError\|CLIQUE_FORMATION_TICK_INTERVAL" -- src .env.example`
prints lines today and must print none.
Validation:
- `pytest tests/unit -q -k "llm or degradation or dialogue"`;
- `make check-dead-surface`;
- `make check`.

Done when: the grep prints nothing, `grep -c "I need a moment to think" -r src` is 1, and `make check` is green.
LOC: about −80 non-test.

- [x] **T28.3** Declare each node label once (DEC-303)
Files:
- `src/npc_engine/graph/infra/labels.py` :12-19;
- `src/npc_engine/graph/generic/generic_graph_utils.py` :22-30;
- `src/npc_engine/graph/infra/schema_bootstrap.py` :23-31;
- `src/npc_engine/graph/political/political_queries.py` :27;
- `src/npc_engine/type_registry/base_nodes/title.yaml` :3;
- tests;
- `planning/ISSUES.md`.

Spec: DEC-303. A node label is declared in four places, five counting `political_queries.py:27`.
- Make `graph/infra/labels.py` the one Python declaration for the labels in `BASE_NODE_LABELS`
  (`generic_graph_utils.py:22-30`) and `_CORE_LABELS` (`schema_bootstrap.py:23-31`), plus `Title`. Add a
  `TITLE` constant; `labels.py` has none today.
- `BASE_NODE_LABELS` and `_CORE_LABELS` derive from it.
- Scope: only those labels. The other base-node YAMLs under `type_registry/base_nodes/` (34 files) do not get
  constants; that would add about 26 for no reader.
- The YAML `label:` stays the type-registry contract, with a test asserting it agrees with `labels.py`.
- ISSUE-315 (tick-engine registration in 4 files / 9 edits) is already closed (T22.4 triage, DEC-304).
  Nothing to archive.

This is the phase's last task: run `python scripts/check_loc_ratchet.py --update`.
RED anchor: a test fails today: every label in `BASE_NODE_LABELS` and `_CORE_LABELS` must be imported from
`labels.py` rather than defined as a literal, and the base-node YAML `label:` of each of those labels plus
`Title` (`title.yaml:3`) must equal its `labels.py` constant.
Validation:
- `pytest tests/unit/graph -q`;
- `make check`.

Done when:
- the test passes;
- `git grep -n '"Title"' -- src` prints exactly one line, in `labels.py` (today it prints nothing: the label
  lives only inside Cypher strings as `:Title`, e.g. `political_queries.py:27`);
- `scripts/loc_baseline.txt` total equals the measured count;
- `make check` is green.

LOC: about −20 non-test. Phase T28 total ≈ −700. ✅ AUTO (T28.3, 2026-11-18)

---

# SPRINT 18 — Judge repair, the half the loop can do

**Self-contained goal:** everything in the judge repair (DEC-302) that does not need the owner's labels
is done. The roster is right, the adequacy test stops pinning old counts, and a labelling batch of
failure-designed cases waits for the owner (DEC-322). The owner's labelling, T18.1 and T18.2 sit under
"Owner work".

### Phase T17

- [x] **T17.1** Fix the scorer roster and delete the dead draft-case path (ISSUE-295, ISSUE-282, ISSUE-148)
Pre-approved: file-deletion · owner 2026-10-21 · DEC-311
Files:
- delete `evals/case_drafts.py` (359) and its tests;
- `evals/__main__.py` :126-127 and `Makefile` :25 (`.PHONY`) and :733-742 (the `draft-cases` verb and target);
- `evals/calibration.py` :817-821;
- `scripts/check_label_adequacy.py` :68;
- `evals/label_export_stratified.py` :44;
- tests in `tests/unit/evals/`.

Spec: the diagnosis is done (review §5.1). All five scorers are refused, and two of the refusals are
roster artefacts:
- `calibration.py:817-821` and `check_label_adequacy.py:68` take the roster from the labels file
  (`dict.fromkeys(r.scorer for r in rows)`);
- so `refusal_judge` (retired, DEC-269) and `anti_hallucination_grounded` (out of `IN_SCOPE_SCORERS`)
  are still calibrated and counted (ISSUE-295);
- `family_size` counts every scorer with 2 or more human verdicts, not every adequacy-passing one
  (`calibration.py:818-821`). ISSUE-282 is already closed (T22.4 triage, DEC-304), but the bug is still in
  the code and this task fixes it.

Fix it:
- take the roster from one place, `IN_SCOPE_SCORERS` (`label_export_stratified.py:44`), in both;
- count `family_size` over adequacy-passing scorers;
- delete `case_drafts.py`. It cannot reach the grounded edges it exists to read (ISSUE-148), and it has
  no caller beyond its own verb.

Do not write under `evals/calibration/` (DEC-316).
RED anchor: unit tests fail today:
- a labels fixture holding a retired scorer must not appear in the adequacy roster;
- `family_size` with one adequate and two inadequate scorers must equal the one-scorer value.

Validation:
- `pytest tests/unit/evals -q`;
- `python scripts/check_label_adequacy.py`, whose output must list exactly `affirms_judge`, `commits_judge` and `tone_judge`;
- `make check-evals-rules`;
- `make check`.

Done when:
- the tests pass;
- `check_label_adequacy.py` lists exactly the three in-scope scorers;
- ISSUE-295 and ISSUE-148 are archived (ISSUE-282 is already closed: T22.4 triage, DEC-304);
- `make check` is green.

LOC: about −340 non-test (evals).

- [x] **T17.2** Stop `test_label_adequacy` pinning today's label counts (DEC-312 #2)
Files: `tests/unit/evals/test_label_adequacy.py` :70-89.
Spec: `:70-89` asserts that `tone_judge` is refused with `minority_n == 7` and `n_clusters == 45` on the
real committed labels. It goes red the moment the owner's labelling succeeds, which is a tripwire that
fires on success.
- Replace it with an invariant over the real file: every in-scope scorer has a verdict, and a refused
  scorer's reason names the floor it misses.
- Keep the fixture-based tests that pin the thresholds (`MIN_MINORITY_LABELS=25`, `MIN_CASE_CLUSTERS=10`).

RED anchor: a fixture-based test fails today: a labels fixture with 25 or more minority labels in 10 or more
clusters must pass adequacy, which shows the new invariant is not tied to today's counts.
Validation:
- `pytest tests/unit/evals/test_label_adequacy.py -v`;
- `make check`.

Done when: `grep -c "== 7\|== 45" tests/unit/evals/test_label_adequacy.py` is 0, the file's tests pass,
and `make check` is green.
LOC: 0 non-test. ✅ AUTO (T17.2, 2026-11-19)

- [x] **T17.3** Update LOC baseline — phase last
*Amended by DEC-336 (audit-2026-11): no new labelling batch needed. Ground truth is the existing
`evals/calibration/labels_v1.jsonl`; T30.2 (deletion) and T31.4 (rebuild) handle the calibration
machinery. The phase-last ratchet update is preserved.*
Files: `scripts/loc_baseline.txt`.

Spec: DEC-336. The existing `evals/calibration/labels_v1.jsonl` (393 owner labels + 354 Opus labels)
is the ground truth. No new labelling batch is required at this phase boundary.

This is the phase's last task: run `python scripts/check_loc_ratchet.py --update`.
RED anchor: `python scripts/check_loc_ratchet.py` exits non-zero (total does not equal the last committed baseline).
Validation:
- `python scripts/check_loc_ratchet.py --update`;
- `make check`.

Done when:
- `scripts/loc_baseline.txt` total equals the measured count;
- `make check` is green.

LOC: 0 non-test. Phase T17 total ≈ −340. ✅ AUTO (T17.3, 2026-11-19)

---

# SPRINT 19 — The prompt parts that need no judged score

**Self-contained goal:** the dialogue prompt has one numbering, no dead trigger, guidance for every
generated field and one tone system, and its hash covers exactly what changes behaviour (DEC-305,
DEC-306, DEC-307). Rule 16 vs Rule 2 (T19.1) was decided on 2026-11-16 (DEC-358), and T19.5 implements it. The re-baseline (T20.2) is owner work.

### Phase T19

- [x] **T19.2** Delete the dead public symbols outside `graph/`
Pre-approved: file-deletion · owner 2026-10-21 · DEC-311
Files: `src/npc_engine/{engines,retrieval,services,api,cache,utils}/**`, the matching tests, and
`scripts/rules_baseline.txt` if rows resolve.
Spec: these are the remaining dead public symbols of review §7.2's 68, after T28.1. The method is the same
as T28.1: a `git grep -w` census, decorator and registry names checked by hand, and every deleted symbol
listed in the commit body. This deletion funds the rest of the phase (DEC-320).
RED anchor: each listed name's grep prints nothing outside its own file today. This is a deletion anchor.
Validation:
- `make check-dead-surface`;
- `pytest tests/unit -q`;
- `make check`.

Done when:
- the commit body lists the deleted symbols, and `git grep -w <name> -- src` prints nothing for each;
- the phase's running LOC is at least 250 below its start;
- `make check` is green.

LOC: about −300 non-test. ✅ AUTO (T19.2, 2026-11-19)

- [x] **T19.3** Renumber the two rule 17s, and rewrite Rule 11's trigger (DEC-305, DEC-306)
Files:
- `src/npc_engine/prompts/dialogue/system_v1.yaml` :181,283;
- `src/npc_engine/prompts/dialogue/system_state_v1.yaml` :2;
- the cross-references at `config_prompt_window.py:48`, `context_slots.py:108-109,148`,
  `context_tier_builders.py:90` and `prompt_builder.py:164,195`;
- eval case YAML that cites a rule number;
- tests.

Spec:
- **ISSUE-325** (already closed: T22.4 triage, DEC-304; the two rule 17s are still there). Give
  `system_state_v1.yaml`'s rule the next free number, and update every cross-reference.
- **DEC-306.** Rule 11 fires on `available_interactions`, which nothing produces (`system_v1.yaml:181`).
  Rewrite its trigger to fire on context the prompt already carries: an active quest, or a
  trade-capable NPC. Keep its body. Build no producer.

RED anchor: two tests fail today:
- a prompt-render test asserting no rule number appears twice across the rendered system prompt;
- a test asserting `available_interactions` is not in any prompt YAML.

Validation:
- the targeted pytest;
- `make check-dead-surface`;
- `make check`.

Done when:
- both tests pass;
- `git grep -n "available_interactions" -- src/npc_engine/prompts` prints nothing;
- nothing to archive: ISSUE-325 and ISSUE-293 are already closed (T22.4 triage, DEC-304);
- `make check` is green.

LOC: 0 non-test. ✅ AUTO (T19.3, 2026-11-19)

- [x] **T19.4** Give the prompt guidance for every field the model generates
Files: `src/npc_engine/prompts/dialogue/system_v1.yaml` (Output rules, :308-337), and tests.
Spec: review §9 T9. Of the 6 fields the model generates, `facial_expression` and `mood_update` get
**zero** guidance. (`relation_deltas.fear` already has its line, `system_v1.yaml:319-321`.)
`facial_expression` reaches Unreal (DEC-298). Since T25.11 (DEC-356) the generation grammar **requires**
every authored field, so the model always emits these two, and the guidance for each now directly
shapes the emitted values.
- Add one line per field: the allowed values, sourced from the schema enum, and when to use each.
- Do not restate schema-enforced constraints (ISSUE-330).

RED anchor: a test fails today: every field of `DialogueGeneration` must be named in the Output rules.
Validation:
- the targeted pytest;
- `make check`.

Done when: the test passes and `make check` is green.
LOC: 0 non-test. ✅ AUTO (T19.4, 2026-11-19)

- [x] **T19.5** Resolve the tone band server-side: one system, not two (ISSUE-328, DEC-358)
Pre-approved: public-interface · owner 2026-10-21 · DEC-311
Files:
- `src/npc_engine/prompts/dialogue/system_v1.yaml` :36-51 (Rule 2), :269-281 (Rule 16), and the Rule 2
  cross-reference in Rule 13 (:239);
- `src/npc_engine/engines/relationship/standing.py` :43-86;
- `src/npc_engine/engines/dialogue/prompt_builder_standing.py`;
- `src/npc_engine/retrieval/context/context_slots.py` :159-161 (the `reputation` slot);
- `src/npc_engine/graph/reputation/reputation_queries.py` :62-90 (read only: `label` stays);
- tests.

Spec: DEC-358 (owner, 2026-11-16), resolving ISSUE-328 (open) and ISSUE-327 (closed). Two five-band tone
systems feed the prompt today: Rule 2 bands the faction reputation (`reputation_queries._standing_label`),
Rule 16 bands the personal edge (`derive_standing`, `standing.py:61`). Resolve **one** band server-side:
1. Start from `derive_standing(trust, fear, affection)`. With no edge, that is NEUTRAL (today
   `build_standing_line` emits nothing then).
2. Take the player's reputation with the NPC's own faction (`player_reputation` is already filtered to the
   NPC's factions, `reputation_queries.py:183`). With several, use the largest absolute `standing`; with
   none, there is no nudge.
3. `standing` ≥ 50 moves the band one step warmer; ≤ −50 one step colder; anything between leaves it.
   Order HOSTILE < WARY < NEUTRAL < FRIENDLY < ALLIED, clamped at both ends. Threshold on the raw
   `standing`, not on `label` (whose −50 falls in `unfriendly`, DEC-252).
4. The prompt receives exactly one band and one rule text: Rules 2 and 16 collapse into one rule.
5. `player_reputation[].label` stays in the API response (public contract; the UI reads it) but leaves the
   prompt.

RED anchor: tests fail today:
- unit tests for the resolver's nudge table: FRIENDLY + hostile → NEUTRAL, WARY + allied → NEUTRAL,
  NEUTRAL + allied → FRIENDLY, ALLIED + neutral → ALLIED, ALLIED + allied → ALLIED (clamp);
- a prompt test: the rendered prompt carries exactly one tone band, and no reputation band label.

Validation:
- the targeted pytest;
- `make check-api-contract`;
- `make check`.

Done when: the tests pass, ISSUE-328 is archived citing DEC-358, and `make check` is green.
LOC: about 0 to −20 non-test (a resolver added, one rule text and the label in the prompt removed). ✅ AUTO (T19.5, 2026-11-20)

- [x] **T20.1** Hash exactly the dialogue prompt's four inputs (DEC-307)
Files: `evals/_run_config_hashing.py` :25,148-167, `evals/run_config.py` :447,
`planning/DECISIONS.md` (a migration note), and tests.
Spec: DEC-307. `dialogue_prompt_hash` hashes every `*.yaml` under the prompts dir, so editing an unrelated
prompt breaks comparability (L12-14).
- Hash exactly four inputs: `system_v1`, `system_state_v1`, `moderation/content_ceiling_v1`, and
  `prompt.version` in `src/npc_engine/engines/dialogue/llm_config.yaml` (:14).
- The hash is not in `ComparabilityKey` (`evals/comparability.py:30-55`), so no baseline is orphaned (DEC-305).
- Write a short DECISIONS migration note: old recorded hashes will not reproduce.

This is the phase's last task: run `python scripts/check_loc_ratchet.py --update`.
RED anchor: unit tests fail today:
- editing an unrelated prompt YAML must not change the hash;
- editing `moderation/content_ceiling_v1.yaml` must change it.

Validation:
- `pytest tests/unit/evals -q`;
- `make check-evals-rules`;
- `make check`.

Done when:
- both tests pass;
- the migration note exists and cites DEC-307;
- `scripts/loc_baseline.txt` total equals the measured count;
- `make check` is green.

LOC: about +10 non-test. Phase T19 total ≈ −320. ✅ AUTO (T20.1, 2026-11-20)

---

# SPRINT 20 — Stop the tick and aborted turns from starving the player

**Self-contained goal:**
- the per-tick LLM caps hold;
- an aborted WS turn stops spending the model;
- first-turn latency is measured honestly against T7.5's 2x target, which was waived into this sprint (DEC-308).

### Phase T29

- [x] **T29.1a** Delete the dead political writers
Pre-approved: file-deletion · owner 2026-10-21 · DEC-311
Files:
- delete `src/npc_engine/graph/political/political_leverage_writer.py` (100);
- `political_title_writer.py` (130): delete `grant_title`, and its repository method if that has no caller;
- `political_agenda_writer.py` (111): keep `set_agenda_status`, delete `create_agenda` and `vote_on_agenda`;
- `src/npc_engine/graph/repositories/political_repository.py` :25;
- tests.

Spec: review §7.2. Only `set_agenda_status` is live (`agenda_engine.py:73`). Split from T29.1 (2026-11-19), so that
the Redis removal and its stack rebuild are a separate session.
RED anchor: `git grep -n "political_leverage_writer\|grant_title\|create_agenda\|vote_on_agenda" -- src` prints
lines today and must print none.
Validation:
- `pytest tests/unit/graph -q`;
- `make check-dead-surface`;
- `make check`.

Done when: the grep prints nothing and `make check` is green.
LOC: about −200 non-test (src). ✅ AUTO (T29.1a, 2026-11-20)

- [x] **T29.1b** Remove the unused Redis runtime
Pre-approved: file-deletion · owner 2026-10-21 · DEC-311
Files:
- delete `src/npc_engine/cache/redis_runtime.py` (68);
- `src/npc_engine/main.py` :108,174,235;
- `src/npc_engine/config.py` :118-120;
- `docker-compose.yml` :59-68;
- `pyproject.toml` :17;
- `.env.example` :17-19 and `src/npc_engine/.env.example` :22-24 (the `REDIS_*` lines);
- tests.

Spec: `redis_runtime` connects and closes, but nothing reads its client, and `REDIS_ENABLED=False` by default.
Removing an unused dependency is not a new dependency. Do not edit the eval-stack compose project's other services.
T29.1a and T29.1b fund T29.2-T29.4 (DEC-320).
RED anchor: `git grep -n "redis_runtime\|REDIS_" -- src pyproject.toml docker-compose.yml` prints lines today and
must print none.
Validation:
- `pytest tests/unit -q`;
- `make check-dead-surface`;
- `make check`;
- rebuild with `bash scripts/eval_stack_at.sh HEAD --reset`, which boots without Redis.

Done when:
- the grep prints nothing;
- the eval stack's `/health` returns 200 at this commit's sha;
- `make check` is green.

LOC: about −120 non-test (src). ✅ AUTO (T29.1b, 2026-11-20)

- [x] **T29.2a** Make the per-tick quest LLM cap hold
Files:
- `src/npc_engine/engines/quest_generation/tick_llm_budget.py` :31;
- `src/npc_engine/api/dependencies_engines/quest.py` :161;
- `src/npc_engine/scheduler/tick_scheduler.py` :544-569,640;
- `src/npc_engine/scheduler/tick_budget_guard.py`;
- tests.

Spec: review §4 records one tick making **14** quest LLM calls against `QUEST_TRIGGER_MAX_LLM_INVOCATIONS_PER_TICK=10`
(`config.py:60`) and `TICK_LLM_CALLS_PER_MINUTE_MAX=6` (`config.py:283`). The scheduler's guard is a
pre-check only (`tick_scheduler.py:544-562`).
- Find why `TickLLMBudget` let 14 through. A likely cause is a budget built per trigger rather than per tick.
- Make the cap a hard per-tick ceiling, checked per call.

The live measurement is T29.2b; this task needs no stack.
RED anchor: a unit test fails today: a tick whose quest triggers want 14 calls must make at most 10.
Validation:
- the targeted pytest;
- `make check`.

Done when: the test passes and `make check` is green.
LOC: about +25 non-test. ✅ AUTO (T29.2a, 2026-11-20)

- [x] **T29.2b** Measure the quest LLM cap on the stack, raw output committed
Files: a new `planning/evidence/T29.2_tick_calls.txt`; `planning/ISSUES.md` (only if the cap does not hold).
Spec: confirm T29.2a on a live tick.
1. Rebuild with `bash scripts/eval_stack_at.sh HEAD --reset && make eval-stack-seed`.
2. Capture `llm_backend_calls_total` (quest engine) from `/metrics`.
3. Run one `clock/advance`.
4. Capture it again, and commit both raw captures and the `/health` sha to the evidence file.

If the first tick made more than 10 quest calls, do not tick. Log an issue citing the evidence file, and halt
`blocked-prerequisite T29.2a <count>`.
RED anchor: `test -f planning/evidence/T29.2_tick_calls.txt` fails today.
Validation: the measurement, then `make check`.
Done when:
- the evidence file is committed and shows at most 10 quest calls on the first tick;
- `make check` is green.

LOC: 0 non-test. ✅ AUTO (T29.2b, 2026-11-20)

- [x] **T29.3** Stop generating after a WS client disconnects
Files: `src/npc_engine/api/routes/dialogue/dialogue_ws.py` :293,316-322, and tests.
Spec: review §4 shows 6 aborted WS turns still running their LLM calls (`llm_backend_calls_total` 11 → 26).
`handler.handle` is awaited inline (`:293`), and disconnect is detected only after `done` (`:316-322`).
- Run the handle as a task.
- Race it against `websocket.receive` for a disconnect.
- Cancel the task on disconnect.
- Release the slot exactly once. The slot-leak fix must hold (`dialogue_ws.py:51,328-329`).

RED anchor: a test fails today: with a stub handler that sleeps, a client disconnect must cancel it, and
the slot count must return to 0.
Validation:
- the targeted pytest;
- `make check`.

Done when: the test passes, the existing WS slot tests still pass, and `make check` is green.
LOC: about +30 non-test. ✅ AUTO (T29.3, 2026-11-20)

- [x] **T29.4** Measure first-turn latency against T7.5's 2x target, raw output committed
Files: a new `planning/evidence/T29.4_first_turn.txt`, `planning/DECISIONS.md`, and
`planning/ISSUES.md` (if over target).
Spec: DEC-308 waived T7.5, which measured 2.63x against a ≤2x target, into this theme.
1. Rebuild with `bash scripts/eval_stack_at.sh HEAD --reset && make eval-stack-seed`.
2. Measure the first dialogue turn after boot and the median of the next 4 turns.
3. Commit the raw timings.
4. **If the ratio is 2x or below:** add a DECISIONS note closing the waiver.
5. **If it is above 2x:** log an issue with the measurement. Do not tune constants to pass.

This is the phase's last task, and the queue's last task: run `python scripts/check_loc_ratchet.py --update`.
RED anchor: `test -f planning/evidence/T29.4_first_turn.txt` fails today.
Validation: the measurement, then `make check`.
Done when:
- the evidence file is committed with the `/health` sha and the five timings;
- either a DECISIONS note (2x or below) or an open issue (above 2x) cites it;
- `scripts/loc_baseline.txt` total equals the measured count;
- `make check` is green.

LOC: 0 non-test. Phase T29 total ≈ −265. ✅ AUTO (T29.4, 2026-11-21)

---

# SPRINT 21 — Audit-2026-11 deletion wave

**Self-contained goal:** demolish bodies from D08, D04, D09, D05, D14; leave the layout and harness
in the shape DEC-329 through DEC-351 specify. Runs after T22 (which retires `check-cited-reports`).

### Phase T30

Deletions first. T30.1 must come after T22.5 and T22.2 (which retire the citations check).

- [x] **T30.1** Delete committed eval report JSON files and `.bak` artefacts
Pre-approved: file-deletion · owner 2026-11-17 · DEC-351
Files: every file matching `evals/*/reports/*.json` and `evals/**/*.bak` (use `git ls-files evals/`).
Spec: DEC-351. 779 committed eval report JSON files and 14 `.bak` files are dead artefacts now that
`check-cited-reports` is retired in T22.2. D08-002.
RED anchor: `git ls-files evals/ | grep -E '\.bak$|/reports/.*\.json$'` prints files today and must print nothing.
Validation:
- the grep;
- `make check`.

Done when:
- the grep prints nothing;
- `make check` is green.

LOC: 0 non-test (JSON/bak, not counted by the .py ratchet). ✅ AUTO (T30.1, 2026-11-21)

- [x] **T30.2a** Delete the prelabel and label-import machinery
Pre-approved: file-deletion · owner 2026-11-17 · DEC-336
Files: delete `evals/prelabel_runner.py` (415), `evals/label_import.py` (279), `evals/label_import_errors.py` (95);
the `prelabel` and `label-import` targets in the `Makefile`; their tests.
Spec: DEC-336, D08-004. The single editable ground-truth file (`evals/calibration/labels_v1.jsonl`) makes these
modules redundant. Split from T30.2 on 2026-11-19. T30.2 was one ~2,000-line sweep, its RED anchor imported a
`calibration.prelabel` module that does not exist, and the machinery lives at the `evals/` root, not under
`evals/calibration/`.
- Delete a module only if nothing that survives imports it (`git grep -w <module> -- evals scripts src Makefile`).
  A module with a surviving importer stays, and the commit body names it.
- **Never write `evals/calibration/`.** It is frozen (DEC-316), and the driver resets any session that writes it.
  Its data artefacts are owner work O14.

RED anchor: `git ls-files evals/prelabel_runner.py evals/label_import.py evals/label_import_errors.py` prints three
paths today and must print none.
Validation:
- the `git ls-files` check;
- `pytest tests/unit/evals -q`;
- `make check`.

Done when: the `git ls-files` check prints nothing and `make check` is green.
LOC: about −790 non-test (evals). ✅ AUTO (T30.2a, 2026-11-21)

- [x] **T30.2b** Delete the adjudication machinery
Pre-approved: file-deletion · owner 2026-11-17 · DEC-336
Files: delete `evals/adjudicate.py` (237), `evals/adjudicate_console.py` (96), `evals/adjudication_yield.py` (292);
the `eval-adjudicate` and `adjudication-yield` targets in the `Makefile`; their tests.
Spec: as T30.2a, for adjudication. The same surviving-importer rule applies, and the same ban on writing
`evals/calibration/`.
RED anchor: `git ls-files evals/adjudicate.py evals/adjudicate_console.py evals/adjudication_yield.py` prints three
paths today and must print none.
Validation:
- the `git ls-files` check;
- `pytest tests/unit/evals -q`;
- `make check`.

Done when: the `git ls-files` check prints nothing and `make check` is green.
LOC: about −625 non-test (evals). ✅ AUTO (T30.2b, 2026-11-21)

- [x] **T30.2c** Delete the stratification machinery
Pre-approved: file-deletion · owner 2026-11-17 · DEC-336
Files: delete `evals/label_export_stratified.py` (168), `evals/label_export_strata.py` (64), and
`evals/raw_label_rows.py` (77) if only these import it; the `label-export-stratified` target in the `Makefile`;
their tests.
Spec: as T30.2a, for stratification. The same surviving-importer rule applies, and the same ban on writing
`evals/calibration/`. T36.6 moves whatever `label_*.py` survives.
RED anchor: `git ls-files evals/label_export_stratified.py evals/label_export_strata.py` prints two paths today and
must print none.
Validation:
- the `git ls-files` check;
- `pytest tests/unit/evals -q`;
- `make check`.

Done when:
- the `git ls-files` check prints nothing;
- `evals/calibration/labels_v1.jsonl` is unmodified (`git diff --quiet HEAD~3 -- evals/calibration/`);
- `make check` is green.

LOC: about −310 non-test (evals). ✅ AUTO (T30.2c, 2026-11-21)

- [x] **T30.3a** Delete the pure-passthrough `_svc` wrappers in `character/`, `economy/`, `gossip/`, `group/` and `intrigue/`
Pre-approved: public-interface · owner 2026-11-17 · DEC-341
Files: `src/npc_engine/graph/character/skill_service.py`, `character/trait_service.py`, `economy/item_service.py`,
`economy/owes_service.py`, `gossip/rumor_service.py`, `group/group_service.py`, `intrigue/secret_service.py`; their
callers under `src/npc_engine/api/routes/`; tests; `planning/PATTERNS.md`.
Spec: DEC-341, D04-src-graph-005. The wrappers are module-level `async def <reader>_svc(session, ...)` functions whose
body is `return await <reader>(session, ...)`. (T30.3's original anchor grepped `return self._svc.`, which matches
nothing.) This task covers 12 of the 23:
`get_skills_svc`, `get_characters_with_skill_svc`, `check_skill_threshold_svc`, `get_traits_svc`,
`get_items_for_character_svc`, `get_debts_for_character_svc`, `get_rumors_for_character_svc`, `get_rumor_tree_svc`,
`get_rumors_about_event_svc`, `get_groups_for_character_svc`, `get_members_svc`, `get_secrets_for_character_svc`.
- Point each caller at the underlying reader, then delete the wrapper.
- Keep a wrapper that transforms its arguments or result, and name it in the commit body.
- Add a one-line `_svc` narrowing-pattern note to `PATTERNS.md`.

RED anchor: `git grep -n "def [a-z_]*_svc(" -- src/npc_engine/graph/character src/npc_engine/graph/economy
src/npc_engine/graph/gossip src/npc_engine/graph/group src/npc_engine/graph/intrigue` prints 12 lines today. After
the task it prints only the wrappers kept as transformers.
Validation:
- the grep;
- `pytest tests/unit/graph tests/unit/api -q`;
- `make check`.

Done when: the grep meets the anchor and `make check` is green.
LOC: about −130 non-test (src). ✅ AUTO (T30.3a, 2026-11-22)

- [x] **T30.3b** Delete the pure-passthrough `_svc` wrappers in `knowledge/`, `location/`, `memory/`, `needs_goals/` and `political/`
Pre-approved: public-interface · owner 2026-11-17 · DEC-341
Files: `src/npc_engine/graph/knowledge/{belief,causality,witnessed}_service.py`,
`location/location_history_service.py`, `memory/memory_service.py`, `needs_goals/goal_service.py`,
`political/{pledge,treaty}_service.py`; their callers under `src/npc_engine/api/routes/`; tests.
Spec: as T30.3a, for the remaining 11: `get_beliefs_for_character_svc`, `get_consequence_chain_svc`,
`get_causes_svc`, `get_witnesses_of_event_svc`, `get_witnessed_by_svc`, `get_location_history_svc`,
`get_alibi_window_svc`, `get_memories_for_character_svc`, `get_goals_for_character_svc`,
`get_pledges_for_character_svc`, `get_active_treaties_svc`.
RED anchor: `git grep -n "def [a-z_]*_svc(" -- src/npc_engine/graph` prints the remaining wrappers today. After the
task it prints only the wrappers kept as transformers.
Validation:
- the grep;
- `pytest tests/unit/graph tests/unit/api -q`;
- `make check`.

Done when: the grep meets the anchor and `make check` is green.
LOC: about −120 non-test (src). ✅ AUTO (T30.3b, 2026-11-22)

- [x] **T30.4a** Census which API routes have a consumer, committed
Files: a new `planning/evidence/T30.4_route_census.txt`.
Spec: DEC-348, D09-011. Split from T30.4 (2026-11-19): the census and the deletions are separate sessions.
- For each route file under `src/npc_engine/api/routes/` (46 today), list its routes (method and path).
- For each route, list its consumers: string hits for the path in `demo_game/` runtime code (not tests and not
  `quickstart.py`), in `dashboard/` or `server_ui/`, and in `e2e/`.
- Mark each route **KEEP** if it has such a consumer, or is `/health`, `/readiness`, `GET /setup/*`, or one of the
  two dialogue transports. Mark every other route **DELETE**.
- `quickstart.py`, `make hello` and the e2e scenarios do not make a route KEEP; T30.4b repoints them.

Change no code.
RED anchor: `test -f planning/evidence/T30.4_route_census.txt` fails today.
Validation: `make check`.
Done when: the file is committed, with one line per route (`METHOD path  file  KEEP|DELETE  consumer-or-reason`).
LOC: 0 non-test. ✅ AUTO (T30.4a, 2026-11-22)

- [x] **T30.4b** Repoint quickstart, `make hello` and the e2e scenarios at KEEP routes
Pre-approved: public-interface · owner 2026-11-17 · DEC-348
Files: `demo_game/quickstart.py`; the `hello` target in the `Makefile`; e2e scenario files.
Spec: no caller may still use a route that T30.4a marked DELETE before T30.4c and T30.4d remove it. Rewrite each such
call to use a KEEP route.
RED anchor: grepping `demo_game/quickstart.py`, the `Makefile` and `e2e/` for each DELETE path in the census prints
lines today, and must print none.
Validation:
- the grep;
- `make hello` exits 0;
- `make check`.

Done when: the grep prints nothing, `make hello` reaches a live route, and `make check` is green.
LOC: about 0 non-test. ✅ AUTO (T30.4b, 2026-11-22)

- [x] **T30.4c** Delete the DELETE-marked routes in `admin/`, `dialogue/`, `economy/` and `faction_politics/`
Pre-approved: public-interface · owner 2026-11-17 · DEC-348
Files: the route files T30.4a marked DELETE under those four packages; their router registration; their tests.
Spec: delete each DELETE route. Delete a route file once none of its routes is KEEP. Do not delete anything marked
KEEP; if the census looks wrong, log an issue and keep the route.
RED anchor: `git ls-files` lists each to-be-deleted file today, and must not after.
Validation:
- `git ls-files src/npc_engine/api/routes/`;
- `pytest tests/unit/api -q`;
- `make check-api-contract`;
- `make check`.

Done when: each DELETE file in these packages is absent from `git ls-files`, and `make check` is green.
LOC: about −150 non-test (src). ✅ AUTO (T30.4c, 2026-11-22)

- [x] **T30.4d** Delete the DELETE-marked routes in `knowledge/`, `quest/`, `social/` and `world/`
Pre-approved: public-interface · owner 2026-11-17 · DEC-348
Files: the route files T30.4a marked DELETE under those four packages; their router registration; their tests.
Spec: as T30.4c.
RED anchor: `git ls-files` lists each to-be-deleted file today, and must not after.
Validation:
- `git ls-files src/npc_engine/api/routes/`;
- `make hello` exits 0;
- `pytest tests/unit/api -q`;
- `make check-api-contract`;
- `make check`.

Done when: each DELETE file in the census is absent from `git ls-files`, and `make check` is green.
LOC: about −150 non-test (src). ✅ AUTO (T30.4d, 2026-11-22)

- [x] **T30.5a** Rename `dashboard/` to `server_ui/`
Pre-approved: file-deletion · owner 2026-11-17 · DEC-329, DEC-343
Files: `git mv dashboard server_ui`; every reference that `git grep -l "dashboard/"` finds (the `Makefile`, e2e
scenarios, `docs/overview.md`, configs).
Spec: DEC-329, D05-002. `dashboard/` is misleading: it is the server-side UI. Split from T30.5 (2026-11-19).
RED anchor: `git ls-files dashboard/` prints paths today and must print nothing.
Validation:
- `git ls-files dashboard/` prints nothing, and `git ls-files server_ui/` prints files;
- `git grep -n "dashboard/" -- Makefile e2e docs scripts` prints nothing;
- `make check`.

Done when: both `git ls-files` checks hold and `make check` is green.
LOC: 0 non-test. ✅ AUTO (T30.5a, 2026-11-22)

- [x] **T30.5b** Merge the root `seeds/` into `demo_game/seeds/worlds/`
Pre-approved: file-deletion · owner 2026-11-17 · DEC-329, DEC-343
Files: root `seeds/` (move its contents to `demo_game/seeds/worlds/`, then delete the directory); the `Makefile`
targets `seed-tavern-world` and `seed-village-world`; e2e scenarios; `docs/overview.md`.
Spec: DEC-343, D05-006. Root `seeds/` duplicates the demo_game seeder location. `demo_game/seeds/` becomes the single
source for all seed data. Repoint every reference.
RED anchor: `git ls-files seeds/` prints paths today and must print nothing.
Validation:
- `git ls-files seeds/` prints nothing;
- `make seed-tavern-world` exits 0;
- `make check`.

Done when: `git ls-files seeds/` prints nothing and `make check` is green.
LOC: approximately 0 net non-test (Python files move from the out-of-scope root to in-scope `demo_game/`). ✅ AUTO (T30.5b, 2026-11-22)

- [x] **T30.6** Drop CLAUDE.md Programme Rules 8 and 9; add heuristic to PATTERNS.md; update LOC baseline
*Phase last.*
Pre-approved: (no code-approved class — CLAUDE.md and PATTERNS.md are docs)
Files: `planning/CLAUDE.md` (remove Rules 8 and 9 from Programme rules list);
`planning/PATTERNS.md` (add Rule 8 heuristic); `scripts/loc_baseline.txt`.
Spec: DEC-346. Rule 9 is redundant with `check-loc-ratchet`. Rule 8 has no gate (DEC-249). D06-012.
Programme rules shrink from nine to seven. Add to PATTERNS.md: "prefer deterministic over model; a model
call is a budget item, not a default."

This is the phase's last task: run `python scripts/check_loc_ratchet.py --update`.
RED anchor: `grep -c "Rule 8\|Rule 9" planning/CLAUDE.md` returns > 0 today and must return 0 after.
Validation:
- the grep;
- `python scripts/check_loc_ratchet.py --update`;
- `make check`.

Done when:
- the grep returns 0 for the Programme rules section;
- `scripts/loc_baseline.txt` total equals the measured count;
- `make check` is green.

LOC: 0 non-test. Phase T30 total ≈ −2,350. ✅ AUTO (T30.6, 2026-11-22)

---

# SPRINT 22 — Code quality: registries, type safety, 40-line correctness

**Self-contained goal:** self-registration for LLM and distortion backends; TickScheduler __init__ within
limits; per-engine prompt hashes; judged eval ground-truth layer rebuilt; 40-line gate counts AST
statements; per-folder README gate.

### Phase T31

- [x] **T31.1** LLM backend factory and distortion strategy registry use import-time self-registration
Files: `src/npc_engine/engines/llm/factory.py` and backend modules; distortion strategy modules;
`src/npc_engine/engines/gossip/distortion_strategy.py`; tests.
Spec: DEC-332. All three LLM backends register inside `factory.py`; `STRATEGY_REGISTRY` is a hardcoded
dict. D02-002, D02-003. Add `register()` in each backend/strategy module; make `factory.py` a pure
dispatcher.
RED anchor: a new test fails today: adding a stub backend by just defining and importing it (without
editing `factory.py`) does not make it available.
Validation:
- the targeted pytest;
- `make check`.

Done when:
- the test passes;
- `make check` is green.

LOC: about −100 non-test (src). ✅ AUTO (T31.1, 2026-11-25)

- [x] **T31.2a** An `EngineRegistry` dataclass collapses `TickScheduler.__init__`
Files: `src/npc_engine/scheduler/tick_scheduler.py`; a new `src/npc_engine/scheduler/engine_registry.py`; the
composition root that builds the scheduler (`main.py` / `api/dependencies*`); tests.
Spec: DEC-333, D02-001, D02-005. `TickScheduler.__init__` is 139 physical lines with 24+ Optional kwargs.
- Introduce an `EngineRegistry` dataclass holding the engines.
- `__init__` takes one `EngineRegistry`. The composition root builds it **explicitly** in this task; T31.2b adds
  self-registration.
- DEC-042 waives file size; it does not waive the 40-line function limit.

RED anchor: `python -c "from npc_engine.scheduler.tick_scheduler import TickScheduler; import ast, inspect; src=inspect.getsource(TickScheduler.__init__); stmts=len([n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.stmt)]); assert stmts < 40, stmts"` fails today.
Validation:
- the import-and-length check;
- `pytest tests/unit/scheduler -q`;
- `make check`.

Done when: `TickScheduler.__init__` has fewer than 40 AST statements and `make check` is green.
LOC: about −150 non-test (src). ✅ AUTO (T31.2a, 2026-11-25)

- [x] **T31.2b** Engines self-register into `EngineRegistry`
Files: `src/npc_engine/scheduler/engine_registry.py`; the engine modules (a `register()` call at import time); the
composition root; tests.
Spec: DEC-333, D02-006. Each engine type registers itself at import time, and the composition root's explicit
registry construction from T31.2a shrinks to imports.
RED anchor: a test fails today: defining and importing a stub engine module registers it, without editing the
composition root.
Validation:
- the targeted pytest;
- `pytest tests/unit/scheduler -q`;
- `make check`.

Done when: the test passes and `make check` is green.
LOC: about −50 non-test (src). ✅ AUTO (T31.2b, 2026-11-26)

- [x] **T31.3a** Compute and stamp per-engine prompt hashes
Files: the `src/npc_engine/` prompt-hash utilities; the eval runner or generation scripts that stamp
`npc_engine_hash`; the eval schema (if new fields are needed); tests.
Spec: DEC-334, D02-004. One monolithic hash orphans every eval on any prompt change.
- Compute one hash per engine subdirectory (`engines.dialogue_hash`, `engines.gossip_hash`, and so on).
- Stamp each eval case with its relevant hash, **alongside** the monolithic hash. T31.3b deletes the monolithic one.
- Never write `evals/generations/k3_73e6c36/` (frozen, DEC-316).

RED anchor: a test fails today: loading an eval case generated under `dialogue_hash=X` with a changed dialogue prompt
gives a stale-hash warning on that case, but not on gossip cases.
Validation:
- the targeted pytest;
- `make check`.

Done when: the test passes and `make check` is green.
LOC: about +30 non-test (evals). ✅ AUTO (T31.3a, 2026-11-26)

- [x] **T31.3b** Delete the monolithic `npc_engine_hash`
Files: every remaining reader and writer of `npc_engine_hash` in `src/`, `evals/` and `scripts/`; tests.
Spec: DEC-334. Migrate the remaining callers to the per-engine hashes from T31.3a, then delete the monolithic hash.
Recorded generations keep the field on disk, and readers ignore it. Never write `evals/generations/k3_73e6c36/`.
RED anchor: `git grep -n "npc_engine_hash" -- src evals/*.py scripts` prints lines today, and must print only a
tolerant reader that ignores the field (name it in the commit body).
Validation:
- the grep;
- `pytest tests/unit/evals -q`;
- `make check`.

Done when: the grep meets the anchor and `make check` is green.
LOC: about −80 non-test (evals). ✅ AUTO (T31.3b, 2026-11-26)

- [x] **T31.4a** One human-readable ground-truth file per judge
Files: a new `evals/ground_truth/<judge>.yaml` per judge; a test.
Spec: DEC-336, D08-004. Ground truth is `evals/calibration/labels_v1.jsonl` (393 owner and 354 Opus labels; each
record keeps its `labeller` field).
- Write one file per judge in `IN_SCOPE_SCORERS`. Each record holds the record id, player message, NPC output,
  criteria, label, labeller and note.
- The files live in `evals/ground_truth/`, **not** `evals/calibration/`, which is frozen (DEC-316): a session that
  writes there is reset by the driver.
- Read `labels_v1.jsonl` and never write it.

Split from T31.4 on 2026-11-19. T31.4 rebuilt the layer and ran every judge over every record in one session.
RED anchor: a test fails today: the per-judge files exist, and their record counts sum to the `labels_v1.jsonl`
count.
Validation:
- the targeted pytest;
- `make check`.

Done when: the test passes and `make check` is green.
LOC: about +40 non-test (evals). ✅ AUTO (T31.4a, 2026-11-26)

- [x] **T31.4b** `make check-judge-agreement`, proven on a fixture and a small live sample
Files: a new agreement script under `evals/`; the `check-judge-agreement` target in the `Makefile`; tests.
Spec: DEC-336.
- Re-run the current judges over the ground-truth records, and print per-judge agreement and Cohen's kappa. Reuse
  the kappa code in `evals/calibration.py`; do not write a second one (rule 7).
- Take `--judge <name>` and `--limit N` options.
- Refuse to run when the judge model is an Opus model.
- Unit-test the kappa and the report on a fixture of about 6 records with a stub judge.

RED anchor: `make check-judge-agreement` does not exist today.
Validation:
- the targeted pytest;
- on the rebuilt eval stack (`bash scripts/eval_stack_at.sh HEAD --reset && make eval-stack-seed`),
  `make check-judge-agreement ARGS="--limit 5"` exits 0 and prints kappa;
- `make check`.

Done when: the tests pass, the limited live run exits 0, and `make check` is green.
LOC: about +60 non-test (evals). ✅ AUTO (T31.4b, 2026-11-26)

- [x] **T31.4c** Verify and commit the owner-run judge-agreement evidence for `tone_judge`
Owner-run: `make judge-agreement-run` evidence: `planning/evidence/T31.4_agreement_tone_judge.txt`
Files: `planning/evidence/T31.4_agreement_tone_judge.txt`, written by the owner's run, never by this task.
Spec: DEC-336. The judge is `mixtral:8x7b` (26.4 GB on a 12 GB GPU, about 1.5 min per record on the CPU; 246 tone
records), so the owner runs it by hand with `make judge-agreement-run`, over one or more nights. It is never loop
work. The driver dispatches this task only once the evidence file exists and is tracked by git, and stops before
the session otherwise (the `Owner-run:` line above).
- **Do not launch the judge in any form**: not `make judge-agreement-run`, not `make check-judge-agreement`, not the
  script, not in the background.
- Read the file and check it records: agreement; Cohen's kappa, or "undefined"; `n_scored`; infra failures; and
  provenance: the git sha, the judge model name and its Ollama digest, the ground-truth YAML hash and the judge
  prompt hash. No stack `/health` sha: the judge talks to Ollama directly.
- If a field is missing, do not recompute or invent it: halt `blocked-prerequisite owner-run evidence incomplete
  <field>`.
- Commit the file if `git status` shows it modified, then tick.
- Do not tune the judge to raise kappa; O6 reviews the numbers.

RED anchor: `test -f planning/evidence/T31.4_agreement_tone_judge.txt` fails today.
Validation: the field check above, then `make check`.
Done when: the evidence file is committed with every field above, and `make check` is green.
LOC: 0 non-test. ✅ AUTO (T31.4c, 2026-11-26)

- [x] **T31.4d** Verify and commit the owner-run judge-agreement evidence for `affirms_judge` and `commits_judge`
Owner-run: `make judge-agreement-run` evidence: `planning/evidence/T31.4_agreement_affirms_judge.txt`, `planning/evidence/T31.4_agreement_commits_judge.txt`
Files: `planning/evidence/T31.4_agreement_affirms_judge.txt` and `planning/evidence/T31.4_agreement_commits_judge.txt`,
written by the owner's run, never by this task.
Spec: as T31.4c, for the other two in-scope judges (267 affirms and 111 commits records). The driver dispatches this
task only once both files exist and are tracked by git. Do not launch the judge in any form. Check each file for
the T31.4c fields, halt `blocked-prerequisite owner-run evidence incomplete <file> <field>` if one is missing,
commit a modified file, then tick. Do not tune the judge to raise kappa.
RED anchor: `test -f planning/evidence/T31.4_agreement_affirms_judge.txt` fails today.
Validation: the field check, then `make check`.
Done when: both evidence files are committed with every T31.4c field, and `make check` is green.
LOC: 0 non-test. ✅ AUTO (T31.4d, 2026-11-26)

- [x] **T31.5a** The 40-line gate counts AST statements
Files: `scripts/check_rules.py`; `scripts/rules_baseline.txt` (if rows resolve); `planning/CLAUDE.md` (the 40-line
rule description); tests.
Spec: DEC-335, D03-src-engines-007. Several orchestrator functions are 50-80 physical lines, but mostly docstrings.
Switch `check_rules.py` from physical-line to AST-statement counting, and update CLAUDE.md to match. Split from T31.5
(2026-11-19); the node-validator change is T31.5b.
RED anchor: a test fails today: a function of 15 AST statements but 42 physical lines (mostly docstring) triggers the
40-line gate.
Validation:
- the targeted pytest;
- `make check-rules`;
- `make check`.

Done when: the test passes and `make check` is green.
LOC: about 0 non-test. ✅ AUTO (T31.5a, 2026-11-26)

- [x] **T31.5b** An unknown node type raises instead of passing unvalidated
Pre-approved: public-interface · owner 2026-11-17 · DEC-342
Files: `src/npc_engine/type_registry/node_validator.py`; `src/npc_engine/utils/errors.py`; tests.
Spec: DEC-342, D04-src-core-006. `validate_node_write()` returns the payload unvalidated when the node type has no
registered model (`if model_cls is None: return props`). Raise `UnknownNodeTypeError` from `utils/errors.py` instead.
Its callers outside the module (`engines/events/event_handler.py`, `engines/quest/quest_engine_helpers.py`,
`engines/scheming/covert_event_factory.py`, `engines/scheming/scheme_advance_tick.py`) now see the raise; that
behaviour change is the pre-approved `public-interface` class.
RED anchor: a test fails today: `validate_node_write()` with an unregistered node type returns the props instead of
raising.
Validation:
- the targeted pytest;
- `make check`.

Done when: the test passes and `make check` is green.
LOC: about +10 non-test (src). ✅ AUTO (T31.5b, 2026-11-27)

- [x] **T31.6a** The `check-folder-readmes` gate, and READMEs for the code folders
Files: a new `scripts/check_folder_readmes.py`; the `check-folder-readmes` target in the `Makefile` (**not** yet in
`check`); tests; `README.md` in `src/`, `tests/`, `scripts/`, `evals/`, `demo_game/` and `docs/`.
Spec: DEC-353. No per-folder navigation docs exist. Each README is at most 30 lines: purpose, what belongs, what does
not, entry points, and where to read more. No file listings. The gate checks presence and the line cap for every
top-level folder; it states its own exclusions, each with a reason. Split from T31.6 (2026-11-19).
- **Folder set.** Derive the folders from `git ls-files` (the first path segment of every tracked file), never from
  the filesystem, so the result is the same in every checkout and worktree (untracked `.venv/`, `logs/` or build
  output must not appear).
- **Exclusions.** Exclude every hidden directory (a name starting with `.`): a README in `.github/` would be a CI
  edit, and `.claude/` holds the loop's own machinery.
RED anchor: `make check-folder-readmes` does not exist today.
Validation:
- the targeted pytest;
- `make check-folder-readmes` reports only folders outside this task's six;
- `make check`.

Done when: the six READMEs exist, the gate's tests pass, and `make check` is green.
LOC: about +80 non-test (scripts). ✅ AUTO (T31.6a, 2026-11-27)

- [x] **T31.6b** READMEs for the remaining top-level folders; the gate joins `make check`
Files: one `README.md` for each folder `make check-folder-readmes` still reports; the `Makefile` (add the gate to
`check`); `planning/CLAUDE.md` (name the convention).
Spec: DEC-353. Write the remaining READMEs for the layout that DEC-329 and T30.5 established, under T31.6a's rules.
Do not write `packaging/README.md`: T35.2 deletes `packaging/` (DEC-329). Add `packaging/` to the gate's exclusions,
with that reason; T35.2 deletes that exclusion when it removes the folder.
RED anchor: `make check-folder-readmes` exits non-zero today.
Validation:
- `make check-folder-readmes` exits 0;
- `make check`.

Done when: every top-level folder has a README of at most 30 lines, the gate is part of `make check`, and
`make check` is green.
LOC: 0 non-test. ✅ AUTO (T31.6b, 2026-11-27)

- [x] **T31.6c** Delete the eval, e2e and probe code that calls routes T30.4 deleted (ISSUE-398)
Pre-approved: file-deletion, public-interface · owner 2026-11-26 · DEC-370
Files (callers found 2026-11-26; re-run the grep below first and delete what it prints):
- reputation set/get-one: `evals/runner.py` (the `player_reputation_standing` seed step, ~240-248) and
  `evals/cases/reputation_dialogue_tone.yaml`, the one case that uses it; `evals/scenario_adapters.py` (the
  reputation-drift adapter, ~133-135); `e2e/scenarios/scenario_dialogue_reputation.py`,
  `e2e/scenarios/scenario_reputation_drift.py`;
- `GET /v1/admin/debug/retrieval` and `GET /v1/admin/debug/vector-store`: `evals/context_capture.py`,
  `evals/arm_probe_client.py` and the arm probe it feeds (`evals/arm_probe*.py`, `evals/mde.py` if nothing else
  imports it), `evals/engine_adapter.py` (~292-311), `scripts/probe_context_ceiling.py`, `scripts/probe_inner_life.py`,
  and `scripts/ceiling_baseline.py` with its `ceiling_baseline.json` (their last reader is `probe_context_ceiling.py`;
  T22.2 already deleted `check_ceiling_baseline.py`);
- every Makefile target, `scripts/evals_baseline.txt` / `scripts/rules_baseline.txt` row, docstring and test that
  names a deleted module; `planning/ISSUES.md` and `planning/archive/ISSUES_RESOLVED.md` (ISSUE-398).

Spec: DEC-370. The four routes stay deleted; delete their callers, and with each caller whatever exists only to feed
it (cases, scenarios, models, reports, gates, tests). Do **not** repoint a caller to the surviving reputation routes
(list standings, `POST …/adjust`): `e2e/scenarios/scenario_yaml_evals.py`, `scenario_llm_judge.py` and
`demo_game/client/_social.py` already use `…/adjust` and stay. Where a surviving module only reads an optional
field the deleted code filled (e.g. a transcript's retrieved-context items), keep the reader tolerant of old files
on disk and stop writing the field; never edit `evals/generations/` or `evals/calibration/` (DEC-316). Comments that
merely cite the old route as history may stay. Runs before T32.1c (which must then not list these callers) and
before T41.8 (fewer context-builder callers). Mark ISSUE-398 `[FIXED]` and move it to the archive.
RED anchor: `git grep -nE "[\"}]/v1/admin/debug/(retrieval|vector-store)|/reputation/\{(faction_id|FACTION_ID)\}\"" --
'evals/*.py' e2e scripts ':!*.txt'` prints 14 call sites today (string literals only, not docstrings or the live
`…/adjust` callers), and must print none.
Validation:
- the grep;
- `pytest tests/unit/evals tests/unit/scripts -q`;
- `make check`.

Done when: the grep prints no call site, ISSUE-398 is archived, and `make check` is green.
LOC: about −600 non-test (evals, scripts); state the measured delta in the commit body. ✅ AUTO (T31.6c, 2026-11-27)

- [x] **T31.7** Update LOC baseline — phase last
*Phase last.*
Files: `scripts/loc_baseline.txt`.

This is the phase's last task: run `python scripts/check_loc_ratchet.py --update`.
RED anchor: `python scripts/check_loc_ratchet.py` exits non-zero (total does not equal the last committed baseline).
Validation:
- `python scripts/check_loc_ratchet.py --update`;
- `make check`.

Done when:
- `scripts/loc_baseline.txt` total equals the measured count;
- `make check` is green.

LOC: 0 non-test. Phase T31 total ≈ −160. ✅ AUTO (T31.7, 2026-11-27)

---

# SPRINT 23 — API hardening: auth, response shape, and type contract

**Self-contained goal:** admin routes on a separate internal port; CORS disabled explicitly; every
response through OkEnvelope; openapi.json committed; dependency_singletons.py dissolved; Settings-driven
YAML paths.

### Phase T32

- [x] **T32.1a** A second ASGI app serves the admin routes on `ADMIN_PORT`, in the same process
Files: `src/npc_engine/api/router_registry.py` (an admin-app builder that registers `_register_admin_routers`);
`src/npc_engine/main.py`; a new `src/npc_engine/serve.py` (the process entry point running both servers);
`src/npc_engine/config.py` (new `ADMIN_PORT` setting, default 8081); `Dockerfile` (`EXPOSE 8081`, and `CMD` runs
`python -m npc_engine.serve`); `docs/API.md`; tests.
Spec: DEC-330, D01-004. Admin routes share the main port; a misconfigured proxy exposes them. Split from T32.1 on
2026-11-26 into T32.1a-d; run them in order.
- Build a second `FastAPI` app holding the admin routers. Run it in the **same process** as the public app: one
  `uvicorn.Server` per app under one event loop, the admin app reading the public app's `app.state` and running no
  lifespan of its own. Two processes would each start a tick scheduler and hold separate caches, metrics and engine
  status, so the admin routes would read a different engine.
- The admin routes **stay on the public app in this task** too, so every caller keeps working until T32.1c repoints
  it. T32.1d2 removes them from the public app. The public `openapi()` is unchanged, so `check-api-contract` stays
  green here.

RED anchor: a test fails today: a `TestClient` on the admin app returns 200 for an admin route (for example
`GET /v1/admin/system/engines` with an admin key), and `Settings().ADMIN_PORT == 8081`.
Validation:
- the targeted pytest;
- `make check`.

Done when:
- the test passes, and `grep -n "npc_engine.serve" Dockerfile` prints the `CMD` line;
- `make check` is green.

LOC: about +40 non-test (src). ✅ AUTO (T32.1a, 2026-11-27)

- [x] **T32.1b** Publish the admin port, loopback only, in the dev and eval stacks
Files: `docker-compose.yml` (the `app` `ports:` list, and the reverse-proxy header comment at :21-28);
`docker-compose.eval.yml` (the `app` `ports: !override` list); the `Makefile` (`EVAL_ADMIN_URL`); `docs/API.md`.
Spec: DEC-330. Runs after T32.1a.
- Dev stack: add `"127.0.0.1:8081:8081"` beside `127.0.0.1:8000:8000` (`docker-compose.yml:69-70`).
- Eval stack: add a distinct host port, `"127.0.0.1:8091:8081"`, beside `127.0.0.1:8001:8000`
  (`docker-compose.eval.yml:66-68`), so both stacks can run at once.
- `Makefile`: add `EVAL_ADMIN_URL ?= http://localhost:8091` beside `EVAL_BASE_URL` (:113).
- Never bind 8081 to `0.0.0.0`. Rewrite the header comment: the proxy exposes 8000 only, and admin traffic never
  reaches it.

RED anchor: `grep -n "8081" docker-compose.yml docker-compose.eval.yml` prints nothing today.
Validation:
- the grep prints one `127.0.0.1:` mapping per file;
- rebuild with `bash scripts/eval_stack_at.sh HEAD --reset && make eval-stack-seed`; halt
  `blocked-prerequisite eval-stack <cause>` if Docker is down or the stack does not boot;
- `curl -s -o /dev/null -w "%{http_code}" -H "Authorization: Bearer $API_KEY" http://localhost:8091/v1/admin/system/engines`
  prints 200;
- `make check`.

Done when: both compose files carry the loopback mapping, the curl prints 200 against the eval stack at this
commit's sha, and `make check` is green.
LOC: 0 non-test. ✅ AUTO (T32.1b, 2026-11-27)

- [x] **T32.1c** Every admin-route caller uses an admin base URL
Pre-approved: public-interface · owner 2026-11-17 · DEC-330
Files: the list below, from `git grep -lE "^[^#]*(_ADMIN\b|[\"'f{}]/v1/admin|ADMIN_PREFIX)" -- e2e evals scripts
demo_game src ':!*/tests/*' ':!evals/cases'` on 2026-11-26, plus the settings and Makefile lines that feed them:
- `demo_game/config.py` (new `NPC_ADMIN_URL`, default `http://localhost:8081`); `demo_game/client/_base.py`;
  `demo_game/client/_clock.py`, `_knowledge.py`, `_quest.py`, `_social.py`; `demo_game/beats/determinism_beat.py`;
  `demo_game/runners/run_scenes.py`;
- `src/npc_engine/data/api_seeder.py` and `src/npc_engine/data/seed_http.py` (an `--admin-url` argument);
- `evals/anti_hallucination_runner.py`, `evals/engine_adapter.py`, `evals/runner.py`,
  `evals/scenario_adapter_utils.py`, `evals/scenario_adapters.py`, `evals/scenario_adapters_extra.py` (whatever of
  these T31.6c leaves);
- `e2e/scripts/faction_setup.py`, `e2e/scripts/gateway_smoke.py`, `e2e/scripts/measure_reset_fidelity.py`, and the
  `e2e/scenarios/scenario_*.py` files the grep prints (28 before T31.6c deleted two);
- `scripts/bench_nfr.py`;
- not the callers T31.6c deleted (`evals/arm_probe_client.py`, `evals/context_capture.py`,
  `scripts/probe_context_ceiling.py`, `scripts/probe_inner_life.py`, the two reputation scenarios, DEC-370): if the
  grep still prints one, T31.6c is not done; halt `blocked-prerequisite T31.6c`;
- the `Makefile` (`demo-run-live`, `seed-api` and any other target running the above pass the admin URL,
  defaulting to `$(EVAL_ADMIN_URL)` for the eval stack);
- the tests of those modules.

Spec: DEC-330. Runs after T32.1b. Each caller builds `/v1/admin/...` URLs from an admin base URL, read from
`NPC_ADMIN_URL` (default `http://localhost:8081`), never from the public base URL. Keep it one setting or constant
per tree: `demo_game/config.py`, `evals/scenario_adapter_utils.py` (`ADMIN_PREFIX`), and one module constant per e2e
file (an absolute URL works on an `httpx.Client` that has a `base_url`). The admin routes are still on the public
app (T32.1a), so nothing breaks mid-task. `src/npc_engine/auth/`, `config.py` and `config_validators.py` match the
grep only because they name the admin scope, not a URL; they stay.
RED anchor: a test fails today: `EngineClient` built with `admin_url="http://admin.test"` sends
`GET /v1/admin/system/events` to `http://admin.test`, not to its `base_url`.
Validation:
- `pytest tests/unit -q -k "client or runner or adapter or probe or seed"`;
- `make test-demo`;
- rebuild the eval stack (as in T32.1b), then `make demo-run-live` against it passes;
- `make check`.

Done when: every file above reads the admin URL, `make demo-run-live` passes against the eval stack at this
commit's sha, and `make check` is green.
LOC: about +15 non-test. ✅ AUTO (T32.1c, 2026-11-27)

- [x] **T32.1d1** The admin app also serves the dashboard, and tests reach admin routes through it
Pre-approved: public-interface · owner 2026-11-17 · DEC-330, DEC-348
Files: `src/npc_engine/api/router_registry.py` (`build_admin_app`); the tests that send a request to an admin route
or `/server_ui` through the public app (`git grep -l "v1/admin\|server_ui" -- tests demo_game/tests` lists 25 files
on 2026-11-27; about ten send requests, the rest only name a path), except the two conformance tests T32.1d2 changes.
Deps: T32.1c, T32.5a
Spec: DEC-330; DEC-348 (a dashboard-only route lives on the internal admin port). Runs after T32.1c. Split from T32.1d
on 2026-11-27, after one session doing all of it timed out at the 5400 s cap. This half is **additive**: the public
app keeps every route, so each step stays green.
- In `build_admin_app`, also call `register_dashboard` and mount the three `/v1/graph/*` routes the dashboard calls
  (`GET /v1/graph/nodes/{node_type}`, `GET /v1/graph/edges/{edge_type}`, `POST /v1/graph/nodes/{node_type}`;
  `server_ui/js/api.js:69-71`). They stay on the public app as well, because `demo_game/client/_graph.py` uses them.
  `server_ui/js/api.js` calls relative paths, so served from the admin app it needs no edit.
- Point each test that sends a request to an admin route or `/server_ui` at the admin app (a `TestClient` on
  `build_admin_app(settings)`). A file that only names the path (a fixture, a base URL, a `.jsonl` row) needs no edit.
- Leave `tests/unit/conformance/test_typed_payload_contract.py` and `tests/unit/conformance/test_v1_route_versioning.py`
  alone: they walk the public app's routes and change with the removal in T32.1d2.
- Do not touch `contracts/openapi_v1.json`: the public `openapi()` is unchanged.

RED anchor: a test fails today: a `TestClient` on `build_admin_app(Settings())` gets 200 for `GET /server_ui/`.
Validation:
- the targeted pytest;
- `pytest tests/unit/api tests/unit/engines -q`;
- `make test-demo`;
- `make check`.

Done when: the admin app serves `/server_ui` and the dashboard's three graph routes in test, no test outside the two
conformance files sends an admin or `/server_ui` request to the public app, and `make check` is green.
LOC: about +5 non-test (src). ✅ AUTO (T32.1d1, 2026-12-02)

- [x] **T32.1d2a** Every live caller reaches admin routes through the admin URL
Pre-approved: public-interface · owner 2026-11-17 · DEC-330, DEC-348
Files: `demo_game/seeds/seed.py` (the `__main__` block); `Makefile` (`eval-stack-seed`);
`tests/integration/test_engine_census_does_work.py`; `tests/integration/test_revived_engines_do_work.py`.
Deps: T32.1d1
Spec: DEC-330; DEC-348. Split from T32.1d2 on 2026-12-03 (ISSUE-406): that session finished the code in about an
hour, then spent the rest of the 5400 s cap debugging a red `make demo-run-live`. That red (REMEMBER, DETERMINISM)
was the pillar transcript missing admin-client calls; 89fa62b2 fixed it and the live run is green on the tip. Its diff is the stash
`loop-timeout T32.1d2 2026-12-02 10:57:19` (`git stash list`); reuse it, do not redo it. This half is **additive**:
the public app still serves every admin route, so a red live check here is not caused by the removal.
- `seed.py` `__main__`: today it builds `EngineClient(base_url, api_key)` with no `admin_url`, so its admin calls
  ride the public client and break once T32.1d2b removes them. `DemoConfig` is a pydantic `BaseSettings` and
  already reads `NPC_*` from the environment: replace the two `os.environ.get` lines with one
  `cfg = get_demo_config()` and pass `admin_url=cfg.NPC_ADMIN_URL`; drop the now-unused `import os`.
- `Makefile` `eval-stack-seed`: pass `NPC_ADMIN_URL=$(EVAL_ADMIN_URL)` as `demo-run-live` already does.
- The two integration tests: read `EVAL_ADMIN_URL` (default `http://localhost:8091`) for `/v1/admin/system/engines`.

RED anchor: `grep -n "admin_url" demo_game/seeds/seed.py` prints nothing today.
Validation:
- `pytest tests/unit -q -k "seed or client"`; `make test-demo`;
- `bash scripts/eval_stack_at.sh HEAD --reset`, `make eval-stack-seed`, then `make demo-run-live`.
- **Time box.** If a pillar is red, run it once more on a fresh `--reset` stack. Still red: rebuild at T32.1d1's
  sha and run it there. Red there too means a pre-existing fault, not this task: revert nothing, commit the change,
  and halt `blocked-prerequisite eval-stack demo-run-live red at T32.1d1 (<pillars>)`. Never debug a pillar here.
- `make check-fast`.

Done when: the seeder and both integration tests address admin routes through the admin URL, and
`make demo-run-live` is green (or the halt above names a pre-existing red).
LOC: about −2 non-test (demo_game). ✅ AUTO (T32.1d2a, 2026-12-03)

- [x] **T32.1d2b** Admin routes and the dashboard leave the public app
Pre-approved: public-interface · owner 2026-11-17 · DEC-330, DEC-348
Files: `src/npc_engine/api/router_registry.py` (`register_routers`); `contracts/openapi_v1.json` (re-recorded with
`python scripts/check_api_contract.py --update`); `docs/API.md`; `docs/API_STABILITY.md`;
`tests/unit/conformance/test_typed_payload_contract.py`; `tests/unit/conformance/test_v1_route_versioning.py`;
`tests/unit/conformance/test_demo_raw_paths_are_mounted.py`; any unit test T32.1d1 missed that the removal turns red.
Deps: T32.1d2a
Spec: DEC-330; DEC-348. Split from T32.1d2 on 2026-12-03 (ISSUE-406); the stash named in T32.1d2a holds a finished
version of these files: reuse it. T32.1d2a proved every live caller already uses the admin URL, so this half is
unit-validated only and does **not** use the eval stack.
- Stop calling `_register_admin_routers` and `register_dashboard` from `register_routers`: they run on the admin app
  only. The three `/v1/graph/*` routes stay on the public app. Keep the docstring change to one line (LOC headroom
  is 0).
- Make the two conformance tests expect no `/v1/admin` and no `/server_ui` route on the public app;
  `test_demo_raw_paths_are_mounted.py` checks the demo's raw admin paths against `build_admin_app`.
- Fix any other unit test the removal turns red the same way as T32.1d1, and name each one in the commit body.
- 8081 stays loopback-only (T32.1b); the reverse proxy never exposes it.
- Removing the admin routes from the public `openapi()` is a deliberate contract break: re-record the baseline
  with `--update` in this commit, and name the removed paths in the commit body.

RED anchor: a test fails today: a `TestClient` on the public app gets 404 for `GET /v1/admin/system/engines` and
for `GET /server_ui/`.
Validation:
- the targeted pytest; `pytest tests/unit/api tests/unit/conformance -q`; `make test-demo`;
- `python scripts/check_api_contract.py --update`, then `make check-api-contract`;
- `make check-fast`.

Done when:
- admin routes and `/server_ui` answer only on the admin app in test, and the test passes;
- `contracts/openapi_v1.json` lists no `/v1/admin` path;
- `make check-fast` is green (the integrator's slow tier runs `make check` and the integration tests).

LOC: about −1 non-test (src). ✅ AUTO (T32.1d2b, 2026-12-03)

- [x] **T32.2** Add `CORS_ENABLED=false` to Settings; document server-to-server constraint
Files: `src/npc_engine/config.py`; `src/npc_engine/main.py` (conditional CORSMiddleware);
`docs/API.md`.
Deps: T32.5b
Spec: DEC-331. CORS is not configured. D01-006. Add `CORS_ENABLED=false`; add conditional
`CORSMiddleware` only when `CORS_ENABLED=true`. Document: "API is server-to-server only."
RED anchor: `grep -n "CORS_ENABLED" src/npc_engine/config.py` prints nothing today.
Validation:
- the grep finds the setting;
- `make check`.

Done when:
- `Settings.CORS_ENABLED` exists with default `false`;
- `docs/API.md` names the constraint;
- `make check` is green.

LOC: about +20 non-test (src). ✅ AUTO (T32.2, 2026-12-03)

- [x] **T32.3a** An envelope conformance test, with the current offenders allowlisted
Pre-approved: public-interface · owner 2026-11-17 · DEC-337
Files: a new conformance test under `tests/unit/api/`; `docs/API.md` (the canonical shape).
Deps: T32.1d2
Spec: DEC-337, D09-003. Three inconsistent response patterns exist. Split from T32.3 (2026-11-19).
- The test walks `app.routes` (HTTP, not WebSocket), and asserts that each route's response model is
  `OkEnvelope[...]` (`api/helpers/route_helpers.py`), unless the route is in an `ENVELOPE_ALLOWLIST` inside the test.
- Commit the allowlist with exactly today's offenders. T32.3b1-T32.3b3 and T32.3c empty it.
- Write the canonical shape into `docs/API.md`.

Change no route.
RED anchor: the conformance test, run with an empty allowlist, fails today and lists the offending routes.
Validation:
- `pytest tests/unit/api -q`;
- `make check`.

Done when: the test passes with the committed allowlist, `docs/API.md` states the shape, and `make check` is green.
LOC: 0 non-test. ✅ AUTO (T32.3a, 2026-12-03)

- [x] **T32.3b1** Envelope `GET /v1/dialogue/pending`, `GET /v1/npc/{npc_id}/emotion`, and any allowlisted `admin/` or `economy/` route
Pre-approved: public-interface · owner 2026-11-17 · DEC-337
Files: `src/npc_engine/api/routes/dialogue/dialogue.py` (`get_pending_intents`);
`src/npc_engine/api/routes/dialogue/npc_state.py`; any allowlisted route file under `admin/` or `economy/` (none on
2026-11-27); their tests; their consumers; the allowlist; `contracts/openapi_v1.json` (re-recorded with
`python scripts/check_api_contract.py --update`).
Deps: T32.3a, T32.1d2, T32.5a
Spec: DEC-337. Split from T32.3b on 2026-11-27: about 33 files read `POST /v1/dialogue`'s fields, as many as the
T32.1d session that timed out at the 5400 s cap, so that route gets T32.3b2 and T32.3b3 to itself. Wrap each bare
response in `OkEnvelope`, delete the custom response wrapper it replaced, and remove the route from
`ENVELOPE_ALLOWLIST`. Find each route's consumers with `git grep -n "<route path>" -- demo_game e2e evals scripts
server_ui` and move their field reads under `data`. Enveloping moves every response field, which
`check-api-contract` reads as a break: re-record the baseline with `--update` in the same commit, and name the
re-shaped routes in the commit body (DEC-337 is the approval).
RED anchor: the allowlist names these routes today, and must not.
Validation:
- `pytest tests/unit/api -q`;
- `make test-demo`;
- `python scripts/check_api_contract.py --update`, then `make check-api-contract`;
- `make check`.

Done when: the allowlist names none of these routes and no route in `admin/` or `economy/`, and `make check` is green.
LOC: about −10 non-test (src). ✅ AUTO (T32.3b1, 2026-12-03)

- [x] **T32.3b2** Envelope `POST /v1/dialogue` in the engine and the demo game
Pre-approved: public-interface · owner 2026-11-17 · DEC-337
Files: `src/npc_engine/api/routes/dialogue/dialogue.py` (`dialogue`) and the custom response wrapper it replaces; the
allowlist; the unit and integration tests that read its fields
(`git grep -lE '\["(npc_response|relation_deltas|learned_facts|memories_recalled|facial_expression)"\]' -- tests`,
14 files on 2026-11-27); the `demo_game/` readers (`demo_game/client/_social.py`, `demo_game/quickstart.py:236`,
`demo_game/runners/`, `demo_game/beats/`) and their tests; `contracts/openapi_v1.json` (re-recorded with
`python scripts/check_api_contract.py --update`).
Deps: T32.3b1
Spec: DEC-337. As T32.3b1, for `POST /v1/dialogue`. The `evals/`, `e2e/` and `scripts/` readers are T32.3b3, the next
task. They only talk to a live stack, which `make check` never drives, so they read the old shape for one task: do
not edit them here. If a `make check` test does drive one of them against the real app, move that reader here and
name it in the commit body. Re-record the contract in this commit and name the route in the commit body.
RED anchor: the allowlist names `POST /v1/dialogue` today, and must not.
Validation:
- `pytest tests/unit/api tests/unit/engines -q`;
- `make test-demo`;
- `python scripts/check_api_contract.py --update`, then `make check-api-contract`;
- `make check`.

Done when: the allowlist does not name `POST /v1/dialogue`, `make test-demo` passes, and `make check` is green.
LOC: about −20 non-test (src). ✅ AUTO (T32.3b2, 2026-12-03)

- [x] **T32.3b3** The `evals/`, `e2e/` and `scripts/` readers of `POST /v1/dialogue` read under `data`
Pre-approved: public-interface · owner 2026-11-17 · DEC-337
Files: on 2026-11-26: `evals/runner.py:133`, `evals/anti_hallucination_runner.py:230`,
`evals/generation_collection.py:66`, `evals/scenario_adapters.py:85,90`, `evals/scenario_adapters_extra.py:53`;
`e2e/scripts/measure_reset_fidelity.py:198`; the e2e scenarios that post to it (`scenario_demo_video.py:283`,
`scenario_demo_game_judge.py:95` and the rest of `git grep -ln '"/v1/dialogue"' -- e2e/scenarios`); any reader under
`scripts/` (`git grep -ln "v1/dialogue" -- scripts`); their unit tests.
Deps: T32.3b2
Spec: DEC-337. Runs after T32.3b2, which re-shaped the response. Move each field read of a live `POST /v1/dialogue`
response under `data`, and switch the stubbed responses in their unit tests to the enveloped shape. Records already
on disk (`.jsonl`, transcripts, frozen generations) keep their shape: change only code that parses a live HTTP
response.
RED anchor: a unit test fails today: `evals/runner.py`'s dialogue call, fed an `OkEnvelope`-shaped response, does
not return the NPC's reply.
Validation:
- `pytest tests/unit/evals -q -k "runner or adapter or collection"`;
- `make check`.

Done when: every listed reader reads under `data`, and `make check` is green.
LOC: about 0 non-test. ✅ AUTO (T32.3b3, 2026-12-04)

- [x] **T32.3c** Envelope the remaining allowlisted routes and delete the allowlist
Pre-approved: public-interface · owner 2026-11-17 · DEC-337
Files: the remaining allowlisted route files; their tests; the matching `demo_game/` client methods; the conformance
test; `contracts/openapi_v1.json` (re-recorded with `python scripts/check_api_contract.py --update`); every other
consumer in `demo_game/`, `e2e/`, `evals/` and `scripts/` that parses a re-shaped response.
Deps: T32.3b3
Spec: as T32.3b1, for every remaining route, including finding each route's consumers with `git grep` and
re-recording the contract baseline in the same commit. Then delete `ENVELOPE_ALLOWLIST`.
RED anchor: `ENVELOPE_ALLOWLIST` is non-empty today.
Validation:
- `pytest tests/unit/api tests/unit/evals -q`;
- `make test-demo`;
- `python scripts/check_api_contract.py --update`, then `make check-api-contract`;
- `make check`.

Done when: every HTTP route returns `{"ok": bool, "data": T | null, "error": str | null}`, the allowlist is gone, and
`make check` is green.
LOC: about −40 non-test (src). ✅ AUTO (T32.3c, 2026-12-04)

- [x] **T32.4** Generate and commit `contracts/openapi.json`; add `make generate-openapi` target
Files: `contracts/openapi.json` (generated, committed); `Makefile` (`generate-openapi` target); tests
(verify file exists and parses as valid JSON).
Deps: T32.1d2, T32.3c
Spec: DEC-338. No `contracts/openapi.json` is checked in. D09-004. Generate via FastAPI's `openapi()`
method; commit the output. Coexists with `contracts/openapi_v1.json` (DEC-324, T26.2).
- **One dump path (rule 7).** `scripts/check_api_contract.py` already writes a raw `app.openapi()` dump and takes
  `--baseline`. The target is `python scripts/check_api_contract.py --update --baseline contracts/openapi.json`; do
  not write a second dump script. It dumps `create_app()` under the gate's pinned env, which after T32.1d2 is the
  public app only, so the file never lists `/v1/admin`.
RED anchor: `git ls-files contracts/openapi.json` prints nothing today.
Validation:
- `make generate-openapi` exits 0 and writes `contracts/openapi.json`;
- `python -c "import json; json.load(open('contracts/openapi.json'))"` exits 0;
- `make check`.

Done when:
- `git ls-files contracts/openapi.json` prints the path;
- the file parses as valid JSON;
- `make check` is green.

LOC: 0 non-test. ✅ AUTO (T32.4, 2026-12-04)

- [x] **T32.5a** Route modules stop importing `dependency_singletons`
Pre-approved: public-interface · owner 2026-11-17 · DEC-350
Files: the route modules under `src/npc_engine/api/routes/` that import `dependency_singletons` (8 on 2026-11-26,
after T30.4 deleted routes);
`src/npc_engine/api/dependencies*.py` (any `Depends()` provider they need); tests.
Deps: T30.4
Spec: DEC-350, D04-src-api-002. `dependency_singletons.py` is a module-level mutable state bag. Replace each route's
use of it with an inline FastAPI `Depends()`. Split from T32.5 (2026-11-19); 27 files under `src/` import it on
2026-11-26.
RED anchor: `git grep -l "dependency_singletons" -- src/npc_engine/api/routes` prints files today and must print none.
Validation:
- the grep;
- `pytest tests/unit/api -q`;
- `make check`.

Done when: the grep prints nothing and `make check` is green.
LOC: about −50 non-test (src). ✅ AUTO (T32.5a, 2026-12-03)

- [x] **T32.5b** Dissolve `dependency_singletons.py`
Pre-approved: file-deletion, public-interface · owner 2026-11-17 · DEC-350
Files: `src/npc_engine/api/dependency_singletons.py` (delete); its remaining importers (`api/dependencies*.py`,
`api/dependencies_advanced/`, `api/dependencies_engines/`, `main.py`, `scheduler/tick_scheduler.py`); the docstrings
that name it under `engines/`, `graph/` and `retrieval/`; tests.
Deps: T32.5a
Spec: DEC-350. Move what the remaining importers need into `Depends()` providers or the composition root, then
delete the file.
RED anchor: `git ls-files src/npc_engine/api/dependency_singletons.py` prints a path today and must print nothing.
Validation:
- the `git ls-files` check;
- `git grep -n "dependency_singletons" -- src` prints nothing;
- `pytest tests/unit/api -q`;
- `make check`.

Done when: both checks print nothing and `make check` is green.
LOC: about −100 non-test (src). ✅ AUTO (T32.5b, 2026-12-03)

- [x] **T32.6** Settings-driven paths for distortion YAML and quest template dir
Files: `src/npc_engine/config.py`; `src/npc_engine/engines/gossip/strategies/prefix_loader.py` :32;
`src/npc_engine/api/dependencies_engines/quest.py` :138–139; tests.
Deps: T32.5b, T32.2
Spec: DEC-352. `prefix_loader.py:32` and `quest.py:138–139` have hardcoded paths. D11-006, D11-007.
Add `Settings.distortion_yaml_path` and `Settings.quest_template_dir`; replace hardcoded paths with
settings lookups. The files themselves can then be moved freely in a separate layout commit.
RED anchor: `grep -n '"distortion.yaml"' src/npc_engine/engines/gossip/strategies/prefix_loader.py`
prints a line today and must print nothing after.
Validation:
- the grep;
- `pytest tests/unit/engines -q`;
- `make check`.

Done when:
- both greps print nothing;
- the settings fields exist;
- `make check` is green.

LOC: about +30 non-test (src). ✅ AUTO (T32.6, 2026-12-03)

- [x] **T32.7** Update LOC baseline — phase last
*Phase last.*
Files: `scripts/loc_baseline.txt`.
Deps: T32.1a, T32.1b, T32.1c, T32.1d1, T32.1d2, T32.2, T32.3a, T32.3b1, T32.3b2, T32.3b3, T32.3c, T32.4, T32.5a, T32.5b, T32.6

This is the phase's last task: run `python scripts/check_loc_ratchet.py --update`.
RED anchor: `python scripts/check_loc_ratchet.py` exits non-zero (total does not equal the last committed baseline).
Validation:
- `python scripts/check_loc_ratchet.py --update`;
- `make check`.

Done when:
- `scripts/loc_baseline.txt` total equals the measured count;
- `make check` is green.

LOC: 0 non-test. Phase T32 total ≈ −130. ✅ AUTO (T32.7, 2026-12-04)

---

# SPRINT 24 — Infrastructure: dedup, test isolation, uv lock, and licensing

**Self-contained goal:** scheduler-level tick/engine dedup; transaction-rollback test fixture; uv
replaces pip/venv everywhere coherent; LICENSE file and SPDX identifier added.

### Phase T33

- [x] **T33.1** Scheduler-level `(tick, engine)` dedup via `IdempotencyService`
Files: `src/npc_engine/scheduler/tick_scheduler.py` or the dispatcher that runs engines;
`src/npc_engine/engines/idempotency/service.py`; tests.
Deps: T32.5b
Spec: DEC-339. 14 non-interval tick engines have no dedup; a retried range may apply effects twice.
D10-tick-002, D10-tick-003. After each engine finishes a tick, record
`(tick, engine)` with `IdempotencyService`. On retry, skip already-recorded pairs. Note: ISSUE-390
tracks the gap (engine crash before the pair is recorded); do not over-engineer for it here.
DEC-362: `IdempotencyService` becomes the only tick-dedup store, and T41.3 deletes `TickLease` afterwards. Do not
read or extend `TickLeaseRepository` here. Add a second test: two workers racing on the same `(tick, engine)` pair,
where exactly one claims it, and a claim left pending past its timeout becomes claimable again (the lease TTL's job).
If `IdempotencyService` cannot pass that test unchanged, halt `blocked-prerequisite idempotency-claim <cause>`:
DEC-362 rests on it.
RED anchor: a test fails today: retrying a tick range must skip engines whose `(tick, engine)` pair
is already recorded.
Validation:
- the targeted pytest;
- `make check`.

Done when:
- both tests pass;
- all 14 non-interval engines are covered by the dedup;
- `make check` is green.

LOC: about +80 non-test (src). ✅ AUTO (T33.1, 2026-12-03)

- [x] **T33.2** Transaction-rollback fixture for integration test isolation
Files: `tests/conftest.py` or a new `tests/integration/conftest.py`; existing integration test
fixtures; docs update if any.
Deps: none
Spec: DEC-347. Integration tests share the live Neo4j; running them during eval generation risks
corrupting snapshots. D07-b-006. Tests must run against a consistent baseline.
- **Needs Neo4j.** Run under the loop's `--with-services`. If the integration tests skip because Neo4j is not
  reachable, halt `blocked-prerequisite neo4j <cause>` and never tick: a skipped test proves nothing.
- **Mechanism.** Transaction rollback cannot wrap these tests: every repository opens its own auto-commit session
  (`async with self._graph_db.get_session()`, `graph/infra/db.py:63`), so a fixture-owned transaction never sees
  their writes. Use one of these two, chosen up front and named in the fixture's docstring:
  - a per-test unique-id namespace (every node a test creates carries a test-run id, and teardown deletes by it); or
  - snapshot and restore through Cypher (export the baseline subgraph before the session, `DETACH DELETE` and
    re-create it after).
- Do not use `neo4j-admin` dump/restore: it needs the database stopped.
- **Scope (2026-11-27).** This task has one session (5400 s cap). The namespace option is in scope only if it
  lives in the fixture and the repositories, not in each test; if it would need edits in more than a handful of
  integration test files, choose snapshot and restore.
RED anchor: a test fails today: two integration tests back-to-back against a mutated DB state produce
different results without the fixture.
Validation:
- the targeted pytest (two integration tests with the fixture show consistent DB state), which must run, not skip;
- `make check`.

Done when:
- the fixture exists and the test passes against the live Neo4j (not skipped);
- `make check` is green.

LOC: about +80 non-test (tests, excluded from ratchet). ✅ AUTO (T33.2, 2026-12-03)

- [x] **T33.3a** Adopt `uv` for the local venv: commit `uv.lock`, and the `Makefile` uses it
Pre-approved: new-dependency · owner 2026-11-17 · DEC-345
Files: `uv.lock` (new, committed); `pyproject.toml` (`[[tool.uv.index]]` and `[tool.uv.sources]` only); the `Makefile`
(replace the pip and venv calls; delete the old venv-setup targets).
Deps: none
Spec: DEC-345, D14-002. There is no lock file, so reproducibility depends on pip's resolver. Run `uv lock` and commit
`uv.lock`. Use `uvx` for one-off tools. Split from T33.3 on 2026-11-19; the Dockerfile is T33.3b and the docs are
T33.3c. The CI change (`uv sync --frozen`) is owner work O11.
- **CPU torch on Linux.** The image installs CPU torch from the PyTorch index (`Dockerfile:11-16`) because the
  default wheel drags in the CUDA libraries; `pyproject.toml:23` only says `torch>=2.9.1,<3`. Add an explicit
  `[[tool.uv.index]]` named `pytorch-cpu` (`https://download.pytorch.org/whl/cpu`, `explicit = true`) and
  `[tool.uv.sources] torch = [{ index = "pytorch-cpu", marker = "sys_platform == 'linux'" }]`, so the lock resolves
  CPU wheels for Linux and leaves other platforms as they are. `uv.lock` must name no `nvidia-` package.
- **Keep the loop's `.venv` whole.** Plain `uv sync --frozen` is an exact sync: it removes the `dev` extra (pytest,
  mypy, ruff) and the demo packages from `demo_game/requirements.txt` (not in `pyproject.toml`), and `type-demo` in
  `make check` and `make test-demo` go red. Never run it on the loop's `.venv`. The `.venv` must keep the dev and demo
  packages after this task.

RED anchor: `git ls-files uv.lock` prints nothing today.
Validation:
- `UV_PROJECT_ENVIRONMENT=<scratch dir> uv sync --frozen --extra dev` exits 0 (a throwaway env, never the loop's
  `.venv`), or, on the loop's own env, `uv sync --frozen --extra dev --inexact`;
- `git grep -c "nvidia-" -- uv.lock` prints nothing;
- `make test-demo`;
- `make check`.

Done when: `git ls-files uv.lock` prints the path, the `Makefile` has no bare `pip install` for the main venv, the
loop's `.venv` still has the dev and demo packages, and `make check` is green.
LOC: 0 non-test. ✅ AUTO (T33.3a, 2026-12-03)

- [x] **T33.3b** The `Dockerfile` installs with `uv sync --frozen`
Pre-approved: new-dependency · owner 2026-11-17 · DEC-345
Files: `Dockerfile`.
Deps: T33.3a
Spec: DEC-345. Replace the image's `pip install` with `uv sync --frozen` against the committed `uv.lock`. Runs
after T33.3a, whose `uv.lock` already resolves CPU torch for Linux.
- Install uv with `COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /uvx /bin/` (a pinned tag, never `latest`).
- `COPY pyproject.toml uv.lock ./` in the dependency layer, so the layer's cache key is the lock.
- Delete the separate CPU-torch `pip install` layer (`Dockerfile:11-16`); the lock now carries it.
- Put the synced environment on `PATH` (for example `ENV PATH="/app/.venv/bin:$PATH"`), so the `CMD` and the
  `HEALTHCHECK` find the installed packages.
- Needs Docker: halt `blocked-prerequisite eval-stack <cause>` if Docker is down or the image does not build.
RED anchor: `grep -n "pip install" Dockerfile` prints lines today and must print none.
Validation:
- the grep;
- rebuild with `bash scripts/eval_stack_at.sh HEAD --reset`;
- `make check`.

Done when: the grep prints nothing, the eval stack's `/health` returns 200 at this commit's sha, and `make check` is
green.
LOC: 0 non-test. ✅ AUTO (T33.3b, 2026-12-04)

- [x] **T33.3c** The setup docs say `uv`
Files: `README.md` and the developer setup docs under `docs/`.
Deps: T33.3b
Spec: DEC-345. Replace the pip and venv instructions with `uv`. No setup script is superseded: keep
`scripts/setup_local.py`, which pulls the Ollama models and is not a venv installer. Delete no file in this task.
RED anchor: `git grep -n "pip install\|python -m venv" -- README.md docs` prints lines today and must print none
outside a section that explains a non-uv fallback.
Validation:
- the grep;
- `make check-readme-paths`;
- `make check`.

Done when: the grep meets the anchor and `make check` is green.
LOC: 0 non-test (docs only; the −100 estimate assumed a setup script to delete, and there is none). ✅ AUTO (T33.3c, 2026-12-04)

- [x] **T33.4** Add `LICENSE` file; add SPDX identifier to `pyproject.toml`
Files: `LICENSE` (new); `pyproject.toml`.
Deps: T33.3a
Spec: DEC-344. No `LICENSE` file exists; studios cannot confirm IP provenance. D14-001.
Write: `Copyright (c) 2026 Lohann Colle. All rights reserved.`
Add to `pyproject.toml`: `license = "LicenseRef-Proprietary"` (the SPDX string form; the `{text = ...}` table form is
deprecated in setuptools).
RED anchor: `git ls-files LICENSE` prints nothing today.
Validation:
- `git ls-files LICENSE` prints `LICENSE`;
- `python -c "import tomllib; d=tomllib.load(open('pyproject.toml','rb')); print(d['project']['license'])"` prints the SPDX text;
- `make check`.

Done when:
- `LICENSE` is committed with the specified text;
- `pyproject.toml` has the SPDX `license` field;
- `make check` is green.

LOC: 0 non-test (new file, not Python). ✅ AUTO (T33.4, 2026-12-04)

- [x] **T33.5** Update LOC baseline — phase last
*Phase last.*
Files: `scripts/loc_baseline.txt`.
Deps: T33.1, T33.2, T33.3a, T33.3b, T33.3c, T33.4

This is the phase's last task: run `python scripts/check_loc_ratchet.py --update`.
RED anchor: `python scripts/check_loc_ratchet.py` exits non-zero (total does not equal the last committed baseline).
Validation:
- `python scripts/check_loc_ratchet.py --update`;
- `make check`.

Done when:
- `scripts/loc_baseline.txt` total equals the measured count;
- `make check` is green.

LOC: 0 non-test. Phase T33 total ≈ +40 (T33.3c no longer deletes a script). ✅ AUTO (T33.5, 2026-12-05)

---

# SPRINT 25 — Audit-2026-11 backlog: the deletions no decision was needed for

**Self-contained goal:** the confirmed-dead code, tests, config lines and process docs that the S6b
backlog merge found (`planning/audit-2026-11/roadmap/STAGE6b.md`) are gone. Runs after T33, except
T34.1, T34.2 and T34.3a, which run first: they fund the LOC ratchet for everything queued (DEC-375, ISSUE-404).

### Phase T34

Deletions only, so the phase funds itself. Every task here deletes surface that has no live reader.

- [x] **T34.1** Delete the orphaned `planning/archive/old-stuff/` tree
Pre-approved: file-deletion · owner 2026-10-21 · DEC-311
Files: `planning/archive/old-stuff/` (13 files, 2,951 lines).
Deps: none
Spec: D06-006, D06-010. No file outside `planning/audit-2026-11/` names `old-stuff` (checked 2026-11-17 with
`git grep -l "old-stuff"`). Delete the whole tree. **Keep** `planning/archive/HUMAN_TASKS_eval-program_2026-08-28.md`:
`DECISIONS.md` cites it, so `check-ledger-ids` would report a missing citation. Archive files moved there by T22.5
are out of scope.
RED anchor: `git ls-files planning/archive/old-stuff | wc -l` prints 13 today and must print 0.
Validation:
- the count;
- `make check-ledger-ids`;
- `make check`.

Done when:
- the count is 0;
- `make check-ledger-ids` prints OK;
- `make check` is green.

LOC: 0 non-test (markdown). ✅ AUTO (T34.1, 2026-12-04)

- [x] **T34.2** Delete the dead `schema/` modules
Pre-approved: file-deletion · owner 2026-10-21 · DEC-311
Files: delete `src/npc_engine/schema/model_factory.py` (59), `semantic_field_resolver.py` (47),
`context_field_resolver.py` (29), `gossip_weight_resolver.py` (27), `enum_validator.py` (43), `llm_config_models.py` (14);
`tests/unit/config/test_schema_resolvers.py`, `tests/unit/retrieval/test_semantic_field_resolver.py`;
`scripts/rules_baseline.txt` and `scripts/dip_waivers.txt` if rows resolve.
Deps: none
Spec: D04-src-core-001, D04-src-core-002, D04-src-core-003, D04-src-core-004 (rule 3, dead surface). On 2026-11-17 the
only importers of these six modules were each other and the two test files above; `schema/__init__.py` exports
neither. `type_registry/runtime_models.py` is the live path for runtime models. Re-run the census before deleting:
`git grep -n "schema\.<module>\|from npc_engine.schema.<module>" -- src scripts evals demo_game e2e` must print
nothing outside the deleted set for each module. A module with a live importer stays, and the commit body says so.
RED anchor: `git ls-files src/npc_engine/schema/ | grep -cE "model_factory|_resolver|enum_validator|llm_config_models"`
prints 6 today and must print 0.
Validation:
- the count;
- `pytest tests/unit/config -q`;
- `make check-dead-surface`;
- `make check`.

Done when:
- the count is 0;
- `make check` is green.

LOC: about −219 non-test (src). ✅ AUTO (T34.2, 2026-12-05)

- [x] **T34.3a** Delete `enforce_context_budget` and the private re-exports in `retrieval/context/`
Pre-approved: file-deletion · owner 2026-10-21 · DEC-311
Files: `src/npc_engine/retrieval/context/context_budget_enforcer.py` :30,42-115;
`src/npc_engine/retrieval/context/__init__.py` :19,30-47,62-103; the tests that import the deleted names.
Deps: none
Spec: split from T34.3 (2026-11-19).
- **D03-src-api-001.** `enforce_context_budget` has no production caller; `fill_to_budget` is the live path
  (rule 7). Delete it and its `__all__` entries. Port the two test files that call it
  (`test_context_budget_enforcer_v14.py`, `test_context_pinned_pool.py`) to `fill_to_budget_with_report`, or delete a
  test whose behaviour `fill_to_budget` does not have.
- **D03-src-api-005.** `retrieval/context/__init__.py` re-exports underscore-private names (`_build_candidate`,
  `_extract_recency_score`, `_enforce_final_serialized_budget`, `_estimate_tokens` and the rest of :30-47). Delete
  only the underscore names from the imports and `__all__`, and point the tests that use them at the defining
  sub-module. Public re-exports stay, because production code imports them.

RED anchor: `git grep -nw "enforce_context_budget" -- src` prints lines today and must print none.
Validation:
- the grep;
- `pytest tests/unit/retrieval -q`;
- `make check-dead-surface`;
- `make check`.

Done when:
- the grep prints nothing;
- `grep -cE "^\s+_[a-z]" src/npc_engine/retrieval/context/__init__.py` is 0;
- `make check` is green.

LOC: about −90 non-test (src). ✅ AUTO (T34.3a, 2026-12-04)

- [x] **T34.3b** Delete the duplicate `EmbeddingIndexProtocol` and the legacy `DialogueContextCache`
Pre-approved: file-deletion · owner 2026-10-21 · DEC-311
Files: `src/npc_engine/retrieval/graph_rag/graph_rag.py` :57-63;
`src/npc_engine/retrieval/dialogue_context/dialogue_context_cache.py` :148-194;
`src/npc_engine/retrieval/dialogue_context/__init__.py` :16;
`src/npc_engine/retrieval/dialogue_context/dialogue_context_adapter.py` :28;
`src/npc_engine/retrieval/context/context_cache_state.py` :19,31-51; any other production type hint naming
`DialogueContextCache`; the tests that import the deleted names.
Deps: T34.3a, T33
Spec:
- **D04-src-api-001.** `graph_rag.py:57-63` redefines `EmbeddingIndexProtocol`. Import the canonical one from
  `retrieval/context/context_protocols.py` instead.
- **D15-007.** `DialogueContextCache` is never instantiated in production; its docstring says it is kept for
  tests, and its key includes `current_mood`, so it misses on almost every turn. Delete the class, the
  `isinstance` branch in `context_cache_state.py`, and the type hints that name it. Port its tests to
  `PartialDialogueContextCache`.

RED anchor: `git grep -nw "DialogueContextCache" -- src` prints lines today and must print none;
`grep -c "class EmbeddingIndexProtocol" src/npc_engine/retrieval/graph_rag/graph_rag.py` is 1 and must be 0.
Validation:
- both greps;
- `pytest tests/unit/retrieval -q`;
- `make check-dead-surface`;
- `make check`.

Done when: both greps print nothing / 0, and `make check` is green.
LOC: about −60 non-test (src). ✅ AUTO (T34.3b, 2026-12-05)

- [x] **T34.4** Delete the tests that cannot fail or duplicate a gate
Pre-approved: file-deletion · owner 2026-10-21 · DEC-311
Files: delete `tests/unit/test_ports_collapse_t9b.py`, `tests/unit/test_ports_collapse_t9c.py`,
`tests/unit/conformance/test_sev04_gossip_graph_layer.py`,
`tests/unit/conformance/test_sev04_events_faction_quest_graph_queries.py`,
`tests/unit/conformance/test_sev15_type_gate.py`; edit `tests/unit/test_ports_t9_2.py` :29-35,
`tests/unit/conformance/test_sev04_idempotency_graph_queries.py` :11-15,32-36,
`tests/unit/conformance/test_architecture_conformance.py` :36-124.
Deps: T33
Spec: rule 5. Each deleted test passes whatever the code does, or repeats a `make check` gate:
- **D04-tests-001.** t9b/t9c assert that 16 port files deleted in T9 stay absent.
- **D04-tests-002.** `test_quest_generation_god_port_removed` (`test_ports_t9_2.py:29`) asserts a deleted class is
  absent. Delete that function only.
- **D07-a-002.** The two SEV-04 files grep Cypher strings and file existence; `check-layers` enforces the layer
  constraint. In `test_sev04_idempotency_graph_queries.py` delete the two existence-only tests
  (`..._store_importable_...`, `..._models_importable_...`); keep the query import test and the AST scan.
- **D07-a-004.** In `test_architecture_conformance.py` delete the four source-text-grepping tests named in the
  finding, `test_no_wildcard_imports` (ruff covers it) and `test_all_python_files_have_module_docstring_contract`
  (`make check-docstrings` covers it). Keep `test_engines_do_not_import_concrete_llm_adapters`.
- **D07-a-005.** `test_sev15_type_gate.py` runs mypy in a subprocess; `make check` already runs the mypy ratchet.

Delete nothing else in those files.
RED anchor: `git ls-files tests/unit/test_ports_collapse_t9b.py tests/unit/test_ports_collapse_t9c.py tests/unit/conformance/test_sev04_gossip_graph_layer.py tests/unit/conformance/test_sev04_events_faction_quest_graph_queries.py tests/unit/conformance/test_sev15_type_gate.py | wc -l`
prints 5 today and must print 0.
Validation:
- the count;
- `pytest tests/unit/conformance tests/unit/test_ports_t9_2.py -q`;
- `make check`.

Done when:
- the count is 0;
- `grep -c "def test_no_wildcard_imports\|def test_quest_generation_god_port_removed" -r tests/unit` is 0;
- `make check` is green.

LOC: 0 non-test; about −350 test. ✅ AUTO (T34.4, 2026-12-05)

- [x] **T34.5** One honest `.env.example`; drop the Qdrant arm and the inert second copy (ISSUE-297)
Pre-approved: file-deletion, public-interface · owner 2026-10-21, 2026-11-26 · DEC-311, DEC-369
Files: `.env.example`; delete `src/npc_engine/.env.example`; `src/npc_engine/config.py` :184;
`src/npc_engine/retrieval/embedding/vector_store_factory.py` :122-129; tests; `planning/ISSUES.md`,
`planning/archive/ISSUES_RESOLVED.md`.
Deps: T28.2, T29.1, T32.2, T32.6, T33
Spec: ISSUE-297 (two divergent `.env.example` files, both drifted). Runs after T28.2 and T29.1, which also edit
`.env.example`.
- **D13-003.** `src/npc_engine/.env.example` says of itself "NOT LOADED … Values here have no effect". Delete it.
- **D13-002.** Delete the root lines no `Settings` field reads: `LLM_CACHE_ENABLED`, `MISTRAL_API_URL`,
  `LLAMA_API_URL`, `EMBEDDING_REFRESH_ON_WRITE`, `GOSSIP_DISTORTION_MAX`, `GOSSIP_PERSONALITY_FIELDS_ENABLED`
  (`config.py` uses `extra='ignore'`, so they are silently ignored).
- **D04-src-api-003.** `VECTOR_STORE_BACKEND: Literal["memory", "qdrant"]`, but the qdrant branch only raises
  `NotImplementedError`. Narrow it to `Literal["memory"]`, delete the branch, and delete `QDRANT_URL=`.
- **D01-008, D13-007.** Then list every remaining `Settings` field in the root file, grouped by domain (auth,
  LLM, embedding, dialogue, tick, ops), with its shipped default and a one-line comment. `RATE_LIMIT_ENABLED`,
  `RATE_LIMIT_REQUESTS_PER_SECOND` and `RATE_LIMIT_BURST_SIZE` are among the missing.
- Add a unit test that every key in `.env.example` is a `Settings` field and every `Settings` field is a key.
- Close ISSUE-297: mark it `[FIXED]` and move it to `archive/ISSUES_RESOLVED.md`.

RED anchor: the new test fails today (both directions), and `git ls-files src/npc_engine/.env.example` prints a path.
Validation:
- the targeted pytest;
- `make check-dead-surface`;
- `make check-ledger-ids`;
- `make check`.

Done when:
- the test passes;
- `git ls-files src/npc_engine/.env.example` prints nothing;
- `git grep -n "qdrant" -i -- src .env.example` prints nothing;
- ISSUE-297 is archived;
- `make check` is green.

LOC: about −5 non-test (src). ✅ AUTO (T34.5, 2026-12-06)

- [x] **T34.6** Update LOC baseline — phase last
*Phase last.*
Files: `scripts/loc_baseline.txt`.
Deps: T34.1, T34.2, T34.3a, T34.3b, T34.4, T34.5

This is the phase's last task: run `python scripts/check_loc_ratchet.py --update`.
RED anchor: `python scripts/check_loc_ratchet.py` exits non-zero (total does not equal the last committed baseline).
Validation:
- `python scripts/check_loc_ratchet.py --update`;
- `make check`.

Done when:
- `scripts/loc_baseline.txt` total equals the measured count;
- `make check` is green.

LOC: 0 non-test. Phase T34 total ≈ −375. ✅ AUTO (T34.6, 2026-12-06)

---

# SPRINT 26 — Audit-2026-11 backlog: the DEC-329 layout moves outside `evals/`

**Self-contained goal:** `packaging/` and `prompts/canned/` are gone into their DEC-329 homes, loose test files sit
with their subsystem, and `scripts/` and the `demo_game/` root are no longer flat heaps.

### Phase T35

Every move repoints every reference in the same commit (`git grep` for the old path must print nothing outside
`planning/archive/` and `planning/audit-2026-11/`). **Never move a file named by the loop's frozen machinery**
(`scripts/expand_loop.sh`, `loop.config.sh`, `loop_compat.sh`, `loop_gates.py`, `scan_fix_diff.py`,
`gate_baseline.py`, `gate_attribution.py`, `gate_confirm.py`, `classify_gate_failure.py`, `worktree_guard.py`,
`_roadmap_cursor_core.py`, `roadmap_cursor.py`, `.claude/commands/expand-linear-next.md`, `.claude/settings*`),
because the session may not edit those files to repoint them.

- [x] **T35.1** Engine census reads the engine directories instead of a hard-coded list
Files: `scripts/check_engine_census.py` :29-78,216-223; `tests/unit/scripts/test_check_engine_census.py`.
Deps: T31.2
Spec: D02-007. `TICK_DIRS` (:45-78) hard-codes engine directories, eight of which no longer exist (`clique`,
`currency`, `deception`, …), so a new engine must edit this file or the census fires. Replace `TICK_DIRS` with a
scan of `src/npc_engine/engines/` subdirectories at run time, minus `NON_TICK_DIRS` and the infra exemptions, which
stay explicit lists. Keep the script's path and its CLI. Runs after T31.2 (DEC-333), which reshapes registration.
RED anchor: a new test fails today: a fixture engines tree with a new tick-engine directory and no edit to the script
must be classified as a tick directory.
Validation:
- `pytest tests/unit/scripts/test_check_engine_census.py -v`;
- `make check`.

Done when:
- the test passes;
- `grep -c "\"clique\"" scripts/check_engine_census.py` is 0;
- `make check` is green.

LOC: about −30 non-test (scripts). ✅ AUTO (T35.1, 2026-12-03)

- [x] **T35.2** Move `packaging/npc_engine.spec` into `scripts/`
Pre-approved: file-deletion · owner 2026-11-17 · DEC-329
Files: `git mv packaging/npc_engine.spec scripts/npc_engine.spec`; `Makefile` :33-37; `pyproject.toml` :36;
`tests/unit/scripts/test_packaging_spec.py` :5,30; `README.md` and `docs/` lines naming the old path;
`scripts/check_folder_readmes.py` (delete the `packaging/` exclusion T31.6b added).
Deps: T33.3a, T33.3c
Spec: DEC-329 ("Move `packaging/` spec file into `scripts/`"); D05-008, D03-scripts-packaging-root-007. The spec
derives its paths from `SPECPATH`, the directory holding the spec. Its `REPO_ROOT` currently resolves one level up
from `packaging/`; from `scripts/` that is still one level up, so check every `SPECPATH`-relative path still
resolves, and fix any that do not. Delete the empty `packaging/` directory.
RED anchor: `git ls-files packaging/` prints a path today and must print nothing.
Validation:
- `git ls-files packaging/`;
- `pytest tests/unit/scripts/test_packaging_spec.py -v`;
- `make -n package` names `scripts/npc_engine.spec`;
- `make check`.

Done when:
- `git ls-files packaging/` prints nothing and `git ls-files scripts/npc_engine.spec` prints the path;
- `git grep -n "packaging/npc_engine.spec" -- . ':!planning/archive' ':!planning/audit-2026-11'` prints nothing;
- `make check` is green.

LOC: 0 non-test (`.spec` is not counted). ✅ AUTO (T35.2, 2026-12-06)

- [x] **T35.3** Move `prompts/canned/` to `demo_game/fixtures/canned/`
Pre-approved: file-deletion · owner 2026-11-17 · DEC-329
Files: `git mv prompts/canned demo_game/fixtures/canned`; `src/npc_engine/config.py` :126
(`CANNED_RESPONSES_DIR` default); `.env.example`; `.dockerignore` (add `!demo_game/fixtures/canned/` after the
`demo_game/` exclusion at :34);
docs naming the old path; tests.
Deps: T28.2, T34.5
Spec: DEC-329 ("Move `prompts/canned/` to `demo_game/fixtures/`"). D11-011 asked for a rename; DEC-329 supersedes it
with this move. The engine reads the directory at run time through `CANNED_RESPONSES_DIR`
(`degradation.py:44-70`, the one fallback path after T28.2), so change the default to
`demo_game/fixtures/canned` and keep the setting. `prompts/eval/` stays where it is (CLAUDE.md names it).
`.dockerignore:34` excludes `demo_game/`, so without the `!demo_game/fixtures/canned/` re-include the moved files
leave the image and the engine's only fallback reads an empty directory.
RED anchor: `git ls-files prompts/canned` prints 6 paths today and must print nothing.
Validation:
- `git ls-files prompts/canned demo_game/fixtures/canned`;
- `pytest tests/unit/utils/test_degradation.py -q`;
- rebuild with `bash scripts/eval_stack_at.sh HEAD --reset`, then
  `docker compose -p npcsystem-eval exec app ls /app/demo_game/fixtures/canned` (the `CANNED_RESPONSES_DIR` default
  inside the image) lists the 6 YAML files; halt `blocked-prerequisite eval-stack <cause>` if the stack cannot be built;
- `make check`.

Done when:
- `git ls-files prompts/canned` prints nothing and `git ls-files demo_game/fixtures/canned` prints 6 paths;
- the image holds the 6 canned files at the `CANNED_RESPONSES_DIR` default;
- `git grep -n "prompts/canned" -- . ':!planning/archive' ':!planning/audit-2026-11'` prints nothing;
- `make check` is green.

LOC: 0 non-test. ✅ AUTO (T35.3, 2026-12-06)

- [x] **T35.4** Move the six loose evals test files into `tests/unit/evals/`
Pre-approved: file-deletion · owner 2026-11-17 · DEC-329
Files: `git mv` `tests/unit/test_eval_records.py`, `test_generate_runner.py`, `test_judge_runner.py`,
`test_preconditions.py`, `test_runner_player_node.py`, `test_verdicts.py` into `tests/unit/evals/`.
Deps: T34.4, T32.3b2, T32.3b3, T32.3c
Spec: D04-tests-005. All six test the `evals/` subsystem, whose 115 other test files already live in
`tests/unit/evals/`. If a target name already exists there, prefix the moved file with `test_root_`.
RED anchor: `git ls-files 'tests/unit/test_*.py' | grep -cvE "test_ports_t9_2"` prints 6 once T34.4 has deleted the two
t9b/t9c guards (8 on 2026-11-17), and must print 0.
Validation:
- the count;
- `pytest tests/unit/evals -q`;
- `make check`.

Done when:
- the count is 0;
- the same number of tests pass as before the move (record both counts in the commit body);
- `make check` is green.

LOC: 0 non-test. ✅ AUTO (T35.4, 2026-12-06)

- [x] **T35.5** Group the `demo_game/` root into `state/` and `net/`
Pre-approved: file-deletion · owner 2026-11-17 · DEC-329
Files: `git mv` `demo_game/snapshot.py`, `restore_guard.py`, `derived_fields.py`, `arc_choice.py` into a new
`demo_game/state/`; `dialogue_ws.py` and `encoding_utils.py` into a new `demo_game/net/`; one `__init__.py` with a
module docstring in each; every importer in `demo_game/`, `scripts/`, `e2e/`, `tests/`; `Makefile` targets that run
them (`demo-snapshot` and its neighbours, about :900-972); `docs/` lines naming the old paths.
Deps: T23, T23.3, T24.2, T35.1
Spec: D03-demo-dashboard-e2e-010, DEC-329. Runs after T23 (which deletes nine root modules) and T23.3/T24.2 (which edit
`client.py` and `dialogue_ws.py`). `__init__.py`, `config.py`, `constants.py`, `client.py` (or the `client/` package
T23.3 may create), `quickstart.py` and `requirements.txt` stay at the root. Move any of the six listed files that
still exists; a file T23 already deleted is skipped and named in the commit body. Do not touch `scenarios/`.
RED anchor: `ls demo_game/snapshot.py demo_game/dialogue_ws.py` succeeds today and must fail.
Validation:
- `make test-demo`;
- `make type-demo`;
- `make -n demo-run` and `make -n demo-snapshot` name the new paths;
- `make check`.

Done when:
- `git ls-files 'demo_game/*.py' | grep -v '/.*/'` lists only the files named as staying;
- `python -c "import demo_game.state.snapshot, demo_game.net.dialogue_ws"` exits 0;
- `make check` is green.

LOC: about +16 non-test (two package docstrings). ✅ AUTO (T35.5, 2026-12-04)

- [x] **T35.6** Move the probes and benchmarks into `scripts/probes/`
Pre-approved: file-deletion · owner 2026-11-17 · DEC-329
Files: `git mv` into a new `scripts/probes/`: `bench_nfr.py`, `hedge_responder_probe.py`, `mutation_probe.py`,
`seed_reproduction_probe.py`, `verify_rag.py` (T31.6c deleted `probe_context_ceiling.py`, `probe_inner_life.py` and
`ceiling_baseline.py`, DEC-370; ignore any mention of them below); `Makefile`;
their tests under `tests/unit/scripts/`; `scripts/rules_baseline.txt` (re-path the
`scripts/seed_reproduction_probe.py::measure` row); `.claude/commands/` files (except `expand-linear-next.md`) and
`docs/` lines naming the old paths.
Deps: T31.6c, T32.3c
Spec: D03-scripts-packaging-root-001, D05-005, DEC-329. `scripts/` holds 72 flat files. None of these seven is named
by the frozen loop machinery (checked 2026-11-17). Move a file only if all its imports resolve from its new directory
(stdlib, third-party, `npc_engine`, or another moved file); a file importing a root `scripts/` module stays and the
commit body names it. Keep each `if __name__ == "__main__"` entry working.
- **Root constants.** Moving one level down breaks every repo-root constant: fix `parents[N]` and `parent.parent`
  in each moved file (`mutation_probe.py:18`, `hedge_responder_probe.py:29`, `seed_reproduction_probe.py:34`,
  `verify_rag.py:27`, and any other the grep `parents\[\|parent\.parent` finds).
- **`probe_context_ceiling.py`** imports the root `scripts/ceiling_baseline.py` through its own directory
  (`:53-55`). Either it stays in `scripts/`, or `ceiling_baseline.py` moves with it and every importer follows.
- **`mutation_probe.py`** has no argparse: `--help` runs the whole mutation probe (`:196-211`). Check it with an
  import, not `--help`.
RED anchor: `ls scripts/bench_nfr.py scripts/mutation_probe.py` succeeds today and must fail.
Validation:
- `pytest tests/unit/scripts -q`;
- `python scripts/probes/<each moved>.py --help` exits 0, for every moved file except `mutation_probe.py`;
- `python -c "import runpy; runpy.run_path('scripts/probes/mutation_probe.py', run_name='probe_import')"` exits 0
  (the import check for `mutation_probe.py`);
- `make check`.

Done when:
- `git ls-files scripts/probes/` lists the moved files;
- `git grep -n "scripts/\(bench_nfr\|hedge_responder_probe\|mutation_probe\|probe_context_ceiling\|probe_inner_life\|seed_reproduction_probe\|verify_rag\)\.py" -- . ':!planning/archive' ':!planning/audit-2026-11'` prints nothing;
- `make check` is green.

LOC: 0 non-test. ✅ AUTO (T35.6, 2026-12-06)

- [x] **T35.7a** Move the API-contract gate scripts into `scripts/gates/`
Pre-approved: file-deletion · owner 2026-11-17 · DEC-329
Files: `git mv` into a new `scripts/gates/`, each only if it still exists: `check_api_contract.py`,
`api_contract_differ.py`, `api_contract_extractor.py`, `api_contract_models.py`, `dump_openapi.py`; `Makefile`;
`planning/HARNESS_GATES.md`; their tests under `tests/unit/scripts/`; `.claude/commands/` files (except
`expand-linear-next.md`) and `docs/` lines naming the old paths.
Deps: T35.6, T32.1d2, T32.3b1, T32.3b2, T32.3c, T32.4
Spec: continues T35.6 for the gates (DEC-329). Split from T35.7 on 2026-11-27: 57 files reference the full set of
scripts, too many for one 5400 s session; T35.7b moves the rest. T35.7b's stay-at-root list, import rule and
baseline rule apply here too. A later task that names `python scripts/check_api_contract.py` means the moved path.
RED anchor: `ls scripts/check_api_contract.py scripts/api_contract_differ.py` succeeds today and must fail.
Validation:
- `make check-api-contract` from the new path;
- `pytest tests/unit/scripts -q`;
- `make check`.

Done when: `git ls-files scripts/gates/` lists the five files, `make check-api-contract` passes, and `make check`
is green.
LOC: 0 non-test. ✅ AUTO (T35.7a, 2026-12-06)

- [x] **T35.7b** Move the remaining non-loop gate scripts into `scripts/gates/`
Pre-approved: file-deletion · owner 2026-11-17 · DEC-329
Files: `git mv` into `scripts/gates/`, each only if it still exists: `check_base_rate.py`,
`base_rate_contract.py`, `base_rate_baseline.json`, `check_conservation.py`, `check_dead_keywords.py`,
`dead_keywords_baseline.txt`, `check_integration_baseline.py`, `integration_baseline.txt`, `check_label_adequacy.py`,
`check_label_survival.py`, `check_ledger_ids.py`, `check_migrations.py`, `check_readme_paths.py`,
`mypy_evals_ratchet.py`, `record_trend_and_gate.py`; `Makefile`; `planning/HARNESS_GATES.md`; tests under
`tests/unit/scripts/`; `.claude/commands/` files (except `expand-linear-next.md`).
Deps: T35.7a, T35.6
Spec: continues T35.7a for the other gates (DEC-329). Split from T35.7 on 2026-11-27: 57 files reference
the full set, too many for one 5400 s session. **Stay at the root:** every file the frozen loop machinery or
`.claude/settings*` names (`check_dead_surface.py`, `check_dip_threshold.py`, `check_engine_census.py`,
`check_harness_honesty.py`, `check_layers.py`, `check_loc_ratchet.py`, `check_rules.py`, `check_test_quality.py`,
`docstring_audit.py`, `mypy_ratchet.py`, `loop_clock.py`, `eval_stack_at.sh`, their baselines, and the loop files
themselves), plus `launcher.py` (the PyInstaller entry). The same import rule as T35.6 applies. A baseline file a
moved script reads by path moves with it, and the script's path constant is updated.
RED anchor: `ls scripts/check_ledger_ids.py scripts/check_migrations.py` succeeds today and must fail.
Validation:
- every `make` target that ran a moved script: `make check-ledger-ids`,
  `make check-migrations`, `make check-readme-paths` and the rest named in the commit body;
- `pytest tests/unit/scripts -q`;
- `make check`.

Done when:
- `git ls-files 'scripts/*' | grep -cv '^scripts/.*/'` is below 50 (72 on 2026-11-17; record the before and after counts);
- `make check-ledger-ids` passes from its new path;
- `make check` is green.

LOC: 0 non-test. ✅ AUTO (T35.7b, 2026-12-06)

- [x] **T35.8** Update LOC baseline — superseded by DEC-379 (2026-12-06), not run
*Phase last.*
Files: `scripts/loc_baseline.txt`.
Deps: T35.1, T35.2, T35.3, T35.4, T35.5, T35.6, T35.7a, T35.7b

This is the phase's last task: run `python scripts/check_loc_ratchet.py --update`.
RED anchor: `python scripts/check_loc_ratchet.py` exits non-zero (total does not equal the last committed baseline).
Validation:
- `python scripts/check_loc_ratchet.py --update`;
- `make check`.

Done when:
- `scripts/loc_baseline.txt` total equals the measured count;
- `make check` is green.

LOC: 0 non-test. Phase T35 total ≈ −14.

---

# SPRINT 27 — Audit-2026-11 backlog: the `evals/` heap

**Self-contained goal:** the `evals/` root stops being a 121-file heap (D05-004, D08-003, DEC-329), and the runner
duplication that grew with it is gone. Runs after T17, T24.1 and T30.2, which delete many root modules first.

### Phase T36

**The move convention for T36.3-T36.6.** `evals/` is on `sys.path` (`pyproject.toml` `pythonpath`, and
`evals/__main__.py:31`), and modules import each other flat (`import preconditions`). A moved module becomes
`evals/<pkg>/<module>.py` and is imported as `from <pkg>.<module> import …` or `from <pkg> import <module>`.
- **A module the `Makefile`, a doc or a test runs as a script (`python evals/<name>.py`) stays at the root**, so
  its sibling imports keep resolving.
- Never write under `evals/calibration/` or `evals/generations/` (frozen paths); `calibration.py` and
  `calibration_records.py` stay at the root.
- A data file moves only if its module reads it relative to its own path.
- Path-keyed baselines (`scripts/evals_baseline.txt`, the mypy-evals ratchet) are re-recorded in the same commit with
  `make check-evals-rules-update` and the matching mypy update; the count of entries must not rise.
- Each new package gets an `__init__.py` with a module docstring.

- [x] **T36.1** One engine-client helper for the four eval runners
Files: a new `evals/engine_client.py`; `evals/runner.py` :256-290; `evals/generate_runner.py` :147-200;
`evals/anti_hallucination_runner.py` :360-430; `evals/retrieval_runner.py` :272-310; tests in `tests/unit/evals/`.
Deps: T17, T24.1, T30.2, T32.3b3, T32.3c, T35.4
Spec: D03-evals-009 (rule 7). Four runners each build the same `--base-url`/`--api-key` arguments, `httpx.Client`
and health check. Extract `add_engine_args(parser)`, `make_engine_client(base_url, api_key) -> httpx.Client` and
`check_server_reachable(client, base_url) -> None` (raises a typed error on failure), and call them from all four.
Keep each runner's CLI flags and exit codes unchanged.
RED anchor: a new test of `check_server_reachable` against a stubbed transport that returns 503 must raise; it fails
today because the module does not exist.
Validation:
- the targeted pytest;
- `pytest tests/unit/evals -q`;
- `make check-evals-rules`;
- `make check`.

Done when:
- the test passes;
- `grep -c "httpx.Client(" evals/runner.py evals/generate_runner.py evals/anti_hallucination_runner.py evals/retrieval_runner.py`
  is 0 for each file;
- `make check` is green.

LOC: about −40 non-test (evals). ✅ AUTO (T36.1, 2026-12-06)

- [x] **T36.2** Split `runner._run_case`, `runner.main` and `anti_hallucination_runner._classify_case`
Files: `evals/runner.py` :66-228,256-348; `evals/anti_hallucination_runner.py` :186-290; `scripts/evals_baseline.txt`;
tests in `tests/unit/evals/` and `tests/unit/engines/test_eval_runner_*.py`.
Deps: T36.1, T32.3b3
Spec: D03-evals-002, D03-evals-003, D04-evals-003, D03-evals-004; DEC-335 (the limit counts AST statements).
`_run_case` is 47 statements at depth 4, `main` 64 statements at depth 4, `_classify_case` 39 statements at depth 4.
- `_run_case`: extract `_build_skip_result(case, detail)` (the two repeated skip dicts), `_send_dialogue(case,
  client, base_url)` and `_score_expectations(case, response_body, error)`.
- `main`: extract `_print_case_result(case, result)` and the case-loading block.
- `_classify_case`: extract `_post_dialogue(case, client, base_url)` and `_score_refusal_outcome(...)`.

Each function ends at 40 statements or fewer and depth 3 or less. Behaviour is unchanged: the existing runner tests
pass untouched. Delete the three `R006` rows from `scripts/evals_baseline.txt`. ISSUE-150 is already closed
(`planning/archive/ISSUES_RESOLVED.md:5216`); touch no ledger file.
RED anchor: `grep -cE "R006\|evals/runner.py::(_run_case|main)|R006\|evals/anti_hallucination_runner.py::_classify_case" scripts/evals_baseline.txt`
prints 3 today and must print 0.
Validation:
- `pytest tests/unit/evals tests/unit/engines -q -k "runner or anti_hallucination"`;
- `make check-evals-rules`;
- `make check`.

Done when:
- the grep prints 0;
- `make check-evals-rules` passes;
- `make check` is green.

LOC: about −20 non-test (evals). ✅ AUTO (T36.2, 2026-12-07)

- [x] **T36.3a** Move the statistical primitives into `evals/stats/`
Pre-approved: file-deletion · owner 2026-11-17 · DEC-329
Files: `git mv` into a new `evals/stats/`, each only if it still exists at the root and is not run as a script:
`chi_square.py`, `kappa_stats.py`, `mde.py`, `paired_stats.py`, `paired_arms.py`, `rate_stats.py`,
`latency_stats.py`, `comparability.py`; every importer in `evals/`, `tests/`, `scripts/`;
`scripts/evals_baseline.txt`.
Deps: T36.2, T35.7b
Spec: D05-004, D08-003, DEC-329. Follow the phase's move convention. Split from T36.3 on 2026-11-27: 48 files import the fifteen modules, too many for one 5400 s session.
RED anchor: `ls evals/kappa_stats.py evals/chi_square.py` succeeds today and must fail.
Validation:
- `pytest tests/unit/evals -q`;
- `make check-evals-rules`;
- `make type-evals`;
- `make check`.

Done when:
- `git ls-files evals/stats/` lists every moved file and `__init__.py`;
- `git grep -nE "^(from|import) (kappa_stats|chi_square|mde|paired_stats|rate_stats|comparability)\b" -- evals tests scripts`
  prints nothing;
- `make check` is green.

LOC: about +8 non-test (package docstring). ✅ AUTO (T36.3a, 2026-12-07)

- [x] **T36.3b** Move the case, panel and battery statistics into `evals/stats/`
Pre-approved: file-deletion · owner 2026-11-17 · DEC-329
Files: `git mv` into `evals/stats/`, each only if it still exists at the root and is not run as a script:
`case_stats.py`, `panel_metrics.py`, `panel_metrics_format.py`, `panel_metric_records.py`,
`battery_rates.py`, `battery_trust.py`, `null_baseline.py`; every importer in `evals/`, `tests/`, `scripts/`;
`scripts/evals_baseline.txt`.
Deps: T36.3a
Spec: D05-004, D08-003, DEC-329. Runs after T36.3a, which created `evals/stats/`. Follow the phase's
move convention. Split from T36.3 on 2026-11-27: 48 files import the fifteen modules, too many for one 5400 s session.
RED anchor: `ls evals/case_stats.py evals/panel_metrics.py` succeeds today and must fail.
Validation:
- `pytest tests/unit/evals -q`;
- `make check-evals-rules`;
- `make type-evals`;
- `make check`.

Done when:
- `git ls-files evals/stats/` lists every moved file and `__init__.py`;
- `git grep -nE "^(from|import) (case_stats|panel_metrics|panel_metric_records|battery_rates|battery_trust|null_baseline)\b" -- evals tests scripts`
  prints nothing;
- `make check` is green.

LOC: 0 non-test. ✅ AUTO (T36.3b, 2026-12-07)

- [x] **T36.4** Move the sequence and retrieval-eval modules into `evals/sequences/` and `evals/retrieval_eval/`
Pre-approved: file-deletion · owner 2026-11-17 · DEC-329
Files: `git mv` into a new `evals/sequences/`: `sequence_fidelity.py`, `sequence_order_effect.py`, `sequence_rates.py`,
`sequence_records.py`, `sequence_reset.py`, `sequence_runner.py`; into a new `evals/retrieval_eval/`:
`retrieval_matchers.py`, `retrieval_ranking.py`, `retrieval_runner.py`, `retrieval_summary.py`, `retrieved_item.py`;
each only if it exists and is not run as a script; every importer (including the `from evals.retrieval_*` imports);
`scripts/evals_baseline.txt`.
Deps: T36.3b
Spec: continues T36.3a (DEC-329). Follow the phase's move convention.
RED anchor: `ls evals/sequence_records.py evals/retrieval_summary.py` succeeds today and must fail.
Validation:
- `pytest tests/unit/evals tests/unit/retrieval -q`;
- `make check-evals-rules`;
- `make type-evals`;
- `make check`.

Done when:
- both packages exist with an `__init__.py`;
- `git grep -nE "(^|\.)(sequence_records|retrieval_summary|retrieval_matchers) import" -- evals tests scripts src`
  shows only the new package paths;
- `make check` is green.

LOC: about +16 non-test (two package docstrings). ✅ AUTO (T36.4, 2026-12-07)

- [x] **T36.5a** Move the judge modules into `evals/judging/`
Pre-approved: file-deletion · owner 2026-11-17 · DEC-329
Files: `git mv` into a new `evals/judging/`, each only if it exists and is not run as a script:
`judge_case_grouping.py`, `judge_config.py`, `judge_identity.py`, `judge_panel.py`, `judge_panel_runner.py`,
`judge_run_artifacts.py`, `judge_runner.py`; every importer;
`scripts/evals_baseline.txt`.
Deps: T36.4, T31.4b
Spec: continues T36.3a (DEC-329). Runs after T31.4b, which added `evals/check_judge_agreement.py`; after the move it
must still import, parse its arguments and pass its unit tests. Never run it on records in this task: with no
arguments it judges every ground-truth record with the default judge model (`evals/judge_config.py:29`), which runs
for hours, far past the 5400 s session cap. Follow the phase's move convention. Split from T36.5 on 2026-11-27: 42 files import the fourteen modules, too many for one 5400 s session.
RED anchor: `ls evals/judge_identity.py evals/judge_config.py` succeeds today and must fail.
Validation:
- `pytest tests/unit/evals -q`;
- `make check-evals-rules`;
- `make type-evals`;
- `pytest tests/unit/evals/test_judge_agreement.py -q`;
- `PYTHONPATH=evals python evals/check_judge_agreement.py --help` exits 0 (`--help` only, never a scoring run);
- `make check`.

Done when:
- `git ls-files evals/judging/` lists the moved files and `__init__.py`;
- `make check` is green.

LOC: about +8 non-test. ✅ AUTO (T36.5a, 2026-12-07)

- [x] **T36.5b** Move the verdict and criteria modules into `evals/judging/`
Pre-approved: file-deletion · owner 2026-11-17 · DEC-329
Files: `git mv` into `evals/judging/`, each only if it exists and is not run as a script:
`judged_persistence.py`, `headline_refusal.py`, `scorer_trust_policy.py`, `verdict_sources.py`,
`criteria_rendering.py`, `criteria_replay.py`, `instrument_gate.py`; every importer;
`scripts/evals_baseline.txt`.
Deps: T36.5a, T31.4b
Spec: continues T36.5a (DEC-329), which created `evals/judging/`. Runs after T31.4b, which added `evals/check_judge_agreement.py`; after the move it
must still import, parse its arguments and pass its unit tests. Never run it on records in this task: with no
arguments it judges every ground-truth record with the default judge model (`evals/judge_config.py:29`), which runs
for hours, far past the 5400 s session cap. Follow the phase's move convention. Split from T36.5 on 2026-11-27: 42 files import the fourteen modules, too many for one 5400 s session.
RED anchor: `ls evals/verdict_sources.py evals/judged_persistence.py` succeeds today and must fail.
Validation:
- `pytest tests/unit/evals -q`;
- `make check-evals-rules`;
- `make type-evals`;
- `pytest tests/unit/evals/test_judge_agreement.py -q`;
- `PYTHONPATH=evals python evals/check_judge_agreement.py --help` exits 0 (`--help` only, never a scoring run);
- `make check`.

Done when:
- `git ls-files evals/judging/` lists the moved files and `__init__.py`;
- `make check` is green.

LOC: 0 non-test. ✅ AUTO (T36.5b, 2026-12-07)

- [x] **T36.6** Move the labelling and arm-probe modules into `evals/labelling/` and `evals/arms/`
Pre-approved: file-deletion · owner 2026-11-17 · DEC-329
Files: `git mv` into a new `evals/labelling/`: every surviving root `label_*.py`, `raw_label_rows.py`,
`synthetic_label_guard.py`, `export_item.py`, `adjudicat*.py`, `prelabel_runner.py`; into a new `evals/arms/`:
`arm_probe.py`, `arm_probe_client.py`, `arm_probe_gates.py`, `arm_probe_models.py`, `arm_probe_report.py`,
`arm_supply.py`; each only if T30.2 and T31.6c (which deletes the arm probe, DEC-370) left it and it is not run as a
script; if T31.6c left no `arm_probe*` file, drop `evals/arms/` and make the RED anchor `ls evals/arm_supply.py`;
every importer; `Makefile`
(`eval-arm-probe`); `scripts/evals_baseline.txt`.
Deps: T36.5b, T30.2, T31.6c
Spec: continues T36.3a (DEC-329). `calibration.py` and `calibration_records.py` stay at the root. Follow the phase's
move convention. This is the last move: record the root's file count before and after in the commit body.
RED anchor: `ls evals/arm_probe.py evals/arm_supply.py` succeeds today and must fail.
Validation:
- `pytest tests/unit/evals -q`;
- `make check-evals-rules`;
- `make type-evals`;
- `make -n eval-arm-probe`;
- `make check`.

Done when:
- `git ls-files 'evals/*' | grep -v 'evals/.*/' | wc -l` is at most 60;
- `make check` is green.

LOC: about +16 non-test. ✅ AUTO (T36.6, 2026-12-07)

- [x] **T36.7** Update LOC baseline — superseded by DEC-379 (2026-12-06), not run
*Phase last.*
Files: `scripts/loc_baseline.txt`.
Deps: T36.1, T36.2, T36.3a, T36.3b, T36.4, T36.5a, T36.5b, T36.6

This is the phase's last task: run `python scripts/check_loc_ratchet.py --update`.
RED anchor: `python scripts/check_loc_ratchet.py` exits non-zero (total does not equal the last committed baseline).
Validation:
- `python scripts/check_loc_ratchet.py --update`;
- `make check`.

Done when:
- `scripts/loc_baseline.txt` total equals the measured count;
- `make check` is green.

LOC: 0 non-test. Phase T36 total ≈ −12.

---

# SPRINT 28 — Audit-2026-11 backlog: security and correctness

**Self-contained goal:** the three "unsafe today" findings are closed — no unbounded request body or list, no way to
ship with rate limiting off, no dialogue history lost between two transactions — and the small correctness bugs
beside them are fixed. Two duplication merges come first and fund the phase.

### Phase T37

- [x] **T37.1** One scan of `base_nodes/`, one YAML-error translation, one merge loop in `type_registry/`
Files: `src/npc_engine/type_registry/base_contract_loader.py` :41-79,151-158;
`src/npc_engine/type_registry/extension_loader.py` :83-89; `src/npc_engine/type_registry/merge_rules.py` :59-133;
`src/npc_engine/common/yaml_utils.py`; tests.
Deps: T28.3
Spec: rule 7, three duplications. Public signatures do not change.
- **D03-src-core-001, D04-src-core-007.** `load_base_node_types` and `load_base_node_labels` each glob and parse
  every `base_nodes/*.yaml`. Add one private `_load_base_node_documents()` that reads and validates them once
  (cached with `functools.cache`); both public functions derive their maps from it. Runs after T28.3, which
  changes how labels are declared.
- **D03-src-core-003.** The `OSError/UnicodeError` and `ValueError/yaml.YAMLError` → `RegistryValidationError`
  translation is written twice. Add `load_yaml_mapping_for_registry(path, source)` to `common/yaml_utils.py`,
  delete `_load_yaml`, and call it from both loaders.
- **D03-src-core-006.** `_merge_core_types` and `_merge_custom_node_types` run the same two-phase loop. Extract one
  private `_merge_typed_node_fields(...)`; the collision guard stays in `_merge_custom_node_types`.

RED anchor: a new test fails today: building the registry must read each `base_nodes/*.yaml` exactly once (patch
`Path.read_text` or the YAML loader and count calls per path).
Validation:
- the targeted pytest;
- `pytest tests/unit/config tests/unit/conformance -q -k "registry or contract_loader or labels"`;
- `make check`.

Done when:
- the test passes;
- `grep -c "def _load_yaml" src/npc_engine/type_registry/base_contract_loader.py` is 0;
- `make check` is green.

LOC: about −70 non-test (src). ✅ AUTO (T37.1, 2026-12-04)

- [x] **T37.2** One config-path resolver; load engine contracts once
Files: `src/npc_engine/config_validators.py` :113-133,148-168,274-294; `src/npc_engine/scripts/check_contracts.py`
:39-41,69-73; tests.
Deps: T32.6
Spec:
- **D03-src-core-002.** `check_game_schema_path`, `check_llm_config_path` and `check_package_data_path` differ only in
  their error message. Extract `_resolve_config_path(value, project_root, field_name)`; each public validator
  becomes one delegating line with its current signature and message.
- **D03-src-core-005.** `check_contracts.py` calls `load_engine_contracts()` twice on one directory. Pass the loaded
  list into `_check_test_paths_exist`, and delete its now-unreachable `except ContractValidationError: return []`.

RED anchor: a new test fails today: running `check_contracts.main` must call `load_engine_contracts` exactly once.
Validation:
- the targeted pytest;
- `pytest tests/unit/config/test_config_validators.py -q`;
- `make check`.

Done when:
- the test passes, and the existing validator tests pass unchanged;
- `make check` is green.

LOC: about −33 non-test (src). ✅ AUTO (T37.2, 2026-12-04)

- [x] **T37.3** Cap the request body and the unbounded lists at the API boundary
Files: `src/npc_engine/main.py` :259-277 (`create_app`); a new
`src/npc_engine/api/body_size_limit.py`; `src/npc_engine/config.py`; `.env.example`;
`src/npc_engine/engines/dialogue/dialogue_models.py` :54,133,155; tests.
Deps: T37.1, T37.2, T34.5, T32.2, T32.5b, T32.3b2, T32.4
Spec: CLAUDE.md "Input caps at the API boundary".
- **D01-001.** No ASGI body-size cap exists, so a multi-megabyte body reaches JSON parsing before any Pydantic
  validation. Add a pure-ASGI middleware (no new dependency) that answers 413 when `Content-Length` exceeds
  `Settings.MAX_REQUEST_BODY_BYTES`, or when the streamed body passes it without a header. Default 65,536. Add the
  setting to `.env.example`. WebSocket frames are out of scope.
- **D01-003.** `DialogueRequest.explicit_node_ids` (`:54`) is the one unbounded list: give it `max_length=50`.
- **D01-007.** `DialogueGeneration.learned_facts` (`:133`, and `:155`) is LLM-authored text stored as NPC memory with
  no cap. Do not reject the generation: a validator keeps the first 5 facts and truncates each to 200 characters,
  as named constants, the same clamp-not-reject approach T25.5 took for relation deltas.

The response model is unchanged. `make check-api-contract` must pass; if it reports a break, halt `needs-decision`.
RED anchor: three tests fail today: a 70,000-byte POST to `/v1/dialogue` returns 413; 51 `explicit_node_ids` fail
validation with 422; a generation with 8 facts of 500 characters validates to 5 facts of 200.
Validation:
- the targeted pytest;
- `make check-api-contract`;
- `make check-dead-surface`;
- `make check`.

Done when:
- the three tests pass;
- `make check` is green.

LOC: about +45 non-test (src). ✅ AUTO (T37.3, 2026-12-06)

- [x] **T37.4** Refuse to start outside dev with rate limiting off
Files: `src/npc_engine/config_validators.py`; `src/npc_engine/config.py` :26-31,411-417; tests.
Deps: T37.1, T37.2
Spec: D01-002. `RATE_LIMIT_ENABLED` (`config.py:293`) is the one safety switch with no staging/prod guard. Add
`check_rate_limit_enabled(enabled, env)` to `config_validators.py`, modelled on `check_idempotency_enforced`
(`:74-88`, same docstring shape, raises `ValueError` when `enabled` is false and `env != "dev"`), and call it from
`_validate_production_safety`.
RED anchor: a test fails today: `Settings(ENV="prod", RATE_LIMIT_ENABLED=False, <valid secrets>)` must raise
`ValidationError`; the same with `ENV="dev"` must not.
Validation:
- the targeted pytest;
- `pytest tests/unit/config -q`;
- `make check`.

Done when:
- the test passes;
- `make check` is green.

LOC: about +15 non-test (src). ✅ AUTO (T37.4, 2026-12-06)

- [x] **T37.5** Make `write_session_turns` atomic
Files: `src/npc_engine/graph/infra/session_persistence.py` :87-98; tests in `tests/unit/graph/` or
`tests/unit/engines/test_session_store_persistence.py`.
Deps: T37.1, T37.2
Spec: D10-graph-001. `write_session_turns` runs `_CYPHER_DELETE_PAIR_TURNS` and `_CYPHER_CREATE_TURNS` as two
auto-commit statements; a crash or a dropped connection between them loses the pair's whole dialogue history.
Run both in one transaction through the existing `run_in_tx(session, work)` helper, so a failed CREATE rolls back
the DELETE. No Cypher text changes.
RED anchor: a unit test fails today: with a fake session whose CREATE raises, the DELETE must not be committed (the
fake records statements per transaction and whether it committed).
Validation:
- the targeted pytest;
- `pytest tests/unit/graph tests/unit/engines -q -k session`;
- `make check`.

Done when:
- the test passes;
- `make check` is green.

LOC: about +5 non-test (src). ✅ AUTO (T37.5, 2026-12-06)

- [x] **T37.6** Bound the in-process dialogue context caches
Files: `src/npc_engine/retrieval/dialogue_context/dialogue_context_cache.py` :33-144; tests in
`tests/unit/retrieval/test_dialogue_context_cache.py`.
Deps: T37.1, T37.2, T34.3b
Spec: D15-005. Both sub-caches in `PartialDialogueContextCache` grow without bound: every NPC write changes
`npc_last_graph_updated_at`, which orphans the old key. Store each in an `OrderedDict` and evict the least recently
used entry once it holds more than `_MAX_ENTRIES_PER_CACHE = 400` (a module constant). Reads move a hit to the end.
Respect the existing locking.
RED anchor: a test fails today: after 401 distinct inserts each sub-cache holds 400 entries and the first key is gone.
Validation:
- the targeted pytest;
- `pytest tests/unit/retrieval -q`;
- `make check`.

Done when:
- the test passes;
- `make check` is green.

LOC: about +20 non-test (src). ✅ AUTO (T37.6, 2026-12-06)

- [x] **T37.7** Gossip pair selection fetches goal data concurrently, at depth 3
Files: `src/npc_engine/engines/gossip/pair_selector.py` :78-100; `tests/unit/engines/test_gossip_n_plus_one.py` or a
new test; `scripts/rules_baseline.txt`.
Deps: none
Spec: D15-002, D03-src-engines-002. `select_pairs` awaits `_fetch_goal_target_ids` and then
`_fetch_known_node_ids` once per NPC in two serial loops (O(2N) round-trips per gossip tick), and nests to depth 4.
Extract `_build_goal_alignment_map(repo, unique_ids, rows)` that gathers both fetches with `asyncio.gather`, bounded
by an `asyncio.Semaphore` of `_GOAL_FETCH_CONCURRENCY = 8` (CLAUDE.md "bounded gather"). Confirm first that each
repository call opens its own session (`gossip_repository.py:52-56`); if one shares a session, keep the calls
serial and only fix the depth. Results are identical: gossip stays deterministic.
RED anchor: the depth counter prints 4 today and must print 3 or less:
`python -c "import ast,sys;f,n=sys.argv[1:];t=ast.parse(open(f,encoding='utf-8').read());B=(ast.If,ast.For,ast.AsyncFor,ast.While,ast.With,ast.AsyncWith,ast.Try);d=lambda x,k=0:max([k]+[d(c,k+isinstance(c,B)) for c in ast.iter_child_nodes(x)]);print(max(d(x) for x in ast.walk(t) if isinstance(x,(ast.FunctionDef,ast.AsyncFunctionDef)) and x.name==n))" src/npc_engine/engines/gossip/pair_selector.py select_pairs`
Validation:
- the depth counter;
- `pytest tests/unit/engines tests/unit/graph -q -k "gossip or pair"`;
- `make check`.

Done when:
- the counter prints 3 or less;
- a test shows the fetches overlap (two stubbed fetches each wait on an event the other sets);
- the `R006|...pair_selector.py::select_pairs` row is gone from `scripts/rules_baseline.txt` if the function no
  longer violates;
- `make check` is green.

LOC: about −5 non-test (src). ✅ AUTO (T37.7, 2026-12-06)

- [x] **T37.8** Tick-loop small fixes
Files: `src/npc_engine/scheduler/tick_scheduler.py` (`_advance_ticks`, and the `_max_per_minute` read);
`src/npc_engine/scheduler/tick_autopilot.py` :90; `src/npc_engine/scheduler/tick_budget_guard.py`; tests.
Deps: T31.2, T33.1, T32.5b, T37.1, T37.2
Spec: runs after T31.2 and T33.1, which reshape `tick_scheduler.py`; find the code by name, not line. D10-tick-006
(a `TickLease` status fix) is dropped: T41.3 deletes the lease (DEC-362).
- **D10-tick-007.** `_advance_ticks` reads `world_state` before the loop and again at the top of every iteration.
  Delete the pre-loop read; when the range is empty, read it once after the loop so the return value is unchanged.
  `tests/unit/scheduler/test_advance_rereads_world_state.py` must still pass.
- **D10-tick-008.** `TickAutopilot` and `TickScheduler` read `self._budget_guard._max_per_minute`. Add a read-only
  `max_per_minute` property to `TickBudgetGuard` and use it.

RED anchor: tests fail today: advancing N ticks calls `get_world_state` N times; `grep -rn "_budget_guard._max_per_minute" src` prints 2 lines and must print none.
Validation:
- the targeted pytest;
- `pytest tests/unit/scheduler tests/unit/engines -q -k "tick"`;
- `make check`.

Done when:
- the tests pass and the grep prints nothing;
- `make check` is green.

LOC: about +2 non-test (src). ✅ AUTO (T37.8, 2026-12-06)

- [x] **T37.9** Update LOC baseline — superseded by DEC-379 (2026-12-06), not run
*Phase last.*
Files: `scripts/loc_baseline.txt`.
Deps: T37.1, T37.2, T37.3, T37.4, T37.5, T37.6, T37.7, T37.8

This is the phase's last task: run `python scripts/check_loc_ratchet.py --update`.
RED anchor: `python scripts/check_loc_ratchet.py` exits non-zero (total does not equal the last committed baseline).
Validation:
- `python scripts/check_loc_ratchet.py --update`;
- `make check`.

Done when:
- `scripts/loc_baseline.txt` total equals the measured count;
- `make check` is green.

LOC: 0 non-test. Phase T37 total ≈ −21.

---

# SPRINT 29 — Audit-2026-11 backlog: functions inside the limits

**Self-contained goal:** the functions the audit found over 40 AST statements (DEC-335) or deeper than 3 levels are
split, and the duplicated LLM-adapter error chain is one helper. Runs after T31.5, so the gate counts statements.

### Phase T38

The two counters these tasks use, for `<file> <function>`:
- statements: `python -c "import ast,sys;f,n=sys.argv[1:];t=ast.parse(open(f,encoding='utf-8').read());print(max(sum(isinstance(s,ast.stmt) for s in ast.walk(x))-1 for x in ast.walk(t) if isinstance(x,(ast.FunctionDef,ast.AsyncFunctionDef)) and x.name==n))"`
- depth: `python -c "import ast,sys;f,n=sys.argv[1:];t=ast.parse(open(f,encoding='utf-8').read());B=(ast.If,ast.For,ast.AsyncFor,ast.While,ast.With,ast.AsyncWith,ast.Try);d=lambda x,k=0:max([k]+[d(c,k+isinstance(c,B)) for c in ast.iter_child_nodes(x)]);print(max(d(x) for x in ast.walk(t) if isinstance(x,(ast.FunctionDef,ast.AsyncFunctionDef)) and x.name==n))"`

- [x] **T38.1** One HTTP-error translation for the LLM adapters
Files: `src/npc_engine/engines/llm/ollama_adapter.py`, `src/npc_engine/engines/llm/openai_adapter.py`; a new
`src/npc_engine/engines/llm/http_errors.py`; `src/npc_engine/engines/llm/factory.py` (the extension-point comment);
tests in `tests/unit/llm/`.
Deps: T26.1, T31.1
Spec: runs after T26.1 (deletes the `stream` methods) and T31.1 (self-registration).
- **D03-src-engines-010** (rule 7). Each adapter repeats `httpx.TimeoutException → LLMTimeoutError`,
  `HTTPStatusError → LLMRequestError("http_error:NNN")`, `HTTPError → LLMRequestError("http_error")`. Put the
  translation in one function or context manager in `http_errors.py`; both adapters use it. Error types and
  messages are unchanged.
- **D02-008.** In the factory's extension-point comment, add: a backend that needs new credentials adds a `Settings`
  field, reads it in its registration code, and adds an `.env.example` line in the same change, or
  `check-dead-surface` fails.

RED anchor: `grep -c "except httpx.TimeoutException" src/npc_engine/engines/llm/ollama_adapter.py src/npc_engine/engines/llm/openai_adapter.py`
prints a count above 0 for each today and must print 0 for each.
Validation:
- `pytest tests/unit/llm -q`;
- `make check`.

Done when:
- the grep prints 0 for both files;
- a test maps each of the three httpx errors to its engine error through the helper;
- `make check` is green.

LOC: about −20 non-test (src). ✅ AUTO (T38.1, 2026-12-04)

- [x] **T38.2** `NoReturn` instead of `assert` in the graph writers; flatten the treaty check
Files: `src/npc_engine/graph/economy/currency_writer.py` :180; `src/npc_engine/graph/economy/item_writer.py` :94;
`src/npc_engine/graph/quest/quest_writer.py` :217; `src/npc_engine/graph/political/treaty_service.py` :191-237;
`scripts/rules_baseline.txt`; tests.
Deps: T28.1, T29.1, T38.1, T38.6
Spec:
- **D03-src-graph-004.** Three `assert record is not None` lines narrow a type after an always-raising helper; under
  `python -O` they vanish. Annotate the three `_raise_*` helpers `-> NoReturn` and delete the asserts.
- **D03-src-graph-005.** `check_treaty_conditions_mechanical` nests to depth 4 and does decode, read, loop and write
  in one body. Extract `_decode_conditions(conditions_json)`. If T29.1 or T28.1 deleted the function, skip this part
  and say so in the commit body.

RED anchor: `git grep -c "assert record is not None" -- src/npc_engine/graph` prints 3 today and must print 0; the depth
counter on `treaty_service.py check_treaty_conditions_mechanical` prints 4 and must print 3 or less.
Validation:
- `pytest tests/unit/graph tests/unit/engines -q -k "currency or item or quest or treaty"`;
- `make check`.

Done when:
- the grep prints 0, the counter prints 3 or less (or the function is gone);
- `make check` is green.

LOC: about +2 non-test (src). ✅ AUTO (T38.2, 2026-12-07)

- [x] **T38.3** Split `main.lifespan` into startup and teardown helpers
Files: `src/npc_engine/main.py` :106-247; `scripts/rules_baseline.txt`; tests in `tests/unit/api/`.
Deps: T29.1, T32.1, T32.2, T32.5b, T37.3, T38.1, T38.6
Spec: D04-src-api-004, D03-src-api-003. `lifespan` is 91 AST statements at depth 4. D03-src-api-003 asked for a
higher ceiling for lifespans; DEC-335 refused every exemption, so split it. Runs after T29.1 (removes the Redis
calls) and T32.1/T32.2 (app wiring). Extract `_clear_singleton_caches()`, `_connect_infrastructure(...)`,
`_warm_up_services(...)`, `_start_background_tasks(...)` returning a frozen dataclass of task handles, and
`_teardown(handles, ...)`; `lifespan` keeps the `try/finally` and calls them in order. Startup and shutdown order are
unchanged.
RED anchor: the statement counter on `src/npc_engine/main.py lifespan` prints 91 today and must print 40 or less.
Validation:
- the counter, and the depth counter (3 or less) on the same function;
- `pytest tests/unit/api -q -k "main or lifespan or reconciler or warmup"`;
- `make check`.

Done when:
- both counters are within limits;
- the `R006|src/npc_engine/main.py::lifespan` row is gone;
- `make check` is green.

LOC: about +12 non-test (src). ✅ AUTO (T38.3, 2026-12-07)

- [x] **T38.4** Delete the stale `post_interaction` baseline row
Files: `scripts/rules_baseline.txt`.
Deps: T30.4c
Spec: D03-src-api-002, D04-src-api-005 asked to flatten `post_interaction`, but T30.4c (`0a3dd8b5`, DEC-348) deleted
`src/npc_engine/api/routes/dialogue/interaction.py`, so there is nothing to flatten. Its row
`R006|src/npc_engine/api/routes/dialogue/interaction.py::post_interaction` (`scripts/rules_baseline.txt:16`) is
stale: delete it and tick, naming `0a3dd8b5` in the commit body. Touch no other row.
RED anchor: `grep -c "interaction.py::post_interaction" scripts/rules_baseline.txt` prints 1 today and must print 0.
Validation:
- the grep;
- `make check-rules`;
- `make check`.

Done when:
- the grep prints 0;
- `make check` is green.

LOC: 0 non-test. ✅ AUTO (T38.4, 2026-12-07)

- [x] **T38.5** Split the two seeders' `seed_all`
Files: `demo_game/seeds/seed.py` :128 (`seed_all`); `demo_game/seeds/worlds/seed_village_world.py` (`seed_all`, moved
there by T30.5); tests under `demo_game/tests/` and `tests/unit/seeds/`.
Deps: T30.5, T38.1, T38.6
Spec: D03-demo-dashboard-e2e-004, D03-scripts-packaging-root-006. `seed.py:seed_all` is 105 AST statements;
`seed_village_world.py:seed_all` is 45. Promote each numbered dependency section into a private helper in the same
order (`_seed_locations`, `_seed_factions`, `_seed_characters`, `_seed_relations`, …, following the section comments
and the docstring's dependency list); `seed_all` calls them in order and tallies results. The seeded graph is
identical: NPC ids are stable (CLAUDE.md). Leave `seed_tavern_world.py` alone (35 statements).
RED anchor: the statement counter prints 105 for `demo_game/seeds/seed.py seed_all` and 45 for the village seeder today;
both must print 40 or less.
Validation:
- both counters;
- `make test-demo`;
- `pytest tests/unit/seeds -q`;
- `make check`.

Done when:
- both counters print 40 or less;
- the seed tests pass unchanged;
- `make check` is green.

LOC: about +10 non-test (demo_game). ✅ AUTO (T38.5, 2026-12-07)

- [x] **T38.6** Depth 3 in `check_dead_surface` and `check_migrations`
Files: `scripts/check_dead_surface.py` :176-215; `check_migrations.py` :64-83 (in `scripts/gates/` after T35.7b); their
tests under `tests/unit/scripts/`.
Deps: T35.7b
Spec: D03-scripts-packaging-root-004, D03-scripts-packaging-root-008. `_scan_glob_call_dirs` nests to depth 5:
extract `_collect_ast_simple_assignments(tree) -> dict[str, str]`. `_declared_pairs` nests to depth 4: extract
`_extract_pair_from_elts(elts)`. Gate output is unchanged on the real tree.
RED anchor: the depth counter prints 5 for `scripts/check_dead_surface.py _scan_glob_call_dirs` and 4 for
`_declared_pairs` today; both must print 3 or less.
Validation:
- both counters;
- `make check-dead-surface` and `make check-migrations` print the same result as before;
- `pytest tests/unit/scripts -q -k "dead_surface or migrations"`;
- `make check`.

Done when:
- both counters print 3 or less;
- `make check` is green.

LOC: about −10 non-test (scripts). ✅ AUTO (T38.6, 2026-12-07)

- [x] **T38.7** Split the two e2e story scenarios into acts
Files: `e2e/scenarios/scenario_demo_video.py` :79; `e2e/scenarios/scenario_demo.py` :70.
Deps: T30.4, T32.3b3, T32.3c
Spec: D03-demo-dashboard-e2e-006. `test_demo_video_scenario` is 67 AST statements and `test_demo_phase3_story` 116.
The finding asked for an e2e exemption; DEC-335 refused every exemption. Extract one private helper per narrative act
(`_setup_world(client)`, `_act1_…(client, narrator)`, …), each taking the shared `http_client` and narrator; the test
calls them in order. Runs after T30.4, which repoints these scenarios at the surviving routes. Requests, order and
assertions are unchanged.
RED anchor: the statement counter prints 67 and 116 for the two test functions today; both must print 40 or less.
Validation:
- both counters;
- `pytest e2e/scenarios --collect-only -q` collects both;
- `make check`.

Done when:
- both counters print 40 or less;
- `make check` is green.

LOC: 0 non-test (`e2e/` is outside the ratchet). ✅ AUTO (T38.7, 2026-12-07)

- [x] **T38.8** Update LOC baseline — superseded by DEC-379 (2026-12-06), not run
*Phase last.*
Files: `scripts/loc_baseline.txt`.
Deps: T38.1, T38.2, T38.3, T38.4, T38.5, T38.6, T38.7

This is the phase's last task: run `python scripts/check_loc_ratchet.py --update`.
RED anchor: `python scripts/check_loc_ratchet.py` exits non-zero (total does not equal the last committed baseline).
Validation:
- `python scripts/check_loc_ratchet.py --update`;
- `make check`.

Done when:
- `scripts/loc_baseline.txt` total equals the measured count;
- `make check` is green.

LOC: 0 non-test. Phase T38 total ≈ −16.

---

# SPRINT 30 — Audit-2026-11 backlog: tests that can fail, and the gates that say so

**Self-contained goal:** the test-quality gate catches the bypass patterns, the demo test and type baselines move
toward zero, shared test helpers exist once, and the uncovered auth and graph write paths have tests. The repository
base class comes first and funds the phase.

### Phase T39

- [x] **T39.1a** One session helper for the graph repositories: the base class, and repositories `chapter` to `event`
Files: a new `src/npc_engine/graph/repositories/repository_base.py`; `chapter_repository.py`, `character_read_repository.py`, `dialogue_repository.py`, `economy_repository.py`, `emotion_bootstrap_repository.py`, `emotion_repository.py`, `event_repository.py` in `src/npc_engine/graph/repositories/`; tests in `tests/unit/graph/`.
Deps: none
Spec: D03-src-graph-001 (rule 7). 31 repository modules repeat `await self._graph_db.connect()` then
`async with self._graph_db.get_session() as session:` in every method, and a new method that forgets `connect()`
fails only at run time. Split from T39.1 on 2026-11-19 into four batches by file name (146 sites in all).
This batch adds the concrete base class `Neo4jRepositoryBase` (its constructor takes `graph_db`), with one private async helper that connects and yields a session. It is not a Protocol: no new abstraction boundary.
Derive each repository in this batch from `Neo4jRepositoryBase`, and replace each connect-then-session pair
with its helper. Public method signatures are unchanged. A method the helper cannot cover stays, and the commit body
names it.
RED anchor: `git grep -c "await self._graph_db.connect()" -- src/npc_engine/graph/repositories/chapter_repository.py src/npc_engine/graph/repositories/character_read_repository.py src/npc_engine/graph/repositories/dialogue_repository.py src/npc_engine/graph/repositories/economy_repository.py src/npc_engine/graph/repositories/emotion_bootstrap_repository.py src/npc_engine/graph/repositories/emotion_repository.py src/npc_engine/graph/repositories/event_repository.py` totals 30 today, and must total 0 (or only the methods the commit body names).
Validation:
- the grep;
- `pytest tests/unit/graph -q`;
- `make check`.

Done when: the grep meets the anchor, and `make check` is green.
LOC: about −30 non-test (src). ✅ AUTO (T39.1a, 2026-12-07)

- [x] **T39.1b** Repositories `gossip` to `need` use the session helper
Files: `gossip_repository.py`, `idempotency_repository.py`, `intent_repository.py`, `interaction_repository.py`, `investigation_repository.py`, `knowledge_repository.py`, `memory_consolidation_repository.py`, `memory_repository.py`, `need_repository.py` in `src/npc_engine/graph/repositories/`; tests in `tests/unit/graph/`.
Deps: T39.1a
Spec: D03-src-graph-001 (rule 7). 31 repository modules repeat `await self._graph_db.connect()` then
`async with self._graph_db.get_session() as session:` in every method, and a new method that forgets `connect()`
fails only at run time. Split from T39.1 on 2026-11-19 into four batches by file name (146 sites in all).
Derive each repository in this batch from `Neo4jRepositoryBase`, and replace each connect-then-session pair
with its helper. Public method signatures are unchanged. A method the helper cannot cover stays, and the commit body
names it.
RED anchor: `git grep -c "await self._graph_db.connect()" -- src/npc_engine/graph/repositories/gossip_repository.py src/npc_engine/graph/repositories/idempotency_repository.py src/npc_engine/graph/repositories/intent_repository.py src/npc_engine/graph/repositories/interaction_repository.py src/npc_engine/graph/repositories/investigation_repository.py src/npc_engine/graph/repositories/knowledge_repository.py src/npc_engine/graph/repositories/memory_consolidation_repository.py src/npc_engine/graph/repositories/memory_repository.py src/npc_engine/graph/repositories/need_repository.py` totals 48 today, and must total 0 (or only the methods the commit body names).
Validation:
- the grep;
- `pytest tests/unit/graph -q`;
- `make check`.

Done when: the grep meets the anchor, and `make check` is green.
LOC: about −60 non-test (src). ✅ AUTO (T39.1b, 2026-12-07)

- [x] **T39.1c** Repositories `planning` to `quest_generation` use the session helper
Files: `planning_repository.py`, `player_location_read_repository.py`, `player_model_repository.py`, `political_repository.py`, `proactive_memory_read_repository.py`, `quest_generation_repository.py` in `src/npc_engine/graph/repositories/`; tests in `tests/unit/graph/`.
Deps: T39.1a
Spec: D03-src-graph-001 (rule 7). 31 repository modules repeat `await self._graph_db.connect()` then
`async with self._graph_db.get_session() as session:` in every method, and a new method that forgets `connect()`
fails only at run time. Split from T39.1 on 2026-11-19 into four batches by file name (146 sites in all).
Derive each repository in this batch from `Neo4jRepositoryBase`, and replace each connect-then-session pair
with its helper. Public method signatures are unchanged. A method the helper cannot cover stays, and the commit body
names it.
RED anchor: `git grep -c "await self._graph_db.connect()" -- src/npc_engine/graph/repositories/planning_repository.py src/npc_engine/graph/repositories/player_location_read_repository.py src/npc_engine/graph/repositories/player_model_repository.py src/npc_engine/graph/repositories/political_repository.py src/npc_engine/graph/repositories/proactive_memory_read_repository.py src/npc_engine/graph/repositories/quest_generation_repository.py` totals 31 today, and must total 0 (or only the methods the commit body names).
Validation:
- the grep;
- `pytest tests/unit/graph -q`;
- `make check`.

Done when: the grep meets the anchor, and `make check` is green.
LOC: about −40 non-test (src). ✅ AUTO (T39.1c, 2026-12-07)

- [x] **T39.1d** Repositories `quest` to `world_state` use the session helper
Files: `quest_repository.py`, `quest_reward_repository.py`, `relation_phase_write_repository.py`, `relation_read_repository.py`, `reputation_repository.py`, `routine_repository.py`, `scheming_repository.py`, `story_pacing_repository.py`, `world_state_repository.py` in `src/npc_engine/graph/repositories/`; tests in `tests/unit/graph/`.
Deps: T39.1a, T39.1b, T39.1c
Spec: D03-src-graph-001 (rule 7). 31 repository modules repeat `await self._graph_db.connect()` then
`async with self._graph_db.get_session() as session:` in every method, and a new method that forgets `connect()`
fails only at run time. Split from T39.1 on 2026-11-19 into four batches by file name (146 sites in all).
Derive each repository in this batch from `Neo4jRepositoryBase`, and replace each connect-then-session pair
with its helper. Public method signatures are unchanged. A method the helper cannot cover stays, and the commit body
names it.
RED anchor: `git grep -c "await self._graph_db.connect()" -- src/npc_engine/graph/repositories/quest_repository.py src/npc_engine/graph/repositories/quest_reward_repository.py src/npc_engine/graph/repositories/relation_phase_write_repository.py src/npc_engine/graph/repositories/relation_read_repository.py src/npc_engine/graph/repositories/reputation_repository.py src/npc_engine/graph/repositories/routine_repository.py src/npc_engine/graph/repositories/scheming_repository.py src/npc_engine/graph/repositories/story_pacing_repository.py src/npc_engine/graph/repositories/world_state_repository.py` totals 37 today, and must total 0 (or only the methods the commit body names).
Validation:
- the grep;
- `pytest tests/unit/graph -q`;
- `make check`.

Done when: the grep meets the anchor, and `git grep -c "await self._graph_db.connect()" -- src/npc_engine/graph/repositories` totals at most 1 (the base class) or the commit bodies of T39.1a-d list every unconverted method, and `make check` is green.
LOC: about −60 non-test (src). ✅ AUTO (T39.1d, 2026-12-07)

- [x] **T39.2** The test-quality gate catches the remaining bypass patterns
Files: `scripts/check_test_quality.py` :43 and the pattern list; `tests/unit/scripts/test_check_test_quality.py`;
the tests it newly flags under `tests/`.
Deps: T34.4, T39.1
Spec: rule 5. D07-a-001, D04-tests-004. Add four detectors:
- `inspect.isclass` in the existence-only function list;
- a test whose only assertions are `is not None` / `is None`;
- source-grep tests: a `.read_text()` result followed by `assert "<literal>" in <that variable>`;
- absence guards: `assert not <path>.exists()` (or the `if <path>.exists(): … assert False` form) on a path under
  `src/`.

`scripts/check_test_quality_baseline.txt` is `0`, so every newly flagged test is rewritten to assert behaviour or
deleted in the same commit; list each in the commit body. Run after T34.4, which deletes most of them.
RED anchor: four fixture tests in `test_check_test_quality.py`, one per pattern, fail today (no violation reported).
Validation:
- `pytest tests/unit/scripts/test_check_test_quality.py -v`;
- `make check-test-quality`;
- `make check`.

Done when:
- the four tests pass;
- `make check-test-quality` passes with the baseline still `0`;
- `make check` is green.

LOC: about +45 non-test (scripts). ✅ AUTO (T39.2, 2026-12-07)

- [x] **T39.3** Drive the demo test-quality baseline to zero
Files: `demo_game/tests/**`; `scripts/check_test_quality_demo_baseline.txt`.
Deps: T23, T32.1d1, T32.3b2, T32.3c, T35.5, T39.2
Spec: rule 5. D04-demo-dashboard-e2e-001, D03-demo-dashboard-e2e-005, D07-b-003. The demo baseline was 50; T23 deletes
the UI tests and re-ratchets it. For each remaining violation that `make check-test-quality` lists for
`demo_game/tests`:
- **NO_ASSERTION:** assert an observable result (a return value, a mock call, a state change);
- **EXISTENCE_ONLY:** assert the value; a `hasattr` followed by a value assertion is deleted
  (`test_sev37_demo_hygiene.py:32,121,144`); `ArcChoice` members become one set comparison;
- **CONSTANT_EQ_LITERAL:** delete (`test_branch_node.py:117` and any survivor).

Then set the baseline to the new count, which must be 0.
RED anchor: `cat scripts/check_test_quality_demo_baseline.txt` prints a number above 0 today and must print 0.
Validation:
- `make check-test-quality`;
- `make test-demo`;
- `make check`.

Done when:
- the baseline file holds `0`;
- `make check` is green.

LOC: 0 non-test. ✅ AUTO (T39.3, 2026-12-07)

- [x] **T39.4a** Lower the demo mypy baseline: the first 25
Files: `demo_game/**/*.py` (not tests); `.mypy_baseline_demo`.
Deps: T23, T32.3b2, T32.3c, T35.5, T38.5
Spec: D03-demo-dashboard-e2e-003. `.mypy_baseline_demo` has never moved (70 on 2026-11-19). Fix the cheapest errors
first (missing return annotations, `Any` returns), with no behaviour change, then run `make type-demo-update`. Split
from T39.4 (2026-11-19) so that each session fixes about 25.
RED anchor: `cat .mypy_baseline_demo` prints a value today; after the task it must be at most 0, or at least 25 lower,
whichever is higher.
Validation:
- `make type-demo`;
- `make test-demo`;
- `make check`.

Done when: `.mypy_baseline_demo` meets the anchor (state both values in the commit body), and `make check` is green.
LOC: about 0 non-test (demo_game). ✅ AUTO (T39.4a, 2026-12-07)

- [x] **T39.4b** Lower the demo mypy baseline: the next 25
Files: `demo_game/**/*.py` (not tests); `.mypy_baseline_demo`.
Deps: T39.4a
Spec: as T39.4a. Together, T39.4a and T39.4b lower the baseline by at least 50 from the value T23 left, or to 0.
RED anchor: `cat .mypy_baseline_demo` prints T39.4a's value today; after the task it must be at most 0, or at least
25 lower, whichever is higher.
Validation:
- `make type-demo`;
- `make test-demo`;
- `make check`.

Done when: `.mypy_baseline_demo` meets the anchor (state both values in the commit body), and `make check` is green.
LOC: about 0 non-test (demo_game). ✅ AUTO (T39.4b, 2026-12-07)

- [x] **T39.5** Shared unit-test helpers: one `_patch_graph_calls`, one long test split, depth 3
Files: `tests/unit/retrieval/test_context_builder.py` :53-165; `tests/unit/engines/test_player_relation_context.py`
:58-164; `tests/unit/retrieval/conftest.py` or `tests/unit/conftest.py`;
`tests/unit/retrieval/test_context_metrics_observability_v14.py` :49-172;
`tests/unit/retrieval/test_context_slot_contract.py` :63-80.
Deps: T34.3a, T39.2
Spec: DEC-335 (statement counting applies to tests).
- **D03-tests-001, D03-tests-007.** `_patch_graph_calls` is written out twice (80 and 76 statements). Put one copy
  in a conftest fixture, building the trivial async fakes with `AsyncMock(return_value=…)` instead of hand-written
  `async def`s, and delete both local copies. The finding counted six modules; two define it today.
- **D03-tests-005.** `test_context_builder_emits_tier_item_and_token_metrics` is 79 statements: split it into one
  test per metric family over a shared fixture.
- **D03-tests-006.** `_producer_keys` nests to depth 5: extract `_extract_key_from_keyword(kw)`.

RED anchor: `git grep -c "def _patch_graph_calls" -- tests` prints 2 today and must print 0; the statement counter (as in
T38) on the metrics test prints 79 and must print 40 or less.
Validation:
- `pytest tests/unit/retrieval tests/unit/engines/test_player_relation_context.py -q`;
- `make check`.

Done when:
- the grep prints 0 and the same tests pass (count them before and after);
- `make check` is green.

LOC: 0 non-test; about −150 test. ✅ AUTO (T39.5, 2026-12-07)

- [x] **T39.6** Shared integration-test helpers: one Neo4j skip fixture, a registered `integration` mark
Files: `tests/integration/conftest.py`; the 12 files under `tests/integration/` defining `_skip_if_no_neo4j`;
`tests/unit/scripts/test_check_dead_surface.py` :303-330; a new `tests/integration/test_check_dead_surface_live.py`;
`pyproject.toml` (`[tool.pytest.ini_options].markers`).
Deps: T33.2, T38.6, T39.2
Spec: runs after T33.2, which adds the rollback fixture to the same conftest.
- **D03-tests-004.** 12 integration files each define `_skip_if_no_neo4j()` (13 when the audit counted). Add one
  session-scoped `neo4j_credentials` fixture that skips when the env vars are absent and returns
  `(uri, user, password)`; delete the 12 copies.
- **D03-tests-003.** `TestLiveRepo` in a unit file carries `@pytest.mark.integration`, which is not registered (32
  `PytestUnknownMarkWarning` lines). Move the class to `tests/integration/test_check_dead_surface_live.py` and
  register the `integration` marker.

RED anchor: `git grep -l "def _skip_if_no_neo4j" -- tests/integration | wc -l` prints 12 today and must print 0;
`pytest tests/unit/scripts/test_check_dead_surface.py -q` prints `PytestUnknownMarkWarning` today and must not.
Validation:
- `pytest tests/unit/scripts/test_check_dead_surface.py -q`;
- `pytest tests/integration --collect-only -q`;
- `make check`.

Done when:
- the grep prints 0 and the warning is gone;
- `make check` is green.

LOC: 0 non-test. ✅ AUTO (T39.6, 2026-12-07)

- [x] **T39.7** A test that every cached singleton is cleared between tests
Files: `tests/conftest.py` :14-88; a new `tests/unit/conformance/test_singleton_cleanup.py`.
Deps: T32.5, T33.2
Spec: D03-tests-002, D04-tests-003, D07-b-005. `_clear_all()` lists the `lru_cache` singletons by hand and has missed
7 (`get_knowledge_extraction_engine`, `get_engine_status_store`, `get_agenda_engine`, `get_chapter_engine`,
`get_investigation_engine`, `get_need_decay_engine`, `get_negotiation_store`). Runs after T32.5, which dissolves
`dependency_singletons.py`. Replace the hand list with discovery: walk the `npc_engine.api` modules, collect every
function with a `cache_clear` attribute, and clear each. The new test asserts that discovery finds every
`lru_cache`-wrapped function in those modules, including one added by a fixture module at test time.
RED anchor: the new test fails today: a known singleton missing from `_clear_all()` (any of the seven) is not cleared.
Validation:
- `pytest tests/unit/conformance/test_singleton_cleanup.py -v`;
- `pytest tests/unit/api -q`;
- `make check`.

Done when:
- the test passes;
- `grep -c "cache_clear()" tests/conftest.py` is at most 1;
- `make check` is green.

LOC: 0 non-test. ✅ AUTO (T39.7, 2026-12-07)

- [x] **T39.8** Tests for the auth rejection paths and `graph_reader`
Files: a new `tests/unit/api/test_api_key_unit.py`; a new `tests/unit/graph/test_graph_reader.py`.
Deps: none
Spec:
- **D07-a-007.** `auth/api_key.py`: `validate_bearer_token` with a wrong token (`:49-51`), and
  `resolve_scope_from_authorization` with no matching key (`:78`), the graph-admin key (`:70`) and the graph-write
  key (`:73`), have no unit test.
- **D07-a-003.** `graph/graph_reader.py` has no test file; its public readers are covered only incidentally (30%).
  For each public function still in the file, add a happy path and a no-result path with the `_mock_session`
  pattern from `tests/unit/graph/test_quest_queries_phase6.py`.

No source change. If a test exposes a bug, log an issue rather than fix it here.
RED anchor: `test -f tests/unit/api/test_api_key_unit.py && test -f tests/unit/graph/test_graph_reader.py` fails today.
Validation:
- `pytest tests/unit/api/test_api_key_unit.py tests/unit/graph/test_graph_reader.py -v`;
- `pytest --cov=src/npc_engine/auth --cov=src/npc_engine/graph/graph_reader.py tests/unit/api/test_api_key_unit.py tests/unit/graph/test_graph_reader.py -q`;
- `make check`.

Done when:
- both files pass, with coverage of `auth/api_key.py` and `graph/graph_reader.py` at 90% or more each;
- `make check` is green.

LOC: 0 non-test. ✅ AUTO (T39.8, 2026-12-07)

- [x] **T39.9** Cover the quest repositories' write paths
Files: new or extended tests under `tests/unit/graph/` for `quest_reward_repository.py`, `quest_repository.py`
and `quest_generation_repository.py`.
Deps: T39.1c, T39.1d
Spec: D10-graph-005, D03-src-graph-002. These three repositories sit at 30-42% coverage, and `graph/` at 75.8%
overall; a reward that silently fails to write is player-visible. Use the existing `AsyncMock` session pattern;
`quest_reward_repository.py` first. One test per public method: the happy path and the failure path. No source
change; log an issue for any bug found.
RED anchor: `pytest --cov=src/npc_engine/graph/repositories --cov-report=term tests/unit/graph -q` reports
`quest_reward_repository.py` below 80% today.
Validation:
- the coverage command;
- `make check`.

Done when:
- each of the three files reports 80% or more in the coverage command;
- `make check` is green.

LOC: 0 non-test. ✅ AUTO (T39.9, 2026-12-07)

- [x] **T39.10** Update LOC baseline — superseded by DEC-379 (2026-12-06), not run
*Phase last.*
Files: `scripts/loc_baseline.txt`.
Deps: T39.1a, T39.1b, T39.1c, T39.1d, T39.2, T39.3, T39.4a, T39.4b, T39.5, T39.6, T39.7, T39.8, T39.9

This is the phase's last task: run `python scripts/check_loc_ratchet.py --update`.
RED anchor: `python scripts/check_loc_ratchet.py` exits non-zero (total does not equal the last committed baseline).
Validation:
- `python scripts/check_loc_ratchet.py --update`;
- `make check`.

Done when:
- `scripts/loc_baseline.txt` total equals the measured count;
- `make check` is green.

LOC: 0 non-test. Phase T39 total ≈ −145.

---

# SPRINT 31 — Audit-2026-11 backlog: docs that tell the truth

**Self-contained goal:** `make help` exists, the integration docs name the real paths and headers, the overview
describes the repo, and the dependency manifest says what a studio installs and downloads.

### Phase T40

- [x] **T40.1** Delete the private re-export aliases in `evals/runner.py`
Files: `evals/runner.py` :28-55; `evals/generation_records.py` :25; `tests/unit/evals/test_guard_prefix_scopes.py`
:30-101; `tests/unit/engines/test_eval_runner_guards.py` :16-65.
Deps: T32.3b3, T36.1, T36.2, T36.7
Spec: D03-evals-008 (rule 7). `runner.py` aliases seven `guard_expectations` names under private names
(`_GUARD_PREFIXES`, `_is_guard_case`, …), and callers import them from `runner`. Point every caller at
`guard_expectations` and delete the aliases. This deletion funds the phase.
RED anchor: `grep -cE "^_(GUARD_|FALLBACK_LINES|is_guard_case|guard_expectations|expected_with_guards)" evals/runner.py`
prints 7 today and must print 0.
Validation:
- `pytest tests/unit/evals tests/unit/engines/test_eval_runner_guards.py -q`;
- `make check-evals-rules`;
- `make check`.

Done when:
- the grep prints 0;
- `make check` is green.

LOC: about −15 non-test (evals). ✅ AUTO (T40.1, 2026-12-07)

- [x] **T40.2** Add `make help`; use Docker Compose v2 everywhere
Files: `Makefile` (a `help` target, `.PHONY`, :83, and the remaining `docker-compose` lines); `README.md` :57.
Deps: none
Spec:
- **D12-001, D13-001, D06-014.** `planning/CLAUDE.md` points at `make help`, which exits 2. Add a `help` target that
  prints every target with the comment block above it (an `awk` over the Makefile; no new dependency). CLAUDE.md
  then stays correct as written.
- **D13-004.** `Makefile:83` (`boot-check`), the remaining `docker-compose` lines and `README.md:57` call the v1
  binary, which CI runners no longer ship; every other target uses `docker compose`. Replace them.

RED anchor: `make help` exits 2 today and must exit 0; `grep -nE "^\s.*docker-compose |^docker-compose " Makefile README.md`
prints 4 lines today and must print none (file names like `docker-compose.yml` stay).
Validation:
- `make help | grep -c "^check"` is 1 or more;
- `make -n boot-check`;
- `make check`.

Done when:
- `make help` exits 0 and lists `check` with its comment;
- no command line calls `docker-compose`;
- `make check` is green.

LOC: 0 non-test. ✅ AUTO (T40.2, 2026-12-07)

- [x] **T40.3** Fix the wrong paths, headers and warnings in the integration docs
Files: `docs/INTEGRATION.md` :114,156-160; `docs/API.md` :155; `docs/API_STABILITY.md` :12.
Deps: T30.4, T32.3, T32.1d2, T32.2
Spec: runs after T30.4 and T32.3, which change the route set and the envelope; check each fact against the code
at HEAD. If T30.4 deleted a route named below, delete its doc row instead.
- **D09-001.** INTEGRATION.md lists `WS /v1/dialogue/ws/{npc_id}`; the route is `WS /v1/ws/dialogue`
  (`router_registry.py:90`, `dialogue_ws.py:300`), and `npc_id` travels in the JSON body. Say the socket is not
  per-NPC.
- **D09-009.** INTEGRATION.md says `Idempotency-Key`; the header is `Settings.IDEMPOTENCY_HEADER_NAME`,
  `X-Idempotency-Key` (`config.py:113`), as API.md says.
- **D09-008.** `GET /v1/dialogue/pending` marks the intents it returns as delivered
  (`routes/dialogue/dialogue.py:101-132`). API.md must say it consumes them: call it once per poll cycle, from one
  instance.
- **D09-013.** API_STABILITY.md:12 quotes "149 operations"; that snapshot drifts silently. Delete the line.

RED anchor: `grep -cE "dialogue/ws/\{npc_id\}|[^-]Idempotency-Key" docs/INTEGRATION.md` prints 2 today and must print 0;
`grep -c "149 operations" docs/API_STABILITY.md` is 1 and must be 0.
Validation:
- both greps;
- `make check-readme-paths`;
- `make check`.

Done when:
- both greps print 0;
- API.md's `pending` row says the call consumes the intents;
- `make check` is green.

LOC: 0 non-test. ✅ AUTO (T40.3, 2026-12-07)

- [x] **T40.4** `docs/overview.md` describes the repo; the docstring skill lists every layer
Files: `docs/overview.md`; `.claude/skills/npc-documentation/SKILL.md` :21; the top of each `docker-compose*.yml`;
`README.md` (a short "Running the evals" section).
Deps: T30.5, T31.6, T33.3c, T35.2, T40.2
Spec: runs after T30.5 and T31.6, which settle the layout and add per-folder READMEs.
- **D12-002.** CLAUDE.md and README call `docs/overview.md` the map of "repo layout, stack, and where things live",
  but it covers only the docs layer. Add a "Top-level layout" section: one line per top-level folder, pointing at
  that folder's README.
- **D12-006.** Its `proposals/` row says "Active design proposals awaiting decision"; the folder holds historical
  plan files. Match `planning/README.md`.
- **D02-009.** Under the type-registry entry, add that a new node type is one YAML file plus hand-written Cypher in
  `graph/` for each operation it needs.
- **D12-003.** The skill's `Layer:` field lists 6 of the 18 layers. List all 18, in the order of
  `scripts/check_layers.py`.
- **D05-012.** Give each `docker-compose*.yml` a one-line header comment naming its use (dev stack, test DB, eval
  stack, corpus freeze) and the `make` targets that use it.
- **D08-008.** `requires_world: demo` in 90+ cases implies `make demo-seed`, but nothing says so. Add a README
  section of at most 8 lines: seed, start the eval stack, run one case.

RED anchor: `grep -c "Top-level layout" docs/overview.md` is 0 today and must be 1;
`grep -c "type_registry" .claude/skills/npc-documentation/SKILL.md` is 0 and must be 1 or more.
Validation:
- both greps;
- `make check-readme-paths`;
- `make check`.

Done when:
- both greps meet the anchor, and every `docker-compose*.yml` starts with a comment line;
- `make check` is green.

LOC: 0 non-test. ✅ AUTO (T40.4, 2026-12-07)

- [x] **T40.5** The dependency manifest says what a studio installs and downloads
Files: `pyproject.toml` :15,36-40; `README.md` (a "Models" section) or a new `docs/MODELS.md`.
Deps: T33.3, T33.4, T35.2, T40.4
Spec: runs after T33.3 (`uv`) and T33.4 (licence field). Re-lock with `uv lock` if T33.3 committed `uv.lock`.
- **D04-scripts-packaging-root-003, D13-010, D14-003.** `types-PyYAML` is a type-stub package in the runtime
  dependencies, never imported at run time. Move it to the `dev` extra. This removes a runtime dependency and adds
  none.
- **D14-005.** Beside the `packaging` extra, add a comment that PyInstaller's GPLv2 licence carries a bootloader
  exception permitting non-GPL applications, with the URL of PyInstaller's licence page.
- **D14-007.** List the three models fetched at run time, with source and licence: `qwen2.5:7b` via Ollama
  (`llm_config.yaml`), `all-MiniLM-L6-v2` (`config.py:183`) and `cross-encoder/ms-marco-MiniLM-L-6-v2`
  (`cross_encoder_reranker.py:17`), each Apache-2.0. Take each identifier from the code, not from this line.

RED anchor: `python -c "import tomllib;d=tomllib.load(open('pyproject.toml','rb'));assert not any(x.startswith('types-PyYAML') for x in d['project']['dependencies'])"`
fails today.
Validation:
- the check;
- `UV_PROJECT_ENVIRONMENT=<scratch dir> uv sync --frozen --extra dev` into a throwaway env (never plain
  `uv sync --frozen` on the loop's `.venv`: an exact sync removes the dev extra and the `demo_game/requirements.txt`
  packages, and `type-demo` goes red), or `pip install -e .[dev]` if T33.3 has not landed;
- `make check`.

Done when:
- the check passes;
- the three models are listed with licences;
- `make check` is green.

LOC: 0 non-test. ✅ AUTO (T40.5, 2026-12-07)

- [x] **T40.6** Update LOC baseline — superseded by DEC-379 (2026-12-06), not run
*Phase last.*
Files: `scripts/loc_baseline.txt`.
Deps: T40.1, T40.2, T40.3, T40.4, T40.5

This is the phase's last task: run `python scripts/check_loc_ratchet.py --update`.
RED anchor: `python scripts/check_loc_ratchet.py` exits non-zero (total does not equal the last committed baseline).
Validation:
- `python scripts/check_loc_ratchet.py --update`;
- `make check`.

Done when:
- `scripts/loc_baseline.txt` total equals the measured count;
- `make check` is green.

LOC: 0 non-test. Phase T40 total ≈ −15.

---

# SPRINT 32 — Audit-2026-11 S6b answers: one path each, and less to read

**Self-contained goal:** the owner's S6b answers (D-027 to D-042, DEC-362 to DEC-368) land. Module docstrings carry
only what the gate checks, tick dedup has one store, dead trade and `mutation/` surface is gone, `calibration.py`
is under 800 lines, context reads run concurrently, and the images are pinned. The docstring sweep funds the phase.

### Phase T41

- [x] **T41.1** The documentation rule says what the gate checks
Files: `planning/CLAUDE.md` ("Documentation" lines); `.claude/skills/npc-documentation/SKILL.md`; any template that
prescribes the old module format (find with `grep -rln "Used by:" .claude planning/PATTERNS.md docs`).
Deps: T40.4
Spec: DEC-363 (ACCEPTED, owner D-028; a CLAUDE.md rule change the owner approved). A module docstring is `Layer:`,
`Purpose:` and an optional `Does NOT:`; `__init__.py` adds `Public surface:` (keep its `Package:` line). Drop
`Module:`, `Dependencies:`, `Dependencies injected:` and `Used by:` from the prescribed format, and say why in one
line: the filename and import block already state them, and "Used by" rots. Add to "What does NOT need
documentation": a function whose body is a single delegating call. Do not touch module files here (T41.2 does).
RED anchor: `grep -c "Used by:" .claude/skills/npc-documentation/SKILL.md` prints 1 or more today and must print 0.
Validation:
- the grep;
- `make check-docstrings`;
- `make check`.

Done when: the grep prints 0, CLAUDE.md's Documentation lines match the skill, and `make check` is green.
LOC: 0 non-test. ✅ AUTO (T41.1, 2026-12-07)

- [x] **T41.2** Strip the dropped docstring fields from every module
Files: every `src/npc_engine/**/*.py` and `evals/**/*.py` whose module docstring carries a dropped field;
`src/npc_engine/config.py` (the "Delegate to …" validator docstrings).
Deps: T41.1, T32.7, T33.5, T34.6, T35.8, T36.7, T37.9, T38.8, T39.10, T40.6
Spec: DEC-363. In each file's **module** docstring only (the first statement; never a function or class docstring),
delete the lines `Module:`, `Dependencies:`, `Dependencies injected:` and `Used by:`, each with its continuation
lines (following lines indented past column 0, up to the next `Field:` line or the docstring end). Keep every other
field and its text byte-identical. Do it with a one-off script you run from the session scratch directory and do not
commit. Then delete the docstrings of `config.py`'s validators whose body is one delegating call (13 read
`"""Delegate to …"""` on 2026-11-26); keep docstrings on validators with logic. `scripts/` and tests are out of scope.
RED anchor: `git grep -lE "^(Module|Dependencies|Dependencies injected|Used by):" -- 'src/*.py' 'evals/*.py'` prints
about 450 files today and must print none.
Validation:
- the grep;
- `python -m compileall -q src evals`;
- `make check-docstrings`;
- `make check`.

Done when: the grep prints nothing, `git diff --stat` shows only deletions, and `make check` is green.
LOC: about −1,700 non-test. This deletion funds the phase. ✅ AUTO (T41.2, 2026-12-07)

- [x] **T41.3** Delete `TickLease`: `IdempotencyService` is the only tick-dedup store
Pre-approved: file-deletion, public-interface, graph-schema · owner 2026-11-26 · DEC-362
Files: `src/npc_engine/scheduler/tick_lease.py` (delete); `src/npc_engine/graph/scheduling/tick_lease_queries.py`
(delete); `src/npc_engine/scheduler/tick_scheduler.py` (`lease_repo`, `distributed_lease_enabled`);
`src/npc_engine/main.py` (the `TickLeaseRepository` wiring); `src/npc_engine/api/dependencies_engines/__init__.py`;
`src/npc_engine/config.py` (`DISTRIBUTED_TICK_LEASE_ENABLED`); `.env.example`; docs that name the setting; a new
`scripts/migrations/drop_tick_lease.py`; tests (`tests/integration/test_tick_lease_repository.py` and every test
that builds a lease).
Deps: T33.1, T32.5b, T34.5, T37.8, T38.3, T41.2
Spec: DEC-362, D10-graph-004, D04-src-engines-006. Runs after T33.1, whose two-worker claim test proves
`IdempotencyService` covers the lease's job. If T33.1 is not ticked, halt `blocked-prerequisite T33.1`. Delete the
lease repository, protocol, queries and constraint, the setting and both `TickScheduler` parameters. Add a migration
that drops the `:TickLease` uniqueness constraint and deletes existing `:TickLease` nodes in batches, in the style
of `scripts/migrations/`. Existing `IdempotencyService` retention now covers tick records; add nothing for it.
RED anchor: `git grep -n "TickLease\|DISTRIBUTED_TICK_LEASE_ENABLED" -- src .env.example` prints lines today and must
print none.
Validation:
- the grep;
- `pytest tests/unit/scheduler tests/unit/engines -q -k "tick"`;
- `make check`.

Done when: the grep prints nothing, the migration exists, and `make check` is green.
LOC: about −330 non-test. ✅ AUTO (T41.3, 2026-12-07)

- [x] **T41.4** Delete the unused synchronous trade-dispatch path
Pre-approved: file-deletion, public-interface · owner 2026-11-26 · DEC-364
Files: `src/npc_engine/engines/interaction/dispatch.py` (delete); `src/npc_engine/engines/interaction/trade_handler_sync.py`
(delete); `src/npc_engine/engines/interaction/__init__.py`; `src/npc_engine/api/dependencies.py`
(`get_sync_trade_handler`); `src/npc_engine/main.py` (the `set_trade_handler` wiring); tests
(`tests/unit/engines/test_trade_dispatch.py`, `tests/unit/api/test_interaction_phase1.py`, the `set_trade_handler`
monkeypatches in `tests/unit/api/test_main_*.py`).
Deps: T32.5b, T38.3, T41.2, T41.3
Spec: DEC-364, D04-src-engines-003, D04-src-engines-004 (rule 2). Runs after T32.5b, which also edits
`api/dependencies*.py`. First re-run `git grep -n "dispatch_interaction\|set_trade_handler" -- src demo_game evals
server_ui`; if any caller outside `engines/interaction/`, `api/dependencies.py` and `main.py` appears, halt
`blocked-prerequisite dispatch_interaction-has-a-caller <file>`: DEC-364 assumed none. Delete the path and its tests; then delete any provider the deletion
leaves uncalled (`check-dead-surface` names it). Keep tests in `test_interaction_phase1.py` that cover something
other than `dispatch_interaction`.
RED anchor: `git ls-files src/npc_engine/engines/interaction/dispatch.py` prints a path today and must print nothing.
Validation:
- `git grep -n "set_trade_handler\|dispatch_interaction\|SyncTradeHandler" -- src` prints nothing;
- `pytest tests/unit/engines tests/unit/api -q`;
- `make check`.

Done when: both greps print nothing and `make check` is green.
LOC: about −250 non-test. ✅ AUTO (T41.4, 2026-12-07)

- [x] **T41.5** Fold `mutation/` into `graph/relations/`
Pre-approved: file-deletion, public-interface · owner 2026-11-26 · DEC-365
Files: `git mv src/npc_engine/mutation/delta_log_manager.py src/npc_engine/mutation/modifier_bounds_validator.py
src/npc_engine/graph/relations/`; delete `src/npc_engine/mutation/` (with any README T31.6a wrote);
`src/npc_engine/graph/relations/relation_delta_writer.py`; `scripts/check_layers.py`; `scripts/docstring_audit.py`;
`planning/CLAUDE.md` (layer list); `docs/overview.md` if it lists `mutation/`; tests that import `npc_engine.mutation`.
Deps: T40.4, T41.1, T41.2
Spec: DEC-365, D04-src-graph-001. Point the importers at the new paths. Remove `mutation` from the layer rank map
in `check_layers.py` and the directory-to-layer map in `docstring_audit.py`. In CLAUDE.md, delete the `mutation/`
line, and make the `services/` line name what it holds (content moderation), since it does not hold mutation bounds.
RED anchor: `test -d src/npc_engine/mutation` succeeds today and must fail.
Validation:
- `git grep -n "npc_engine.mutation\|\"mutation\"" -- src scripts tests` prints nothing;
- `make check-layers`;
- `make check-docstrings`;
- `make check`.

Done when: the directory is gone, the grep prints nothing, and `make check` is green.
LOC: about −15 non-test. ✅ AUTO (T41.5, 2026-12-07)

- [x] **T41.6** One moderation module
Pre-approved: file-deletion, public-interface · owner 2026-11-26 · DEC-365
Files: a new `src/npc_engine/services/moderation.py`; delete `src/npc_engine/services/input_moderation.py` and
`src/npc_engine/services/output_moderation.py`; `src/npc_engine/api/dependencies.py`;
`src/npc_engine/engines/dialogue/dialogue_handler.py`; every test importing either module.
Deps: T41.2, T41.4
Spec: DEC-365, D04-src-engines-010. Move `BLOCKLISTS`, both service classes and both builders into
`services/moderation.py` unchanged in behaviour; share the regex-compilation step the two `__init__`s duplicate.
Repoint every importer.
RED anchor: `git ls-files src/npc_engine/services/input_moderation.py` prints a path today and must print nothing.
Validation:
- `git grep -n "input_moderation\|output_moderation" -- src tests` prints nothing;
- `pytest tests/unit/engines/test_input_moderation.py tests/unit/engines/test_output_moderation.py -q` (or their
  renamed successors);
- `make check`.

Done when: the grep prints nothing and `make check` is green.
LOC: about −15 non-test. ✅ AUTO (T41.6, 2026-12-07)

- [x] **T41.7** Delete the pre-label secondary axis from `evals/calibration.py`
Pre-approved: file-deletion · owner 2026-11-26 · DEC-366
Files: `evals/calibration.py`; `scripts/evals_baseline.txt`; `tests/unit/evals/test_pre_label_drift.py` (delete);
the pre-label cases in `tests/unit/evals/test_calibration.py`, `test_no_silent_drops.py` and any other test the
grep below finds.
Deps: T36.7, T41.2
Spec: DEC-366, D03-evals-001, D04-evals-002. Delete `pre_label_confusion_counts`, `pre_label_kappa`,
`pre_label_kappa_interval`, `_secondary_axis_rows`, `_pre_label_stats`, `_print_secondary_matrix` and every call to
them; `make eval-calibrate` then prints the headline matrix only. Keep `_kappa_from_matrix`, `kappa_interval`,
`IN_SCOPE_SCORERS`, the bootstrap constants and `UndefinedKappaError`: other modules import them. Do not touch
`evals/calibration/` (frozen) or `calibration_records.py`'s `pre_label` fields (they describe frozen data). Update
the module docstring's size note. Remove each `calibration.py` row from `scripts/evals_baseline.txt` that
`make check-evals-rules` no longer needs.
RED anchor: `grep -c "def pre_label_kappa" evals/calibration.py` prints 1 or more today and must print 0, and
`wc -l < evals/calibration.py` must print under 800.
Validation:
- `git grep -n "pre_label_kappa\|pre_label_confusion_counts\|_print_secondary_matrix" -- evals scripts tests` prints
  nothing;
- `pytest tests/unit/evals -q`;
- `make check-evals-rules`;
- `make check`.

Done when: both RED checks hold, the grep prints nothing, and `make check` is green.
LOC: about −180 non-test. ✅ AUTO (T41.7, 2026-12-07)

- [x] **T41.8** Context reads run concurrently through one session factory
Pre-approved: public-interface · owner 2026-11-26 · DEC-367
Files: `src/npc_engine/retrieval/context/*.py` (every function that takes `session: AsyncSession`);
`src/npc_engine/retrieval/dialogue_context/dialogue_context_adapter.py`; `src/npc_engine/retrieval/context/__init__.py`;
`src/npc_engine/graph/needs_goals/need_queries.py` (`get_needs_for_character`); any other caller of the context
builder (find with `git grep -n "build_serialized_context" -- src evals`); tests in `tests/unit/retrieval/`,
`tests/unit/engines/test_player_relation_context.py` and an integration test for the needs reader.
Deps: T34.3a, T34.3b, T37.6, T39.5, T41.2
Spec: DEC-367, D15-001, D15-009, D15-006.
- **One way, everywhere (owner).** Define one type alias `SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]`
  in `retrieval/context/` (an alias, not a Protocol: rule 4). Every context function that takes a session takes the
  factory instead and opens its own session per read; no context function keeps a `session` parameter. The adapter
  passes `self._graph_db.get_session`.
- **Concurrency.** Run independent reads with `asyncio.gather`, bounded by an `asyncio.Semaphore` of
  `_CONTEXT_READ_CONCURRENCY = 8` (as T37.7). Keep real data dependencies in order: the base reads come first (the
  cache check needs them), `location_id` feeds the profile reads, and the profile's events feed the trust-score
  read. Every reader function stays as it is: no new Cypher.
- **Results do not change.** The existing context tests (which monkeypatch readers by name) must pass unchanged in
  their assertions; adapt only how they pass a session.
- **The receipt-free wrapper.** Delete `build_serialized_context` if it still has no non-test caller; keep one
  builder.
- **D15-006.** `get_needs_for_character` gains optional `below: int | None = None` and `limit: int | None = None`;
  when set, the Cypher filters `level < $below`, orders by level ascending and limits. Its other callers pass
  nothing and see no change. `_fetch_top_unmet_need` asks for one row and drops its Python filter.
- **Needs Neo4j** for the needs-reader integration test. Run under the loop's `--with-services`; if the integration
  test skips because Neo4j is not reachable, halt `blocked-prerequisite neo4j <cause>` and never tick.
RED anchor: `git grep -n "session: AsyncSession" -- src/npc_engine/retrieval/context` prints lines today and must
print none; a new unit test with a fake factory fails today: it records more than one session open at once during
one cold build.
Validation:
- the grep and the new test;
- `pytest tests/unit/retrieval tests/unit/engines -q`;
- the needs-reader integration test;
- `make check`.

Done when: the grep prints nothing, both new tests pass, and `make check` is green.
LOC: about +30 non-test. ✅ AUTO (T41.8, 2026-12-07)

- [x] **T41.9** One HEALTHCHECK, and pinned image tags
Files: `Dockerfile`; `docker-compose.yml`; the doc that describes the Docker stack (find with
`git grep -ln "docker compose" -- docs README.md`).
Deps: T33.3b, T33.3c, T40.4
Spec: DEC-368, D13-009, D14-004.
- **HEALTHCHECK.** Delete the `app` service's `healthcheck:` from `docker-compose.yml`; compose builds the app from
  this `Dockerfile` and inherits its `HEALTHCHECK`. Keep the `neo4j` service's healthcheck and the Dockerfile's;
  `test_container_hardening.py` stays unchanged.
- **Pins.** Read the versions the floating tags resolve to today: `docker run --rm neo4j:5 neo4j --version` and
  `docker run --rm python:3.14-slim python -V`. Pin to those exact patch tags in the form Docker Hub publishes (e.g.
  `python:3.14.N-slim`), confirming each with `docker pull <tag>`. Never take a version from the Python driver or
  from memory.
- **Bump procedure.** Add three lines to the Docker doc: how to find a newer tag, edit both files, rebuild.
- Needs Docker: halt `blocked-prerequisite eval-stack <cause>` if Docker is down or a pull fails.
RED anchor: `grep -nE "^FROM python:3.14-slim$" Dockerfile` and `grep -nE "image: neo4j:5$" docker-compose.yml` each
print a line today and must print none.
Validation:
- the greps;
- `docker compose config` succeeds;
- `docker compose build app`, then `docker inspect` shows the image's healthcheck;
- `make check`.

Done when: the greps print nothing, the built image carries the healthcheck, and `make check` is green.
LOC: about −4 non-test. ✅ AUTO (T41.9, 2026-12-07)

- [x] **T41.10** Archive the next-generation case-set record
Pre-approved: file-deletion · owner 2026-11-26 · DEC-368
Files: `planning/archive/EVAL_NEXT_GENERATION_CASE_SET.md`; live references updated in
`planning/DECISIONS.md`, `planning/ROADMAP.md`, `docs/` and `README.md`.
Deps: none
Spec: DEC-368, D08-007. The run it planned happened (`evals/generations/k3_61b01dad_negadv`, 2026-09-04, per its own
addendum), but its **Status:** line says "unrun". Rewrite that line to say the run happened and point at the
addendum. Keep the rest byte-identical. `docs/SCORER_TRUST_POLICY.md` stays where it is. Leave archive files, audit
records under `planning/audit-2026-11/` and the frozen `evals/generations/` note untouched.
RED anchor: `git ls-files planning/archive/EVAL_NEXT_GENERATION_CASE_SET.md` prints a path (file moved from docs/).
Validation:
- no live references to old path `EVAL_NEXT_GENERATION_CASE_SET` under `docs/` remain in those files;
- `make check`.

Done when: the file is under `planning/archive/`, the grep prints nothing, and `make check` is green.
LOC: 0 non-test. ✅ AUTO (T41.10, 2026-12-07)

- [x] **T41.11** Update LOC baseline — superseded by DEC-379 (2026-12-06), not run
*Phase last.*
Files: `scripts/loc_baseline.txt`.
Deps: T41.1, T41.2, T41.3, T41.4, T41.5, T41.6, T41.7, T41.8, T41.9, T41.10

This is the phase's last task, and the queue's last task: run `python scripts/check_loc_ratchet.py --update`.
RED anchor: `python scripts/check_loc_ratchet.py` exits non-zero (total does not equal the last committed baseline).
Validation:
- `python scripts/check_loc_ratchet.py --update`;
- `make check`.

Done when:
- `scripts/loc_baseline.txt` total equals the measured count;
- `make check` is green.

LOC: 0 non-test. Phase T41 total ≈ −2,460.

---

# SPRINT 21 — Ready to release to the game

**Self-contained goal:**
- an LLM failure looks like a failure;
- an NPC keeps what it saw and also remembers what others told it;
- the game can act on the world and finish quests through one route;
- `docs/API.md` lists the routes that exist.

Every design choice is made in DEC-381 to DEC-386, and each task block holds what a worker needs.

### Phase T42

*Groundwork.*

- [x] **T42.1a** A failed request releases its idempotency key
Pre-approved: public-interface · owner 2026-12-07 · DEC-383
Files: `src/npc_engine/engines/idempotency/service.py`; `src/npc_engine/engines/idempotency/store_protocol.py`;
`src/npc_engine/graph/idempotency/idempotency_writer.py`; `src/npc_engine/graph/repositories/idempotency_repository.py`;
`src/npc_engine/auth/middleware.py` (`_execute_and_record`); `docs/ARCHITECTURE.md`; `docs/DATA_MODELS.md`; tests
`tests/integration/test_idempotency_repository_integration.py`, `tests/unit/graph/test_idempotency_service_v14.py`,
`tests/unit/engines/test_tick_scheduler_dedup.py` and the auth middleware tests.
Deps: T41.3, T39.6
Spec: DEC-383. Today a 5xx is stored as `failed_terminal` and replayed, so a client can never retry it.
- **Store.** Replace `mark_failed_terminal` (protocol, writer, repository) with
  `release_pending(*, idempotency_key: str, resource_scope: str, request_hash: str) -> None`. Cypher: match the
  `IdempotencyRecord` by key and scope, `WHERE r.request_hash = $request_hash AND r.status = 'pending'`, `DELETE r`.
- **Service.** Add `release(*, idempotency_key, method, path, request_hash) -> None`, which computes the scope as `finalize`
  does and calls the store. `finalize` with a status of 500 or more calls `release` and stores nothing.
- **Middleware.** When `call_next` raises and the preflight decision was `proceed`, call `release`, then re-raise the original
  exception. If `release` itself raises, log a warning and still re-raise the original.
- **Old records.** Keep the `failed_terminal` status literal and its replay branch in `service_helpers.py`.
- **Docs.** Correct the sentences that say a 5xx is stored as `failed_terminal`.

RED anchor: a new unit test fails today: after `finalize(status_code=503)`, a `preflight` with the same key and body must
return `proceed`.
Validation:
- `git grep -n "mark_failed_terminal" -- src tests` prints nothing;
- `pytest tests/unit/graph/test_idempotency_service_v14.py tests/unit/engines/test_tick_scheduler_dedup.py tests/unit/api -q`;
- Needs a running stack. Run `bash scripts/eval_stack_at.sh HEAD --reset`, then `make eval-stack-seed`, then
  `pytest tests/integration/test_idempotency_repository_integration.py -q` with `NEO4J_URI=bolt://localhost:7688` and the `.env` Neo4j
  credentials set for that one command. A skipped test is a failure: halt `blocked-prerequisite eval-stack <cause>`. Leave
  the stack seeded;
- `make check`.

Done when: an integration test proves `release_pending` deletes a pending record, and leaves a completed one and a pending
one with another hash; `make check` is green.
LOC: about −10 non-test. ✅ AUTO (T42.1a, 2026-12-07)

- [x] **T42.1b** A crashed tick engine is retried, not marked done
Pre-approved: public-interface · owner 2026-12-07 · DEC-383
Files: `src/npc_engine/scheduler/tick_scheduler.py`; tests `tests/unit/engines/test_tick_scheduler_dedup.py` and
`tests/unit/scheduler/`.
Deps: T42.1a
Spec: ISSUE-390. `_run_engine_with_dedup` finalizes 200 even when `_run_engine_safe` returned None (the engine crashed), and
`_run_local_interval` then marks the tick done.
- Add a module-private frozen dataclass `_EngineRun` with `row: dict[str, Any] | None` and `done: bool`.
- `_run_engine_with_dedup` returns `_EngineRun`:
  - success: the row, `done=True`;
  - `replay`: `row=None, done=True`;
  - `in_flight`: `row=None, done=False`;
  - crash (None from `_run_engine_safe`): call `IdempotencyService.release` instead of `finalize`; `row=None, done=False`;
  - no idempotency service: `done` is `row is not None`.
- `_run_local_interval` calls `_mark_tick_done` only when `done` is true. Both callers append `row` when it is not None.
- Do not change `_run_engine_safe`.

RED anchor: a new unit test fails today: an interval engine that raises must leave its tick unmarked and its key released.
Validation:
- `pytest tests/unit/engines/test_tick_scheduler_dedup.py tests/unit/scheduler -q`;
- `make check`.

Done when: unit tests cover success, replay, in-flight and crash, and `make check` is green. The commit body says that
writes an engine committed before it crashed are still applied again (the rest of ISSUE-390).
LOC: about +15 non-test. ✅ AUTO (T42.1b, 2026-12-07)

- [x] **T42.2** An error keeps its own code and details
Pre-approved: public-interface · owner 2026-12-07 · DEC-383
Files: `src/npc_engine/api/errors/exception_handlers.py` (`_http_error_handler`); tests under `tests/unit/api/` and
`tests/unit/conformance/` that assert an `http_4xx` code for a route named below.
Deps: none
Spec: `_http_error_handler` turns every `HTTPException` into code `http_<status>`, with a dict detail printed as text. Routes
already raise two dict shapes: `{"code", "message"}` (`api/routes/dialogue/dialogue.py`) and `error_response(...)`'s
`{"success", "error", "message", "detail"}` (`quest_helpers.py`, `quest_generation.py`, `clock.py`). Add a private helper:
- a dict detail with a string `code`, or else a string `error`: use that as the code and the dict's `message` as the message;
- `details` comes from the dict's `detail` value: a string gives one `ErrorDetail(reason=...)`; a list gives one per item
  (`str(item)`); any other non-null value gives one with `str(value)`; missing gives `[]`;
- any other detail: exactly today's behaviour.

RED anchor: a new unit test fails today: `HTTPException(409, error_response(error_code="X", message="m", detail=["a", "b"]))`
must give code `X`, message `m` and two details.
Validation:
- `pytest tests/unit/api tests/unit/conformance -q`;
- `make check`.

Done when: unit tests cover both dict shapes, a string detail and no detail, and `make check` is green.
LOC: about +20 non-test. ✅ AUTO (T42.2, 2026-12-07)

- [x] **T42.3** Delete the unused reindex service and the dead territorial-war scenario
Pre-approved: file-deletion, public-interface · owner 2026-12-07 · DEC-383
Files: `src/npc_engine/retrieval/graph_rag/reindex_job_service.py` (delete); `src/npc_engine/retrieval/graph_rag/__init__.py`;
`src/npc_engine/api/dependencies_stores.py` (`get_reindex_job_service`); `src/npc_engine/api/dependencies.py` (its re-export);
`tests/unit/api/test_graph_admin_reindex_jobs.py` (delete); `e2e/scenarios/scenario_territorial_war.py` (delete);
`Makefile` (the deleted test file's name in one target); `e2e/scripts/reset_snapshot.py` (the `reindex_job_service` entry).
Deps: T41.4
Spec: ISSUE-212, ISSUE-204. The reindex routes were deleted in T30.4c, so nothing calls the service. The scenario drives
routes that no longer exist. `docs/RESET_FIDELITY.md` and `evals/reset_fidelity.json` are dated measurements: leave them.
RED anchor: `git ls-files src/npc_engine/retrieval/graph_rag/reindex_job_service.py e2e/scenarios/scenario_territorial_war.py`
prints two paths today and must print nothing.
Validation:
- `git grep -n "ReindexJobService\|get_reindex_job_service\|test_graph_admin_reindex_jobs\|scenario_territorial_war" -- src tests e2e Makefile`
  prints nothing;
- `pytest tests/unit/api tests/unit/retrieval tests/unit/evals/test_reset_snapshot.py -q`;
- `make check`.

Done when: both greps print nothing and `make check` is green.
LOC: about −100 non-test. ✅ AUTO (T42.3, 2026-12-07)

- [x] **T42.4** Warm the graph reads at startup
Files: `src/npc_engine/main.py` (`_warm_up_services`); a new `src/npc_engine/retrieval/dialogue_context/context_warmup.py`;
`src/npc_engine/retrieval/dialogue_context/__init__.py`; tests: a new `tests/unit/retrieval/test_context_warmup.py`,
`tests/unit/api/test_main_encoder_warmup.py`, `tests/unit/api/test_main_lifespan_split_t38_3.py`.
Deps: T41.8, T41.4
Spec: DEC-386. The first context build after Neo4j starts takes 6.8 s, because each query is slow the first time it runs.
- `async def warm_up_context(context: Neo4jDialogueContextAdapter, npc_ids: list[str]) -> None`. Return at once when
  `npc_ids` is empty. Otherwise call `context.build_context` once for `npc_ids[0]` with `player_message="warm-up"`,
  `player_id="warm-up"`, `session_turns=[]`, `emotion_state=None`, `session_id=None`, `skip_rag=False`,
  `explicit_node_ids=frozenset()` and `context_cache=None`. It only reads.
- Catch `Exception`, log a warning and continue, as `warm_up_llm` does. On success log `context.warmup_complete` with
  `duration_ms`.
- `_warm_up_services` calls it last, after the encoder, only when `settings.EMBEDDING_WARMUP_ON_STARTUP` is true (the build
  uses the encoder; add no setting). Read the ids with `get_npc_ids`, and build the adapter from the same providers
  `api/dependencies.py` uses for the dialogue handler.

RED anchor: the new unit test fails at import today.
Validation:
- `pytest tests/unit/retrieval/test_context_warmup.py tests/unit/api -q`;
- `make check`.

Done when: unit tests cover one build, no NPCs, and an adapter that raises; `make check` is green.
LOC: about +45 non-test. ✅ AUTO (T42.4, 2026-12-07)

- [x] **T42.5** Delete the dialogue context cache
Pre-approved: file-deletion, public-interface · owner 2026-12-07 · DEC-386
Files: `src/npc_engine/retrieval/dialogue_context/dialogue_context_cache.py` (delete);
`src/npc_engine/retrieval/context/context_cache_state.py` (delete); `src/npc_engine/retrieval/dialogue_context/__init__.py`;
`src/npc_engine/retrieval/dialogue_context/dialogue_context_adapter.py`; `src/npc_engine/main.py` (the warm-up call, if it names the cache);
`src/npc_engine/retrieval/context/context_builder.py`; `src/npc_engine/retrieval/context/context_graph_readers.py`;
`src/npc_engine/retrieval/context/context_metrics.py`; `src/npc_engine/retrieval/context/__init__.py`;
`src/npc_engine/api/dependencies_stores.py` (`get_context_cache`); `src/npc_engine/api/dependencies.py`;
`src/npc_engine/engines/dialogue/dialogue_handler.py` (`context_cache`); `src/npc_engine/retrieval/dialogue_context/context_warmup.py`;
`e2e/scripts/reset_snapshot.py` (the `dialogue_context_cache` entry); tests
`tests/unit/retrieval/test_dialogue_context_cache.py` (delete), `tests/unit/retrieval/test_partial_cache_profile_isolation.py`
(delete), `tests/unit/evals/test_reset_snapshot.py` and any test that passes `context_cache`.
Deps: T42.3, T42.4
Spec: DEC-386. The cache serves events, items and standing up to 5 minutes old, and can give one player's standing to another.
- Delete the class, its provider, both hit/miss metrics and every `context_cache` parameter.
- `context_cache_state.py` also fetches the profile and the beliefs/goals and re-ranks them. Move that part into
  `context_graph_readers.py` without the cache branches: always fetch both, concurrently as T41.8 left them, then apply the
  same three `rerank_by_keyword` calls.
- `DIALOGUE_SESSION_TTL` stays: `SessionStore` reads it. `ContextCompressionCache` is a different class: leave it.
- Leave `docs/RESET_FIDELITY.md` and `evals/reset_fidelity.json`: they are dated measurements.

RED anchor: a new unit test fails today: build the context twice for one NPC through one adapter wired as the dialogue handler
wires it, with an event reader that returns a new event the second time; the second context must contain the new event.
Validation:
- `git grep -nw "PartialDialogueContextCache\|context_cache\|context_cache_state\|CONTEXT_CACHE_HITS_METRIC\|CONTEXT_CACHE_MISSES_METRIC" -- src tests e2e`
  prints nothing;
- `pytest tests/unit/retrieval tests/unit/engines tests/unit/api tests/unit/evals/test_reset_snapshot.py -q`;
- `make check`.

Done when: the grep prints nothing, the new test passes, and `make check` is green.
LOC: about −230 non-test. ✅ AUTO (T42.5, 2026-12-07)

### Phase T43

*An LLM failure is an error (DEC-381).*

- [x] **T43.1** LLM errors become 503 and a WS error code
Pre-approved: public-interface · owner 2026-12-07 · DEC-381
Files: `src/npc_engine/utils/errors.py`; a new `src/npc_engine/api/errors/llm_error_codes.py`;
`src/npc_engine/api/errors/exception_handlers.py`; `src/npc_engine/api/routes/dialogue/dialogue_ws.py`; tests
`tests/unit/api/test_dialogue_ws_route.py`, `tests/unit/api/test_ws_frames.py` and a new `tests/unit/api/test_llm_error_503.py`.
Deps: T42.2
Spec: DEC-381. Nothing lets these errors reach the API yet; T43.2 and T43.3a do.
- `errors.py`: add a frozen dataclass `class LLMOutputError(LLMRequestError)` with one more field,
  `reason: Literal["invalid", "blocked"] = "invalid"`. It must stay a subclass: `quest_generation_engine.py` catches
  `LLMRequestError`.
- `llm_error_codes.py`: `def llm_error_code(exc: LLMTimeoutError | LLMRequestError) -> str`:
  - `LLMTimeoutError`: `llm_timeout`;
  - `LLMOutputError`: `llm_invalid_output` or `llm_output_blocked`, by `reason`;
  - any other `LLMRequestError`: `llm_unavailable`.
- `exception_handlers.py`: one handler, registered for `LLMTimeoutError` and `LLMRequestError`. Status 503, that code, and a
  fixed message per code: "the language model is unavailable", "the language model timed out", "the language model returned
  an invalid reply", "the reply was blocked by the content rating". Log the exception; never send `str(exc)`, for the reason
  in `_graph_unavailable_handler`.
- `dialogue_ws.py`: before the generic `except Exception`, catch the two LLM errors and `GraphUnavailableError`. Send
  `ErrorFrame(data=<code>)` (`graph_unavailable` for the last one), then close with 1011 as today.

RED anchor: the new test file fails at import today.
Validation:
- `pytest tests/unit/api/test_llm_error_503.py tests/unit/api/test_dialogue_ws_route.py tests/unit/api/test_ws_frames.py -q`;
- `make check`.

Done when: tests cover all four codes over REST and over WS, plus `graph_unavailable` over WS; `make check` is green.
LOC: about +75 non-test. ✅ AUTO (T43.1, 2026-12-07)

- [x] **T43.2** The LLM adapters and the dialogue client raise instead of returning fallback text
Pre-approved: public-interface · owner 2026-12-07 · DEC-381
Files: `src/npc_engine/engines/llm/ollama_adapter.py` (`generate_structured`); `src/npc_engine/engines/llm/openai_adapter.py`
(`generate_structured`); `src/npc_engine/engines/dialogue/llm_client.py`;
`src/npc_engine/engines/dialogue/dialogue_handler.py` (`_run_llm_pipeline` only); tests `tests/unit/llm/test_llm_adapters.py`,
`tests/unit/llm/test_openai_adapter.py`, `tests/unit/engines/test_fallback_payload_unified.py`,
`tests/unit/conformance/test_structured_output_sev27.py`, `tests/unit/llm/test_llm_metrics_observability_v14.py`.
Deps: T43.1, T42.5
Spec: DEC-381.
- **Adapters.** In `generate_structured`, split the one `try` in two. A bad HTTP envelope stays `LLMRequestError`. Model text
  that is not JSON, or is JSON but not an object, raises `LLMOutputError(reason="invalid")`. `generate` does not change.
- **Client.** `generate_response` still logs `LLMTimeoutError` and `LLMRequestError`, then re-raises them.
  `_generate_with_retry` catches `ValidationError` and `LLMOutputError`, keeps its two attempts and `seed + attempt`
  (DEC-176), and after the second failure raises `LLMOutputError(reason="invalid")`. Delete `fallback_response_payload`,
  `_fallback_with_metrics` and the `fallback_reason` parameter of `_emit_tokens_out`.
- **Handler.** In `_run_llm_pipeline`, the `except ValidationError` branch keeps its metric and raises
  `LLMOutputError(reason="invalid")`. The degradation ladder still catches these errors until T43.3a; leave it.
- Keep `DEFAULT_FALLBACK_PAYLOAD`: the mock adapter uses it, and T43.3b moves it.
- Rewrite tests that asserted a fallback payload so they assert the raised error.

RED anchor: a new unit test fails today: a client whose backend raises `LLMTimeoutError` must raise it from `generate_response`.
Validation:
- `git grep -n "fallback_response_payload\|_fallback_with_metrics" -- src tests` prints nothing;
- `pytest tests/unit/llm tests/unit/engines tests/unit/api -q`;
- `make check`.

Done when: tests cover timeout, request error, non-JSON then valid (one retry, success) and invalid twice; `make check` is green.
LOC: about −35 non-test. ✅ AUTO (T43.2, 2026-12-07)

- [x] **T43.3a** A failed dialogue turn raises and saves nothing
Pre-approved: public-interface · owner 2026-12-07 · DEC-381
Files: `src/npc_engine/engines/dialogue/dialogue_handler.py`; tests `tests/unit/engines/test_dialogue_handler_fallback_v14.py`,
`tests/unit/engines/test_dialogue_archetype_fallback.py`, `tests/unit/engines/test_dialogue_context_receipt.py`,
`tests/unit/engines/test_dialogue_ws_timeout.py`, `tests/unit/llm/test_per_engine_timeout_wiring.py`,
`tests/unit/api/test_graph_outage_503.py` and any other dialogue-handler test that asserts a canned reply.
Deps: T43.2, T41.6, T41.8, T42.5
Spec: DEC-381. `handle()` runs `execute_with_degradation` with a full, a graph-only and a canned tier.
- Replace the ladder with one call to `_run_llm_pipeline` with RAG on, under
  `asyncio.wait_for(..., timeout=timeouts_ms.full / 1000)`. `TimeoutError` becomes
  `LLMTimeoutError(model=<the LLM client's model name>, timeout_s=<that timeout>)`. Catch nothing else.
- `_apply_output_ceiling` becomes `_check_output_ceiling(parsed, npc_id) -> None`: when the reply is over the ceiling, log as
  today and raise `LLMOutputError(reason="blocked")`. Call it right after the pipeline, before the first write.
- Drop the archetype read, the canned directory, the `level` parameter of `_apply_relation_and_emotion` (behave as for
  `full`), and the `skip_rag` and `archetype` parameters of `_run_llm_pipeline`.
- The response still has a `degradation_level` field: set it to `"full"`. T43.3b deletes it.
- `_selected_receipt` takes one optional receipt: there is one assembly per turn now.

RED anchor: a new unit test fails today: with an LLM client that raises `LLMTimeoutError`, `handle()` must raise it, and the
session store, relation writer, emotion updater, memory engine and knowledge engine must record no write.
Validation:
- `git grep -n "execute_with_degradation\|get_canned_response" -- src/npc_engine/engines/dialogue/dialogue_handler.py` prints nothing;
- `pytest tests/unit/engines tests/unit/llm tests/unit/api -q`;
- `make check`.

Done when: the "saves nothing" test runs for timeout, request error, invalid output and blocked output; `make check` is green.
LOC: about −60 non-test. ✅ AUTO (T43.3a, 2026-12-07)

- [x] **T43.3b** Delete the degradation ladder and `degradation_level`
Pre-approved: file-deletion, public-interface · owner 2026-12-07 · DEC-381
Files: `src/npc_engine/engines/dialogue/degradation.py` (delete); `src/npc_engine/engines/dialogue/__init__.py`;
`src/npc_engine/engines/dialogue/dialogue_handler.py`; `src/npc_engine/engines/dialogue/dialogue_models.py`;
`src/npc_engine/engines/dialogue/llm_config.yaml`; `src/npc_engine/engines/llm_config_models.py`;
`src/npc_engine/engines/llm/mock_adapter.py`; `src/npc_engine/api/routes/dialogue/ws_frames.py`;
`src/npc_engine/api/routes/admin/system.py`; `src/npc_engine/config.py` (`CANNED_RESPONSES_DIR`);
`src/npc_engine/graph/graph_reader.py` and `src/npc_engine/graph/repositories/dialogue_repository.py` (`get_npc_archetype`);
`src/npc_engine/utils/errors.py` (comments); `.env.example`; `.dockerignore`; `contracts/openapi_v1.json`;
`contracts/openapi.json`; `e2e/scenarios/conftest.py`; `scripts/probes/bench_nfr.py`; `demo_game/net/dialogue_ws.py`;
`server_ui/js/analytics.js`; `.claude/skills/npc-coding-principles/SKILL.md`; `README.md`; `docs/API.md`;
`docs/ARCHITECTURE.md`; `docs/ENGINES.md`; `docs/PROMPT_DESIGN.md`; `docs/BUSINESS_REQUIREMENTS.md`; tests
`tests/unit/utils/test_degradation.py` (delete) and those the Validation grep prints under `tests/` and `demo_game/tests/`.
Deps: T43.3a, T41.3
Spec: DEC-381. Nothing selects a tier any more.
- Delete the module, the `DegradationLevel` type, the `degradation_level` fields on the response and the WS frame,
  `CANNED_RESPONSES_DIR`, the `graph_only` timeout and the dialogue config's tier settings. Delete `get_npc_archetype` if only
  its own modules and tests name it.
- Move `DEFAULT_FALLBACK_PAYLOAD` into `mock_adapter.py`, its only remaining user.
- **Keep:** `graceful_degradation` (four tick engines use it); the canned YAML under `demo_game/fixtures/canned/`; and
  `evals/report.py`, `evals/guard_expectations.py` and `scripts/gates/check_base_rate.py`, which read old generations.
- **Clients.** Where a client printed or checked the level, remove that. `bench_nfr.py` counts a 503 as a failed turn.
- **Docs.** Replace each description of the ladder with: an LLM failure returns 503, or a WS `error` frame, with one of the
  codes `llm_unavailable`, `llm_timeout`, `llm_invalid_output` or `llm_output_blocked`, and saves nothing.
- **Contract.** In the same commit run `python scripts/gates/check_api_contract.py --update` and `make generate-openapi`.

RED anchor: `git ls-files src/npc_engine/engines/dialogue/degradation.py` prints a path today and must print nothing.
Validation:
- `git grep -nE "degradation_level|DegradationLevel|execute_with_degradation|get_canned_response|CANNED_RESPONSES_DIR" -- src tests demo_game e2e scripts server_ui docs README.md .env.example contracts`
  prints only lines in the files under **Keep** and in their tests;
- `pytest tests/unit demo_game/tests -q`;
- `make check`.

Done when: both greps hold and `make check` is green.
LOC: about −250 non-test. ✅ AUTO (T43.3b, 2026-12-07)

- [x] **T43.4** Readiness is degraded when the model is missing
Pre-approved: public-interface · owner 2026-12-07 · DEC-381
Files: `src/npc_engine/engines/llm/ollama_adapter.py` (`health_check`); `src/npc_engine/main.py` (`_warm_up_services`); tests
`tests/unit/llm/test_llm_adapters.py`, `tests/unit/api/test_main_encoder_warmup.py`,
`tests/unit/api/test_main_lifespan_split_t38_3.py` and the readiness tests under `tests/unit/api/`.
Deps: T43.2, T42.4
Spec: ISSUE-265, DEC-381. `health_check` passes when Ollama answers, even if the model is not installed, and `/readiness` does
not check the dialogue adapter until something builds it.
- `health_check` is true only when `/api/tags` answers 200 and an entry in `models` has a `name` equal to the configured
  model. A configured name with no `:` means `<name>:latest`. A body that does not parse gives false. It still never raises.
- `_warm_up_services` registers its dialogue probe adapter with `_register_adapter` from `api/dependencies_infra.py`, so
  `/readiness` checks it and teardown closes it. Register it only there, so it is registered once per start.
- `/readiness` keeps HTTP 200 and its values `ready`/`degraded` and `ok`/`unreachable` (DEC-289).

RED anchor: a new unit test fails today: `/api/tags` answering 200 without the configured model must make `health_check` false.
Validation:
- `pytest tests/unit/llm tests/unit/api -q`;
- `make check`.

Done when: tests cover an installed model, a missing one, a name with no tag and a bad body; a lifespan test shows the probe
adapter registered once; `make check` is green.
LOC: about +15 non-test. ✅ AUTO (T43.4, 2026-12-07)

- [x] **T43.5** An infinite relation delta is invalid output
Files: `src/npc_engine/engines/dialogue/dialogue_models.py` (`_clamp_deltas`); tests
`tests/unit/engines/test_relation_delta_clamping.py`.
Deps: T43.3b
Spec: ISSUE-384. `_clamp_deltas` calls `int()` on the model's value, and `int(float("inf"))` raises `OverflowError`. Pydantic
does not turn that into a `ValidationError`, so the turn crashes instead of retrying. Clamp only numbers for which
`math.isfinite` is true. Return any other value unchanged, so field validation rejects it, the existing retry runs, and a
second failure is `llm_invalid_output`.
RED anchor: a new unit test fails today with `OverflowError`: a delta of `float("inf")` must raise `ValidationError`.
Validation:
- `pytest tests/unit/engines/test_relation_delta_clamping.py -q`;
- `make check`.

Done when: `inf`, `-inf` and `nan` each raise `ValidationError`, finite out-of-range values are still clamped, and
`make check` is green.
LOC: about +3 non-test.

### Phase T44

*An NPC holds several versions of an event (DEC-382).*

- [x] **T44.1** Gossip adds a version and never overwrites what an NPC knows
Pre-approved: graph-schema, public-interface · owner 2026-12-07 · DEC-382
Files: `src/npc_engine/graph/gossip/gossip_batch_queries.py`; `src/npc_engine/graph/gossip/gossip_write_queries.py`;
`src/npc_engine/graph/infra/relationships.py`; a new `src/npc_engine/type_registry/base_edges/heard_account.yaml`;
`src/npc_engine/retrieval/graph_rag/graph_rag.py` (its edge list); `e2e/scripts/measure_reset_fidelity.py` (its edge list);
`server_ui/js/graph.js` (its edge list); `docs/DATA_MODELS.md`; tests `tests/unit/graph/test_gossip_distortion_read_back.py`,
`tests/integration/test_gossip_event_choice_integration.py`, a new `tests/integration/test_heard_account_integration.py`, and
any test that asserts the overwrite or counts edge contracts.
Deps: T39.6
Spec: DEC-382, ISSUE-383. Replace the body of `CYPHER_BATCH_PROPAGATE_KNOWLEDGE` with this query (proven on the eval stack
2026-12-07). The constant is an f-string: double the literal braces and use the module's label constants, plus a new
`HEARD_ACCOUNT` constant in `relationships.py`.

```cypher
UNWIND $writes AS w
MATCH (receiver:Character {id: w.receiver_id})
MATCH (event:Event {id: w.event_id})
MERGE (receiver)-[k:KNOWS_ABOUT]->(event)
ON CREATE SET k.knowledge_state = w.knowledge_state, k.distortion_type = w.distortion_type,
              k.distortion_level = w.distortion_level, k.distorted_summary = w.distorted_summary,
              k.learned_at_tick = w.tick_id, k.source_character_id = w.source_character_id
MERGE (receiver)-[h:HEARD_ACCOUNT {source_character_id: w.source_character_id}]->(event)
SET h.account = coalesce(w.distorted_summary, event.summary, ''),
    h.distortion_level = toInteger(coalesce(w.distortion_level, 0)), h.told_at_tick = w.tick_id
```

- **Contract** `heard_account.yaml`: `edge_type: HEARD_ACCOUNT`, `src_type: character`, `dst_type: event`, all fields
  required: `source_character_id` str, `account` str, `distortion_level` int with range [0, 100], `told_at_tick` int.
- **Delete** `CYPHER_PROPAGATE_KNOWLEDGE` and `write_knowledge_propagation`: nothing calls them.
- **Lists and docs.** Add `HEARD_ACCOUNT` next to `KNOWS_ABOUT` in the three edge lists and describe it in `DATA_MODELS.md`.
- Do not change any reader here (T44.2 does), and do not touch `Rumor` nodes (ISSUE-420).

RED anchor: the new integration test fails today: a witness (`KNOWS_ABOUT`, no source) who is then told a distorted version
must keep `distorted_summary` null and `knowledge_state` `knows`.
Validation:
- `git grep -n "write_knowledge_propagation\|CYPHER_PROPAGATE_KNOWLEDGE" -- src tests` prints nothing;
- `pytest tests/unit/graph tests/unit/engines tests/unit/conformance tests/unit/retrieval -q`;
- Needs a running stack. Run `bash scripts/eval_stack_at.sh HEAD --reset`, then `make eval-stack-seed`, then
  `pytest tests/integration/test_heard_account_integration.py tests/integration/test_gossip_event_choice_integration.py -q` with `NEO4J_URI=bolt://localhost:7688` and the `.env` Neo4j
  credentials set for that one command. A skipped test is a failure: halt `blocked-prerequisite eval-stack <cause>`. Leave
  the stack seeded;
- `make check`.

Done when: the integration test proves the witness keeps the truth, two tellers give two `HEARD_ACCOUNT` edges, the same teller
twice gives one updated edge, and a first-time listener gets both edges; `make check` is green.
LOC: about −20 non-test. ✅ AUTO (T44.1, 2026-12-07)

- [x] **T44.2** The known-event read returns `firsthand` and `other_accounts`
Pre-approved: public-interface · owner 2026-12-07 · DEC-382
Files: `src/npc_engine/graph/graph_reader.py` (`CYPHER_GET_EVENTS_FOR_NPC`);
`src/npc_engine/retrieval/graph_rag/subgraph_retriever.py` (`_flatten_event_row`); tests
`tests/unit/retrieval/test_subgraph_retriever.py`, `tests/unit/graph/test_graph_reader.py`,
`tests/integration/test_heard_account_integration.py`.
Deps: T44.1, T41.8, T42.5
Spec: DEC-382. Replace `CYPHER_GET_EVENTS_FOR_NPC` with this query (proven on the eval stack 2026-12-07):

```cypher
MATCH (c:Character {id: $npc_id})-[k:KNOWS_ABOUT]->(e:Event)
WHERE c.is_active = true AND (k.knowledge_state IS NULL OR k.knowledge_state <> 'corrected')
WITH c, k, e ORDER BY e.occurred_at DESC LIMIT $limit
CALL {
  WITH c, k, e
  MATCH (c)-[h:HEARD_ACCOUNT]->(e)
  WHERE h.source_character_id <> coalesce(k.source_character_id, '')
    AND h.account <> coalesce(k.distorted_summary, e.summary, '')
  OPTIONAL MATCH (teller:Character {id: h.source_character_id})
  WITH h, coalesce(teller.name, h.source_character_id) AS told_by
  ORDER BY h.told_at_tick DESC, h.source_character_id LIMIT 2
  RETURN collect({told_by: told_by, account: h.account}) AS other_accounts
}
RETURN properties(e) AS event, k.knowledge_state AS knowledge_state, k.distorted_summary AS distorted_summary,
       (k.source_character_id IS NULL AND coalesce(k.knowledge_state, 'knows') <> 'rumor') AS firsthand, other_accounts
ORDER BY e.occurred_at DESC
```

In `_flatten_event_row`, both branches (distorted and not) add `"firsthand": True` only when the row's value is true, and
`"other_accounts"` only when the list is not empty. A row without them flattens exactly as today.
RED anchor: a new unit test fails today: a distorted row with one other account must keep that account after flattening.
Validation:
- `pytest tests/unit/retrieval tests/unit/graph -q`;
- Needs a running stack. Run `bash scripts/eval_stack_at.sh HEAD --reset`, then `make eval-stack-seed`, then
  `pytest tests/integration/test_heard_account_integration.py -q` with `NEO4J_URI=bolt://localhost:7688` and the `.env` Neo4j
  credentials set for that one command. A skipped test is a failure: halt `blocked-prerequisite eval-stack <cause>`. Leave
  the stack seeded;
- `make check`.

Done when: the integration test proves three tellers give the two newest accounts with the tellers' names, an account equal
to the NPC's own is left out, and `firsthand` is true for a witness and false for a listener; `make check` is green.
LOC: about +20 non-test. ✅ AUTO (T44.2, 2026-12-07)

- [x] **T44.3** The prompt shows other people's versions and says to believe your own
Files: `src/npc_engine/engines/dialogue/prompt_builder.py`; `src/npc_engine/prompts/dialogue/system_v1.yaml` (Rule 5);
`src/npc_engine/engines/dialogue/llm_config.yaml` (prompt version); `src/npc_engine/config_prompt_window.py`
(`SYSTEM_PROMPT_TOKEN_RESERVE`); tests `tests/unit/evals/test_run_config_hashing.py`,
`tests/unit/config/test_prompt_window_constants_are_honest.py`, `tests/unit/config/test_config_prompt_window.py` and the
prompt-builder tests.
Deps: T44.2, T43.3b
Spec: DEC-382.
- **Builder.** After the `HEARSAY_N` lines, emit `OTHER_ACCOUNT_N=<told_by>: <account>` for every entry of `other_accounts`
  in `npc_known_events`, numbered from 1 in context order. Replace line breaks in both values with one space, so an account
  cannot forge a prompt line.
- **Rule.** In Rule 5, after the `HEARSAY_N` rules, add exactly: "You saw events marked firsthand yourself. OTHER_ACCOUNT_N
  lines are versions other people told you. Believe your own account over them. If asked about that event you may say who
  told you a different version."
- **Version.** Bump the prompt version from `stage_b_v2.13` to `stage_b_v2.14` in `llm_config.yaml` and everywhere a test or
  stub pins it.
- **Reserve.** Run the honesty test. It measures the system prompt; set `SYSTEM_PROMPT_TOKEN_RESERVE` to the next multiple of
  100 above the measured number, and update the measured number in its comment.

RED anchor: a new unit test fails today: a context with one other account must give one `OTHER_ACCOUNT_1=` line.
Validation:
- `pytest tests/unit/engines tests/unit/config tests/unit/evals/test_run_config_hashing.py -q`;
- `make check`.

Done when: tests cover no accounts (the prompt differs from before only in its version), two accounts, and an account with a
line break; `make check` is green.
LOC: about +20 non-test.

### Phase T45

*Actions and quests (DEC-383, DEC-384, DEC-385).*

- [x] **T45.1** A quest can carry a definition
Pre-approved: graph-schema, public-interface · owner 2026-12-07 · DEC-384
Files: a new `src/npc_engine/engines/quest/quest_definition.py`; `src/npc_engine/engines/quest/__init__.py`;
`src/npc_engine/type_registry/base_nodes/quest.yaml`; `src/npc_engine/graph/quest/quest_node_queries.py`;
`src/npc_engine/graph/quest/quest_node_service.py`; `src/npc_engine/retrieval/context/context_utils.py`
(`NON_PROMPT_NODE_FIELDS`); `docs/DATA_MODELS.md`; tests: a new `tests/unit/engines/test_quest_definition.py` and the
quest-node tests under `tests/unit/graph/`.
Deps: T41.4
Spec: DEC-384.
- **Models** (frozen Pydantic, `extra="forbid"`):
  - `QuestChoice`: `choice_id` (1-64 characters), and optional `deliver_to_id`, `reward_source_id`, `currency_reward`
    (1-1000), `faction_id`, `reputation_delta` (−100 to 100, default 0);
  - `QuestDefinition`: `title` (1-200 characters), `objectives: list[QuestObjectiveInput]` (1-10), `item_rewards:
    list[QuestRewardItem]` (default empty), `currency_reward: int | None` (1-1000), `reward_source_id: str = "system"`,
    `deliver_to_id: str | None`, `choices: list[QuestChoice]` (default empty, at most 4).
- **Validation.** Every objective has a `target_id`. Objective ids are unique, and so are choice ids. A `deliver` objective has
  `target_count` 1. With a `deliver` objective, `deliver_to_id` is set on the quest or on every choice. A non-zero
  `reputation_delta` needs a `faction_id`.
- **Helper.** `parse_quest_definition(raw: str | None) -> QuestDefinition | None`: None for null or blank; a string that does not
  validate raises `QuestTransitionError(code="QUEST_DEFINITION_INVALID", detail=...)`.
- **Graph.** Add `definition: { type: str, required: false }` to `quest.yaml`. The create query writes it and the two read
  queries return it. `create_quest` takes it from the payload with `payload.get("definition")`.
- Add `definition` to `NON_PROMPT_NODE_FIELDS`, so it never reaches a prompt.

RED anchor: the new test file fails at import today.
Validation:
- `pytest tests/unit/engines/test_quest_definition.py tests/unit/graph tests/unit/conformance tests/unit/retrieval -q`;
- `make check`.

Done when: a test covers each validation rule and a JSON round trip, and `make check` is green.
LOC: about +110 non-test. ✅ AUTO (T45.1, 2026-12-07)

- [ ] **T45.2** A player's quest state stores what completing needs
Pre-approved: graph-schema, public-interface · owner 2026-12-07 · DEC-384
Files: `src/npc_engine/engines/quest/models.py` (`QuestStateRecord`); `src/npc_engine/graph/quest/quest_writer.py`;
`src/npc_engine/graph/infra/schema_bootstrap.py`; `src/npc_engine/graph/infra/labels.py`;
`src/npc_engine/retrieval/context/context_utils.py` (`NON_PROMPT_NODE_FIELDS`); `docs/DATA_MODELS.md`; tests
`tests/unit/conformance/test_schema_bootstrap_sev10.py`, the quest-writer tests under `tests/unit/graph/` and
`tests/integration/test_quest_repository_integration.py`.
Deps: T45.1, T39.6
Spec: DEC-384. `QuestState` is a raw node with id `{quest_id}:{player_id}`.
- `QuestStateRecord` gains `choices: list[QuestChoice] = []`, `chosen_choice_id: str | None = None`,
  `deliver_to_id: str | None = None` and `accepted_at_tick: int | None = None`. Old records read back with the defaults.
- In `quest_writer.py`, both write queries and both reads carry them, as `choices_json`, `chosen_choice_id`, `deliver_to_id`
  and `accepted_at_tick`. The payload builders use the defaults for missing keys, so existing callers do not change.
- `accepted_at` lives only in the graph, as a Neo4j `datetime()`. Both write queries set
  `q.accepted_at = CASE WHEN $status = 'accepted' THEN coalesce(q.accepted_at, datetime()) ELSE q.accepted_at END`. No model
  carries it.
- Add `QuestState` to `_CORE_LABELS` with the constraint name `quest_state_id_unique`: without it two requests at once can
  create two states.
- Add `choices_json`, `chosen_choice_id`, `deliver_to_id`, `accepted_at` and `accepted_at_tick` to `NON_PROMPT_NODE_FIELDS`:
  the active quest reaches the prompt as `properties(qs)`.

RED anchor: a new integration test fails today: a state written with two choices must read them back.
Validation:
- `pytest tests/unit/graph tests/unit/engines tests/unit/conformance tests/unit/retrieval -q`;
- Write `tests/integration/test_quest_repository_integration.py`, but do not run it: it needs the eval stack, and the group's live check runs it (DEC-412).
- `make check`.

Done when: integration tests prove the round trip, that `accepted_at` is set on accept and kept by later writes, and that an
old-shape node reads back; a unit test proves none of the new fields reach the prompt; `make check` is green.
LOC: about +50 non-test.

- [ ] **T45.3** Generated quests get their checks from the template
Pre-approved: public-interface · owner 2026-12-07 · DEC-384
Files: `src/npc_engine/prompts/quest_generation/templates/fetch_item.yaml`;
`src/npc_engine/prompts/quest_generation/templates/escort_npc.yaml`;
`src/npc_engine/engines/quest_generation/slot_models.py`; `src/npc_engine/engines/quest_generation/template_loader.py`;
`src/npc_engine/engines/quest_generation/quest_generation_engine.py`; a new
`src/npc_engine/engines/quest_generation/definition_builder.py`; tests: the quest-generation unit tests and a new
`tests/integration/test_generated_quest_definition.py`.
Deps: T45.1, T39.6
Spec: DEC-384. The LLM fills slots and writes flavour text; it never writes a check.
- Each template gains a required `completion` block:
  - `fetch_item`: one objective `{objective_id: deliver_item, objective_type: deliver, target_slot: item}`,
    `deliver_to: giver`, `currency_reward: 10`;
  - `escort_npc`: `{objective_id: reach_destination, objective_type: visit, target_slot: destination}` and
    `{objective_id: talk_to_target, objective_type: talk, target_slot: target}`, `currency_reward: 25`.
- `slot_models.py`: frozen dataclasses `ObjectiveTemplate(objective_id, objective_type, target_slot)` and
  `CompletionTemplate(objectives, deliver_to_giver, currency_reward)`, and a `completion` field on `QuestTemplateRecord`. The
  loader requires the block and raises `ValueError` when `target_slot` is not a required slot of that template.
- `definition_builder.py`: `build_definition(template, fills_raw, quest_giver_id) -> QuestDefinition`, with `title` set to the
  template's `name` and the reward source left at `system`.
- `generate()` puts `definition` (`model_dump_json()`) in its payload. Its return value does not change.

RED anchor: a new unit test fails today: a quest generated from `fetch_item_v1` must be created with a payload whose
`definition` parses and delivers the filled item to the giver.
Validation:
- `pytest tests/unit/engines -q -k "quest"`;
- Write `tests/integration/test_generated_quest_definition.py`, but do not run it: it needs the eval stack, and the group's live check runs it (DEC-412).
- `make check`.

Done when: unit tests cover both templates and the bad-slot error; the integration test creates a quest through the
repository with a stub LLM and reads its definition back; `make check` is green.
LOC: about +90 non-test.

- [ ] **T45.4** One graph query says which objectives are unmet
Pre-approved: public-interface · owner 2026-12-07 · DEC-384
Files: a new `src/npc_engine/graph/quest/quest_objective_queries.py`; a new
`tests/integration/test_quest_objective_integration.py`; a new `tests/unit/graph/test_quest_objective_queries.py`.
Deps: T45.2
Spec: DEC-384. `async def find_unmet_objectives(tx: AsyncTransaction, *, quest_id: str, player_id: str,
objectives: Sequence[ObjectiveCheck]) -> list[str]` returns the ids of unmet objectives, in order. `ObjectiveCheck` is a frozen
Pydantic model in the same module: `objective_id`, `objective_type: Literal["deliver", "visit", "talk", "kill"]`, `target_id`.
Run this query once per objective (proven on the eval stack 2026-12-07), with `state_id` = `{quest_id}:{player_id}`:

```cypher
MATCH (s:QuestState {id: $state_id})
RETURN coalesce(CASE $objective_type
  WHEN 'deliver' THEN EXISTS { (:Character {id: $player_id})-[:OWNS]->(:Item {id: $target_id}) }
  WHEN 'visit' THEN EXISTS { (:Character {id: $player_id})-[:LOCATED_AT]->(:Location {id: $target_id}) }
    OR EXISTS { MATCH (:Character {id: $player_id})-[w:WAS_AT]->(:Location {id: $target_id})
                WHERE w.departed_at_tick >= s.accepted_at_tick }
  WHEN 'talk' THEN EXISTS { MATCH (:Character {id: $target_id})-[r:RELATES_TO]->(:Character {id: $player_id})
                            WHERE r.last_updated_at >= s.accepted_at }
  WHEN 'kill' THEN EXISTS { (:Character {id: $target_id, is_active: false}) }
END, false) AS met
```

No row (the state is missing) counts as unmet. Leave `engines/interaction/quest_verifier.py` and
`graph/quest/quest_verification_queries.py` alone: T45.14b deletes them.
Nothing calls the new function until T45.6a, so if `make check-dead-surface` reports it, name T45.6a in the commit body and do not
add a caller.
RED anchor: the new unit test fails at import today.
Validation:
- `pytest tests/unit/graph/test_quest_objective_queries.py -q`;
- Write `tests/integration/test_quest_objective_integration.py`, but do not run it: it needs the eval stack, and the group's live check runs it (DEC-412).
- `make check`.

Done when: the integration test covers each type met and unmet, plus: a visit that ended before accepting is unmet, a visit that
ended after is met, a talk before accepting is unmet, and a `last_updated_at` stored as a string is unmet; `make check` is green.
LOC: about +75 non-test.

- [ ] **T45.5** Accept a quest from its definition
Pre-approved: public-interface · owner 2026-12-07 · DEC-384
Files: `src/npc_engine/engines/quest/quest_lifecycle_engine.py` (`accept_quest`);
`src/npc_engine/engines/quest/quest_chain_offer_adapter.py`; `src/npc_engine/engines/quest/quest_chain_resolver.py`;
`src/npc_engine/engines/quest/quest_offer_service.py`; `src/npc_engine/engines/quest/quest_definition.py`;
`src/npc_engine/engines/ports/quest_port.py`; `src/npc_engine/graph/quest/quest_chain_queries.py`;
`src/npc_engine/graph/repositories/quest_repository.py`; tests `tests/unit/engines/test_quest_lifecycle_engine.py`,
`tests/unit/engines/test_quest_lifecycle_engine_v14.py`, `tests/unit/engines/test_quest_chain_offer_adapter.py`,
`tests/unit/engines/test_quest_chain_resolver.py`, `tests/integration/test_quest_repository_integration.py`.
Deps: T45.2, T45.1
Spec: DEC-384.
- **State from a definition.** In `quest_definition.py` add `state_from_definition(quest_id, player_id, definition, status) ->
  QuestStateRecord`, with every objective's progress at 0.
- **Locked.** Add `is_quest_locked(session, quest_id, player_id) -> bool` to `quest_chain_queries.py` and the lifecycle
  repository and port (proven on the eval stack 2026-12-07):

```cypher
MATCH (q:Quest {id: $quest_id})
RETURN EXISTS { (:Quest)-[:UNLOCKS]->(q) } AND NOT EXISTS {
  MATCH (src:Quest)-[u:UNLOCKS]->(q)
  MATCH (s:QuestState {id: src.id + ':' + $player_id, status: 'completed'})
  WHERE u.on_outcome = 'complete' OR u.on_choice_id = s.chosen_choice_id
} AS locked
```

- **`accept_quest`.** With a stored state, behave as today, and also store `accepted_at_tick` = the clock's current tick. With
  no stored state, read the Quest node (add `get_quest` to the lifecycle repository and port) and raise, in this order,
  `QuestTransitionError` with `QUEST_NOT_FOUND`, `QUEST_HAS_NO_DEFINITION` or `QUEST_LOCKED`; otherwise persist an accepted state
  built from the definition, then do what today's accept does after persisting (event, node status, memory).
- **Accepting a stored state with no objectives** (offered by the old chain code): if the Quest has a definition, use a state
  built from it; if not, raise `QUEST_HAS_NO_DEFINITION`.
- **Chain offers.** `QuestChainOfferAdapter.offer_quest` returns `dict[str, Any] | None`. If the player already has a state for
  that quest, return it unchanged (add `get_quest_state` to the chain repository and port). If the quest has no definition, log a
  warning and return None. Otherwise offer it with the definition's title, objectives, rewards, reward source, choices and
  delivery target; `QuestOfferService.offer_quest` gains optional `choices` and `deliver_to_id`.

RED anchor: a new unit test fails today with `QUEST_NOT_FOUND`: accepting a defined, unlocked quest with no stored state must
return status `accepted`.
Validation:
- `pytest tests/unit/engines tests/unit/graph tests/unit/api -q -k "quest"`;
- Write `tests/integration/test_quest_repository_integration.py`, but do not run it: it needs the eval stack, and the group's live check runs it (DEC-412).
- `make check`.

Done when: unit tests cover each error, the stored-state path and the three chain-offer cases; integration tests cover
`is_quest_locked` before completing the source, after the matching choice and after the other choice; `make check` is green.
LOC: about +110 non-test.

- [ ] **T45.6a** One transaction completes a quest
Pre-approved: public-interface · owner 2026-12-07 · DEC-384
Files: a new `src/npc_engine/graph/quest/quest_completion_writer.py`; a new
`src/npc_engine/graph/repositories/quest_completion_repository.py`; `src/npc_engine/utils/errors.py` (`QuestTransitionError`);
tests: a new `tests/integration/test_quest_completion_integration.py` and a new `tests/unit/graph/test_quest_completion_writer.py`.
Deps: T45.4, T45.5, T43.1
Spec: DEC-384. Do not use `apply_rewards_atomic`: it skips delivery when `system` pays.
- `QuestTransitionError` gains a last field `unmet_objective_ids: tuple[str, ...] = ()`.
- `QuestCompletionWrite` (frozen Pydantic): `quest_id`, `player_id`, `objectives: tuple[ObjectiveCheck, ...]`,
  `deliver_to_id | None`, `item_rewards: tuple[QuestItemGrant, ...]` (`item_id`, `quantity`), `currency_amount: int` (0 for none),
  `reward_source_id`, `faction_id | None`, `reputation_delta: int`, `chosen_choice_id | None`.
- `QuestCompletionOutcome` (frozen Pydantic): `already_completed: bool`, `chosen_choice_id | None`.
- `complete_quest_in_tx(tx, *, settings, write, event_node) -> QuestCompletionOutcome`, in this order:
  1. lock and read: `MATCH (s:QuestState {id: $state_id}) SET s.updated_at = datetime() RETURN s.status AS status,
     s.chosen_choice_id AS chosen_choice_id`. No row: raise `QUEST_NOT_FOUND`. Status `completed`: return the stored choice with
     `already_completed=True` and write nothing else. Not `accepted` or `in_progress`: raise `QUEST_TRANSITION_INVALID`;
  2. `find_unmet_objectives`; if any, raise `QUEST_OBJECTIVES_UNMET` with `unmet_objective_ids`;
  3. for each `deliver` objective, `execute_item_transfer_in_tx` from the player to `deliver_to_id`,
     `transfer_kind="quest_delivery"`;
  4. each item reward, then the currency if above 0, from `reward_source_id` to the player, `transfer_kind="quest_reward"`;
  5. if `faction_id` is set, `adjust_reputation` for the player;
  6. set the state's `status='completed'`, `rewards_applied=true`, `chosen_choice_id` and `updated_at`; then
     `update_quest_node_status(..., "completed")`; then `upsert_quest_lifecycle_event` with `event_node`.
- The transfers' `request_id`, `idempotency_key` and `session_scope` are `quest:{quest_id}:{player_id}`; for a delivered item add
  `:{objective_id}`, for an item reward `:{item_id}`.
- `Neo4jQuestCompletionRepository.complete(write, event_node)` runs it with `run_in_tx`. An error rolls back everything.

RED anchor: the new unit test fails at import today.
Validation:
- `pytest tests/unit/graph/test_quest_completion_writer.py -q`;
- Write `tests/integration/test_quest_completion_integration.py`, but do not run it: it needs the eval stack, and the group's live check runs it (DEC-412).
- `make check`.

Done when: integration tests prove: delivery works when `system` pays; a payer short of money raises
`CurrencyInsufficientFundsError` and changes nothing; unmet objectives change nothing; a second call pays nothing; two calls at
once (`asyncio.gather`) pay once; `make check` is green.
LOC: about +190 non-test.

- [ ] **T45.6b** The completion service: choices, errors and the next quest
Pre-approved: public-interface · owner 2026-12-07 · DEC-384
Files: a new `src/npc_engine/engines/quest/quest_completion_service.py`; `src/npc_engine/engines/quest/__init__.py`;
`src/npc_engine/engines/quest/quest_chain_resolver.py`; `src/npc_engine/api/dependencies_engines/quest.py`; tests: a new
`tests/unit/engines/test_quest_completion_service.py`, `tests/unit/engines/test_quest_chain_resolver.py`,
`tests/integration/test_quest_completion_integration.py`.
Deps: T45.6a
Spec: DEC-384. `QuestCompletionService.complete(*, quest_id, player_id, choice_id, meta) -> QuestCompletionResult`, a frozen
Pydantic model with `state: QuestStateRecord` and `next_quest_ids: list[str]`. Inject the concrete lifecycle repository,
completion repository, chain resolver, type registry and clock; add no Protocol.
1. Read the state. None raises `QUEST_NOT_FOUND`.
2. Already completed: if `choice_id` is given and differs from the stored choice, raise `QUEST_CHOICE_FINAL`; otherwise go to step 5.
3. Resolve the choice. Choices exist and none given: `QUEST_CHOICE_REQUIRED`. An id that is not in the list, or any id when the
   quest has no choices: `QUEST_CHOICE_UNKNOWN`. A choice's non-null `deliver_to_id`, `reward_source_id` and `currency_reward`
   override the quest's; its `faction_id` and `reputation_delta` apply as they are.
4. Call the completion repository with an event from `build_lifecycle_event` (`quest_completed`). If it answers
   `already_completed` with a different choice, raise `QUEST_CHOICE_FINAL`.
5. Offer the next quests with a new `QuestChainResolver.offer_next(*, quest_id, player_id, choice_id) -> list[str]`: the edges with
   `on_outcome="complete"`, plus the edge for the stored choice. It returns the ids the adapter offered or found, without those it
   skipped. It also runs when the quest was already completed, so a crash between steps 4 and 5 cannot strand the player.
6. Re-read the state and return it.

All errors are `QuestTransitionError`. Keep `resolve` and `choose` until T45.14b. Add a `get_quest_completion_service` provider.
RED anchor: the new unit test fails at import today.
Validation:
- `pytest tests/unit/engines/test_quest_completion_service.py tests/unit/engines/test_quest_chain_resolver.py -q`;
- Write `tests/integration/test_quest_completion_integration.py`, but do not run it: it needs the eval stack, and the group's live check runs it (DEC-412).
- `make check`.

Done when: unit tests cover each error, each override and a repeat call that offers again without paying; an integration test
completes a two-choice quest and finds only the chosen branch offered; `make check` is green.
LOC: about +150 non-test.

- [x] **T45.7a** `POST /v1/action`: the route, its models and safe retries
Pre-approved: public-interface · owner 2026-12-07 · DEC-383
Files: new `src/npc_engine/engines/action/__init__.py`, `src/npc_engine/engines/action/models.py`,
`src/npc_engine/engines/action/action_service.py`; a new `src/npc_engine/engines/quest/quest_view.py`; a new
`src/npc_engine/api/routes/action/__init__.py` and `src/npc_engine/api/routes/action/action.py`; a new
`src/npc_engine/api/dependencies_engines/action.py`; `src/npc_engine/api/dependencies_engines/__init__.py`;
`src/npc_engine/api/router_registry.py`; `src/npc_engine/api/errors/exception_handlers.py`;
`src/npc_engine/auth/middleware_helpers.py` (`_requires_idempotency_key`); `src/npc_engine/utils/errors.py`;
`contracts/openapi_v1.json`; `contracts/openapi.json`; tests: new `tests/unit/engines/test_action_service.py` and
`tests/unit/api/test_action_route.py`, `tests/unit/api/test_envelope_conformance.py`,
`tests/unit/conformance/test_v1_route_versioning.py`.
Deps: T42.1a, T42.2, T43.1
Spec: DEC-383. Declare all nine types and every response field now: adding a response enum value later fails the contract gate.
- **Request** (`extra="forbid"`): `ActionRequest {action_id: UUID, player_id, action}`; `action` is a Pydantic union discriminated on
  `type`. Ids are 1-128 characters.

  | `type` | Fields |
  |---|---|
  | `move` | `location_id` |
  | `buy`, `sell` | `npc_id`, `item_id`, `price` (1-1000) |
  | `give_item` | `npc_id`, `item_id` |
  | `change_relationship` | `npc_id`; `trust`, `fear`, `affection` (−15 to 15, default 0, at least one not 0) |
  | `change_reputation` | `faction_id`, `delta` (−100 to 100, not 0) |
  | `report_event` | `location_id`, `summary` (1-500), `event_type` (`^[a-z][a-z0-9_]{0,39}$`), `severity` (0-100), `witness_ids` (optional, at most 20) |
  | `accept_quest` | `quest_id` |
  | `complete_quest` | `quest_id`, `choice_id` (optional) |

- **Response** `OkEnvelope[ActionResult]`: `action_id`, `type` (a `Literal` of the nine), and optional `event_id: str`,
  `balances {player: int, npc: int}`, `relationship {trust, fear, affection}`, `standing: int`, `quest: QuestView`,
  `next_quest_ids: list[str]`.
- **`QuestView`** (`quest_view.py`): `quest_id`, `title`, `status: QuestStatus`, `objectives: list[QuestObjectiveInput]`,
  `choice_ids: list[str]`, `chosen_choice_id: str | None`, `currency_reward: int | None`.
- **`ActionRejectedError`** in `errors.py`: `code: str`, `detail: str`, `details: tuple[str, ...] = ()`. Its exception handler answers 404
  for `NOT_FOUND` and `QUEST_NOT_FOUND`, and 409 for every other code, with `detail` as the message and one `ErrorDetail` per entry.
- **`ActionService(idempotency, handlers)`.** `handlers` maps an action type to
  `Callable[[UUID, str, Action], Awaitable[ActionResult]]` (a type alias, not a Protocol; the arguments are action id, player id and
  action). `execute(request)`:
  1. `preflight` with the action id as key, method `ACTION`, path `/v1/action`, an empty query string and the request's
     `model_dump_json()` as the body;
  2. `replay`: return the stored `ActionResult`. `conflict`: `ACTION_ID_REUSED`. `in_flight`: `ACTION_IN_PROGRESS`;
  3. `proceed`: run the handler, then `finalize` with 200 and the result's JSON. On any `Exception` from the handler, `release` the id
     and re-raise. If `finalize` fails, log it and still return the result: the action is committed, so never release then;
  4. a type with no handler raises `EngineWiringError`. T45.7b to T45.11 add the handlers.
- **Domain errors.** The service turns `NodeNotFoundError` and `ReputationNotFoundError` into `NOT_FOUND`,
  `CurrencyInsufficientFundsError` into `INSUFFICIENT_FUNDS`, `ItemTransferValidationError` into `ITEM_NOT_OWNED`,
  `RelationDeltaExceededError` into `RELATION_LIMIT_REACHED`, and `QuestTransitionError` into its own code. Message texts name the
  ids in the request, never `str(exc)`.
- **Header.** `_requires_idempotency_key` returns false for exactly `{API_V1_PREFIX}/action`.
- **Contract.** Run `python scripts/gates/check_api_contract.py --update` and `make generate-openapi` in the same commit.

RED anchor: the two new test files fail at import today.
Validation:
- `pytest tests/unit/engines/test_action_service.py tests/unit/api tests/unit/conformance -q`;
- `make check`.

Done when: tests with a stub handler cover proceed, replay, both 409s, release on error, a failing `finalize`, each domain error,
each field limit (422) and the header exemption; `make check` is green.
LOC: about +330 non-test. ✅ AUTO (T45.7a, 2026-12-07)

- [ ] **T45.7b** Action `move`
Pre-approved: public-interface · owner 2026-12-07 · DEC-383
Files: a new `src/npc_engine/graph/character/action_participants.py`; a new
`src/npc_engine/graph/repositories/player_action_repository.py`; `src/npc_engine/graph/location/location_history_service.py` (type
annotation only); a new `src/npc_engine/engines/action/move_handler.py`; `src/npc_engine/api/dependencies_engines/action.py`; tests: new
`tests/unit/engines/test_action_move.py` and `tests/integration/test_action_move_integration.py`.
Deps: T45.7a, T39.6
Spec: DEC-383.
- `require_participants(tx, *, player_id, npc_ids: Sequence[str] = ()) -> None`: the player must be an active `Character` with
  `is_player = true`, and each NPC an active `Character` that is not a player. Otherwise raise `NodeNotFoundError` with the first
  missing id. T45.8 to T45.10 reuse it.
- `Neo4jPlayerActionRepository.move_player(*, player_id, location_id, tick_id) -> None`, in one transaction:
  1. `require_participants`, then check the `Location` exists (`NodeNotFoundError`);
  2. `MATCH (c:Character {id: $player_id}) SET c.last_graph_updated_at = datetime()`, which locks the player; then read the current
     `LOCATED_AT` location and its `arrived_at_tick`;
  3. already at the target: stop, write nothing more;
  4. an old location: `record_departure` with `reason="player_move"`; a missing arrival tick counts as `tick_id`. No old location:
     skip this step;
  5. `CYPHER_UPDATE_LOCATED_AT` from `graph/scheduling/routine_queries.py`.
- Widen the first parameter of `record_departure` to `AsyncSession | AsyncTransaction`.
- `move_handler.py`: a small class that takes the repository and the clock; its `handle` method matches the `ActionService` alias and
  returns a result with only `action_id` and `type`. Register it in `dependencies_engines/action.py`.

RED anchor: the new unit test fails at import today.
Validation:
- `pytest tests/unit/engines/test_action_move.py tests/unit/api/test_action_route.py -q`;
- Write `tests/integration/test_action_move_integration.py`, but do not run it: it needs the eval stack, and the group's live check runs it (DEC-412).
- `make check`.

Done when: integration tests cover a first move (no `WAS_AT`), a second move (one `WAS_AT`, one `LOCATED_AT`), a move to the same
place, and an unknown player, NPC-as-player and location; `make check` is green.
LOC: about +140 non-test.

- [ ] **T45.8** Actions `change_relationship` and `change_reputation`
Pre-approved: public-interface · owner 2026-12-07 · DEC-383
Files: `src/npc_engine/graph/repositories/player_action_repository.py`; a new
`src/npc_engine/engines/action/standing_handlers.py`; `src/npc_engine/api/dependencies_engines/action.py`; tests: new
`tests/unit/engines/test_action_standing.py` and `tests/integration/test_action_standing_integration.py`.
Deps: T45.7b
Spec: DEC-383.
- **`change_relationship`** changes the edge from the NPC to the player. In order: `require_participants` in its own transaction;
  `ensure_relation_edge(session, src_id=npc_id, dst_id=player_id)`; `apply_relation_delta` with the three deltas,
  `cause_id="action:{action_id}"` and the clock's tick. Return the clamped values as `relationship`.
- **`change_reputation`**: in one transaction, `require_participants` for the player, then `adjust_reputation`. Return the new value as
  `standing`.
- Two small handler classes, registered like `move`. The repository's methods take the settings `apply_relation_delta` needs through
  its constructor.

RED anchor: the new unit test fails at import today.
Validation:
- `pytest tests/unit/engines/test_action_standing.py -q`;
- Write `tests/integration/test_action_standing_integration.py`, but do not run it: it needs the eval stack, and the group's live check runs it (DEC-412).
- `make check`.

Done when: integration tests cover first contact (the edge is created), an existing edge, `RELATION_LIMIT_REACHED` after repeated
changes, values held within 0-100, reputation held within ±100, and an unknown NPC and faction; `make check` is green.
LOC: about +110 non-test.

- [ ] **T45.9** Action `report_event`
Pre-approved: public-interface · owner 2026-12-07 · DEC-383
Files: a new `src/npc_engine/graph/repositories/reported_event_repository.py`; `src/npc_engine/graph/event/event_queries.py`; a new
`src/npc_engine/engines/action/report_event_handler.py`; `src/npc_engine/api/dependencies_engines/action.py`; tests: new
`tests/unit/engines/test_action_report_event.py` and `tests/integration/test_action_report_event_integration.py`.
Deps: T45.7b, T41.6
Spec: DEC-383.
- **Handler.** Replace line breaks in `summary` with one space. Run it through the input moderation service
  (`ContentRatingViolationError` is already a 422). Build the event with `validate_node_write(registry, "event", ...)`, as
  `build_lifecycle_event` does:
  - `id` = `action:{action_id}`, `src_character_id` = the player, `tick_id` = the clock's tick, `occurred_at` and
    `last_graph_updated_at` = now in ISO form;
  - `is_public: true`, and `is_canonical: false` so gossip can distort it;
  - `producer` and `origin_engine` = `action`; the rest from the request.
- **Repository**, one transaction: `require_participants(player, witness_ids)`; check the `Location`; `upsert_event`; witnesses; the
  player.
  - `witness_ids` omitted or null: every active NPC there, with `seed_awareness_tx`.
  - A list: exactly those NPCs, wherever they are. An empty list: nobody.
  - The player always knows it.
- New query in `event_queries.py`, used for listed witnesses and for the player:
  `UNWIND $character_ids AS cid MATCH (c:Character {id: cid}), (e:Event {id: $event_id}) MERGE (c)-[k:KNOWS_ABOUT]->(e)
  SET k.knowledge_state = 'knows', k.learned_at_tick = $tick_id`.
- Return `event_id`.

RED anchor: the new unit test fails at import today.
Validation:
- `pytest tests/unit/engines/test_action_report_event.py -q`;
- Write `tests/integration/test_action_report_event_integration.py`, but do not run it: it needs the eval stack, and the group's live check runs it (DEC-412).
- `make check`.

Done when: integration tests cover the three `witness_ids` cases, the player knowing the event, `get_events_for_npc` returning it
as firsthand for a witness, and an unknown witness writing nothing; a unit test covers a summary with line breaks; `make check`
is green.
LOC: about +130 non-test.

- [ ] **T45.10** Actions `buy`, `sell` and `give_item`
Pre-approved: public-interface · owner 2026-12-07 · DEC-383
Files: a new `src/npc_engine/graph/repositories/player_trade_repository.py`; a new
`src/npc_engine/engines/action/trade_handlers.py`; `src/npc_engine/api/dependencies_engines/action.py`; tests: new
`tests/unit/engines/test_action_trade.py` and `tests/integration/test_action_trade_integration.py`.
Deps: T45.7b
Spec: DEC-383. The game sets the price. Money and item move in one transaction:
1. `require_participants(player, [npc])`;
2. the `Item` exists (`NodeNotFoundError`), then its giver owns it: `check_item_possession_in_tx`, or raise
   `ItemTransferValidationError` with code `ITEM_NOT_OWNED`. The giver is the NPC for `buy`, the player for `sell` and `give_item`;
3. for `buy` and `sell`, `execute_currency_transfer_in_tx` from the one who receives the item to the giver;
4. `execute_item_transfer_in_tx`, quantity 1.

`request_id` and `idempotency_key` are the action id, `session_scope` is `action:{action_id}` (so the 5000-per-session cap is not a
lifetime cap), and `transfer_kind` is the action type. `buy` and `sell` return `balances`, `give_item` does not.
RED anchor: the new unit test fails at import today.
Validation:
- `pytest tests/unit/engines/test_action_trade.py -q`;
- Write `tests/integration/test_action_trade_integration.py`, but do not run it: it needs the eval stack, and the group's live check runs it (DEC-412).
- `make check`.

Done when: integration tests cover all three types, a buyer short of money (nothing moves), an item the giver does not own, an
unknown item, and the same action id twice (moves once); `make check` is green.
LOC: about +140 non-test.

- [ ] **T45.11** Actions `accept_quest` and `complete_quest`
Pre-approved: public-interface · owner 2026-12-07 · DEC-383, DEC-384
Files: a new `src/npc_engine/engines/action/quest_handlers.py`; `src/npc_engine/engines/quest/quest_view.py`;
`src/npc_engine/engines/action/action_service.py`; `src/npc_engine/api/dependencies_engines/action.py`; tests: new
`tests/unit/engines/test_action_quest.py` and `tests/integration/test_action_quest_integration.py`.
Deps: T45.6b, T45.7b
Spec: DEC-383, DEC-384.
- `quest_view.py`: `quest_view_from_state(state: QuestStateRecord) -> QuestView`.
- `accept_quest` checks the player with `require_participants` (add `check_player` to `Neo4jPlayerActionRepository` if it has no such
  method), calls `QuestLifecycleEngine.accept_quest` and returns `quest`.
- `complete_quest` calls `QuestCompletionService.complete` and returns `quest` and `next_quest_ids`.
- The `QuestTransitionMeta` uses the action id as `request_id` and `idempotency_key`, the player as `actor_id`, the action type as
  `reason`, and the SHA-256 of the action's JSON as `idempotency_request_hash`.
- `ActionService` passes `unmet_objective_ids` into `ActionRejectedError.details`.

RED anchor: the new unit test fails at import today.
Validation:
- `pytest tests/unit/engines/test_action_quest.py tests/unit/engines/test_action_service.py -q`;
- Write `tests/integration/test_action_quest_integration.py`, but do not run it: it needs the eval stack, and the group's live check runs it (DEC-412).
- `make check`.

Done when: a unit test proves the wired handler map covers all nine types; integration tests cover accept, complete with an unmet
objective (409, ids in `details`), complete, and complete again; `make check` is green.
LOC: about +90 non-test.

- [ ] **T45.12** `GET /v1/player/{player_id}/quests`
Pre-approved: public-interface · owner 2026-12-07 · DEC-383
Files: `src/npc_engine/graph/quest/quest_writer.py` (a list read); `src/npc_engine/graph/repositories/quest_repository.py`;
`src/npc_engine/engines/ports/quest_port.py`; a new `src/npc_engine/api/routes/quest/player_quests.py`;
`src/npc_engine/api/routes/quest/__init__.py`; `src/npc_engine/api/router_registry.py`; `contracts/openapi_v1.json`;
`contracts/openapi.json`; tests: a new `tests/unit/api/test_player_quests_route.py`,
`tests/unit/conformance/test_v1_route_versioning.py`, `tests/integration/test_quest_repository_integration.py`.
Deps: T45.2, T45.11
Spec: the game's quest log. Return `OkEnvelope[list[QuestView]]` with every `QuestState` of the player, newest `updated_at` first,
then by quest id, mapped with `quest_view_from_state`. A player with none, or an unknown one, gets an empty list. At most 100 rows.
Then run `python scripts/gates/check_api_contract.py --update` and `make generate-openapi` in the same commit.
RED anchor: the new route test fails today with 404.
Validation:
- `pytest tests/unit/api/test_player_quests_route.py tests/unit/conformance -q`;
- Write `tests/integration/test_quest_repository_integration.py`, but do not run it: it needs the eval stack, and the group's live check runs it (DEC-412).
- `make check`.

Done when: an integration test lists two states for one player and none of another's; `make check` is green.
LOC: about +60 non-test.

- [ ] **T45.13** Seed the amulet fork and its follow-up quests
Files: `demo_game/seeds/seed_world_data.py`; `demo_game/seeds/seed_domain.py`; tests
`demo_game/tests/seeds/test_quest_chain_seed.py`, `demo_game/tests/seeds/test_seed.py`,
`demo_game/tests/seeds/test_seed_exp223.py`, `demo_game/tests/seeds/test_seed_h2.py` and a new
`tests/integration/test_seeded_quest_fork.py`.
Deps: T45.11
Spec: DEC-385. Write each `definition` as a dict in `seed_world_data.py` and store it with `json.dumps`.
- **`aldric_deliver_quest`**: title "Return the Ancient Amulet"; objective `deliver_amulet` (deliver `ancient_amulet`); two choices:

  | `choice_id` | `deliver_to_id` | `currency_reward` | `reward_source_id` | `faction_id`, delta | Unlocks |
  |---|---|---|---|---|---|
  | `aldric` | `aldric_merchant` | 50 | `aldric_merchant` | `city_guard`, +10 | `demo_patrol_duty` |
  | `lira` | `lira_fence` | 80 | `system` | `thieves_guild`, +10 | `demo_missing_goods` |

- **Follow-ups**, all paid by `system`; objective ids are `<type>_<target_id>`:

  | Quest | Title | Objectives | Pays |
  |---|---|---|---|
  | `demo_patrol_duty` | Patrol Duty | visit `loc_market_square`, visit `loc_tavern`, talk `captain_sorn` | 20 |
  | `demo_captain_report` | Report to the Captain | talk `captain_sorn` | 15 |
  | `demo_missing_goods` (giver becomes `lira_fence`) | The Missing Goods | visit `loc_market_square`, talk `aldric_merchant` | 20 |
  | `demo_fence_confrontation` | Confront the Fence | talk `lira_fence` | 15 |

- **Edges.** Two new `UNLOCKS` edges with `on_outcome="choice"` and `on_choice_id`. `_QUEST_UNLOCKS_CHAINS` becomes a list of
  4-tuples whose last item is the choice id or None; write `on_choice_id` only when it is set. The total goes from 8 to 10.
- **`_seed_quests`** writes the Quest node (with its definition) and the `HAS_QUEST` edge directly, then the cache file as today. It
  no longer calls `/v1/quest/offer`. Delete its `try/except` and the LLM fallback: a seeding error must stop the seed. Keep the
  "already exists, skip" check.
- Do not touch `evals/fixtures/eval_world_baseline.json`: it is frozen.
- Faction ids: confirm `city_guard` and `thieves_guild` exist in the seed; if one does not, halt
  `blocked-prerequisite faction-id <id>`.

RED anchor: a new unit test fails today: the seeded `aldric_deliver_quest` payload must have a `definition` that
`parse_quest_definition` accepts, with choices `aldric` and `lira`.
Validation:
- `pytest demo_game/tests/seeds -q`;
- Write `tests/integration/test_seeded_quest_fork.py`, but do not run it: it needs the eval stack, and the group's live check runs it (DEC-412).
- `make check`.

Done when: a unit test parses all five definitions; the integration test reads the seeded world and finds the five definitions, the
two choice edges and every target node; `make check` is green.
LOC: about +60 non-test.

- [ ] **T45.14a** Remove the demo client's calls to the old quest routes
Pre-approved: public-interface · owner 2026-12-07 · DEC-383
Files: `demo_game/client/_quest.py` (`post_quest_offer`, `post_quest_choice`); `demo_game/branches/branch_effects.py`
(`OfferQuestEffect`); `demo_game/branches/__init__.py`; `src/npc_engine/scripts/manual_system_test_v14.ps1`; tests
`demo_game/tests/core/test_client.py`, `demo_game/tests/core/test_h0_client_methods.py`,
`demo_game/tests/core/test_branch_effects.py`, `tests/unit/api/test_client_paths_phase2.py`.
Deps: T45.12, T45.13
Spec: DEC-383. After T45.13 only tests use these.
- Delete the two client methods, `OfferQuestEffect` and their tests. Keep `post_quest_generate`.
- In the PowerShell script, delete every section that calls a route that is in neither `contracts/openapi.json` nor the admin app.
  Replace the quest section with three `POST /v1/action` calls: accept `aldric_deliver_quest`, complete it with choice `aldric`, and
  complete it again with the same choice. Use a new UUID as `action_id` for each call.

RED anchor: `git grep -n "quest/offer\|post_quest_choice\|OfferQuestEffect" -- demo_game src/npc_engine/scripts` prints lines today and
must print nothing.
Validation:
- the grep;
- `pytest demo_game/tests tests/unit/api/test_client_paths_phase2.py -q`;
- `make check`.

Done when: the grep prints nothing and `make check` is green.
LOC: about −90 non-test.

- [ ] **T45.14b** Delete the old quest routes, services and helpers
Pre-approved: file-deletion, public-interface · owner 2026-12-07 · DEC-383, DEC-384
Files: `src/npc_engine/api/routes/quest/quest.py` (delete); `src/npc_engine/api/routes/quest/__init__.py`;
`src/npc_engine/api/router_registry.py`; `src/npc_engine/api/helpers/quest_helpers.py`;
`src/npc_engine/api/helpers/action_helpers.py` (delete); `src/npc_engine/api/helpers/__init__.py`; `src/npc_engine/api/schemas.py`;
`src/npc_engine/api/dependencies_engines/quest.py`; `src/npc_engine/api/dependencies_engines/__init__.py`;
`src/npc_engine/api/dependencies.py`; `src/npc_engine/engines/quest/quest_reward_router.py` (delete);
`src/npc_engine/engines/quest/quest_lifecycle_engine.py`; `src/npc_engine/engines/quest/quest_chain_resolver.py`;
`src/npc_engine/engines/quest/quest_offer_service.py`; `src/npc_engine/engines/quest/__init__.py`;
`src/npc_engine/engines/interaction/quest_handler.py` (delete); `src/npc_engine/engines/interaction/quest_verifier.py` (delete);
`src/npc_engine/engines/interaction/__init__.py`; `src/npc_engine/engines/ports/quest_port.py`;
`src/npc_engine/graph/graph_writer.py` (`apply_buy_sell_currency_transfer`);
`src/npc_engine/graph/repositories/quest_reward_repository.py` (delete);
`src/npc_engine/graph/repositories/interaction_repository.py`;
`src/npc_engine/graph/quest/quest_verification_queries.py` (delete); `src/npc_engine/graph/quest/__init__.py`;
`contracts/openapi_v1.json`; `contracts/openapi.json`; tests
`tests/contract/test_quest_contract.py`, `tests/unit/api/test_quest_routes_v14.py`, `tests/unit/api/test_auth_permissions_v13.py`,
`tests/unit/conformance/test_sev08_quest_reward_atomicity.py`, `tests/unit/conformance/test_sev14_type_safety.py`,
`tests/unit/conformance/test_v1_route_versioning.py`, `tests/unit/engines/test_quest_verifier.py`,
`tests/unit/graph/test_graph_writer_currency_coordinator_v14.py`, `tests/unit/graph/test_quest_reward_repository.py`,
`tests/unit/graph/test_quest_reward_routing_v14.py`, `tests/unit/graph/test_quest_phase4.py`,
`tests/integration/test_quest_repository_integration.py` and other tests of a deleted symbol.
Deps: T45.14a, T45.3
Spec: DEC-383, DEC-384, programme rule 7. `/v1/action` is now the one path.
- **Delete:** `POST /v1/quest/offer` and `POST /v1/quest/{quest_id}/choose` with their schemas; the reward router, its repository,
  port and provider; `update_objective` and `evaluate_completion`; `QuestChainResolver.resolve` and `choose`;
  `offer_draft_quest`; the interaction quest handler and verifier; the `count_*` reads in `interaction_repository.py` and
  `quest_verification_queries.py`; the action
  helpers; `apply_buy_sell_currency_transfer`.
- **Before deleting a symbol**, grep it in `src`, `demo_game`, `evals`, `e2e` and `server_ui`. Keep a symbol that something outside this
  list still uses, and name it in the commit body. `quest_error_to_http` stays if `quest_generation.py` uses it.
- **Keep:** `/v1/admin/quests/*` and the `propose_quest` and `claim_completion` dialogue actions.
- **Tests.** Delete a test file only when everything it tests is deleted; otherwise delete just those tests. T45.6a's tests replace
  `test_sev08`'s atomicity cover.
- **Contract.** Run `python scripts/gates/check_api_contract.py --update` and `make generate-openapi` in the same commit.

RED anchor: `git ls-files src/npc_engine/api/routes/quest/quest.py src/npc_engine/engines/interaction/quest_verifier.py` prints two
paths today and must print nothing.
Validation:
- `git grep -nE "QuestRewardRouter|apply_rewards_atomic|evaluate_completion|update_objective|apply_buy_sell_currency_transfer|verify_objectives" -- src demo_game tests`
  prints nothing;
- `pytest tests/unit tests/contract demo_game/tests -q`;
- Write `tests/integration/test_quest_repository_integration.py tests/integration/test_action_quest_integration.py`, but do not run it: it needs the eval stack, and the group's live check runs it (DEC-412).
- `make check`.

Done when: both greps print nothing and `make check` is green.
LOC: about −1,100 non-test.

- [ ] **T45.15** Live check of the action and quest work
Files: a new `planning/evidence/T45.15_live_check.txt`; the integration tests below (fixes to the tests only).
Deps: T45.2, T45.3, T45.4, T45.5, T45.6b, T45.7b, T45.8, T45.9, T45.10, T45.11, T45.12, T45.13, T45.14b
Spec: DEC-412. The tasks of this group wrote their integration tests without running them. Run them all once, on one fresh stack.
If a test fails because of a product bug, halt `blocked-prerequisite live-check T45.15 <test> <cause>` and change no file under `src/`;
if the test itself is wrong (a wrong fixture, a wrong assumption about seeded data), fix the test and say so in the evidence file.
RED anchor: `git ls-files planning/evidence/T45.15_live_check.txt` prints nothing today and must print the path.
Validation:
- Needs a running stack. Run `bash scripts/eval_stack_at.sh HEAD --reset`, then `make eval-stack-seed`, then
  `pytest tests/integration/test_action_move_integration.py tests/integration/test_action_quest_integration.py tests/integration/test_action_report_event_integration.py tests/integration/test_action_standing_integration.py tests/integration/test_action_trade_integration.py tests/integration/test_generated_quest_definition.py tests/integration/test_quest_completion_integration.py tests/integration/test_quest_objective_integration.py tests/integration/test_quest_repository_integration.py tests/integration/test_seeded_quest_fork.py -q -rs` with `NEO4J_URI=bolt://localhost:7688` and the `.env` Neo4j credentials set for that one command. A skipped test
  is a failure. Leave the stack seeded;
- write the command, the sha and the pytest summary line in the evidence file.

Done when: the evidence file shows every listed test passed with none skipped.
LOC: 0 non-test.

### Phase T46

*Docs and release proof.*

- [ ] **T46.1** Generate the route tables in `docs/API.md`
Files: a new `scripts/gates/check_api_doc.py`; `Makefile` (`check-api-doc`, `generate-api-doc`); `docs/API.md`; a new
`tests/unit/scripts/test_check_api_doc.py`.
Deps: T42, T43, T45
Spec: 95 of the 135 routes in `docs/API.md` do not exist. A generated table cannot drift.
- The script builds both apps (`build_app()` from `scripts/gates/api_contract_extractor.py`, and `build_admin_app(settings)`) and
  renders one Markdown table per app: method, path, and the first line of the handler's docstring. Include WebSocket routes, with
  method `WS`. Leave out `/openapi.json`, `/docs`, `/redoc` and static mounts. Sort by path, then method.
- It writes between `<!-- routes:public start -->` / `<!-- routes:public end -->` and the same pair for `admin`. A missing marker
  is an error.
- With no argument it compares and exits 1 with the missing and extra routes; `--update` writes. Follow the structure of
  `scripts/gates/check_readme_paths.py`. Like that gate, it is not a `make check` prerequisite: the unit test runs the comparison
  on the real file.
- In `docs/API.md`, add a "Routes" section with the two pairs of markers after "Base URL", and run `--update`. T46.2 rewrites the rest.

RED anchor: the new test file fails at import today.
Validation:
- `pytest tests/unit/scripts/test_check_api_doc.py -q`;
- `python scripts/gates/check_api_doc.py`;
- `make check`.

Done when: tests cover an up-to-date file, a missing route, an extra route and a missing marker, plus the real file;
`make check` is green.
LOC: about +110 non-test.

- [ ] **T46.2** Rewrite the rest of `docs/API.md`
Files: `docs/API.md`.
Deps: T46.1
Spec: every section outside the generated tables describes what the code does now. Read the code for each fact; do not copy the old
text. Delete every section about a route that is not in the tables. Keep, in this order:
1. Base URL: two ports, and "on Windows use `127.0.0.1`, not `localhost`: new connections to `localhost` took about 2 s longer when
   measured on 2026-12-07";
2. Authentication and scopes, CORS, rate limiting, the idempotency header and its `/v1/action` exemption;
3. Routes (generated);
4. The success envelope, and the error envelope with a table of every error code a game can get, its HTTP status and whether to retry;
5. Dialogue over REST and WS: request, response fields, every WS frame type, the four `llm_*` codes and `graph_unavailable`;
6. `POST /v1/action`: one request and response example per type, its error codes, how to retry with the same `action_id`, and the
   gap DEC-383 accepts;
7. Quests: definition, the four checks, accept, complete, choices, the quest log, with the amulet fork as the example;
8. Health, readiness and the clock;
9. A short admin section: what it is for, and that its routes are in the table.

RED anchor: `grep -c "v1/quest/offer\|/v1/investigations\|/v1/chapters" docs/API.md` prints 1 or more today and must print 0.
Validation:
- the grep;
- every `/v1/...` path written in the prose is in `contracts/openapi.json` or the admin table;
- `pytest tests/unit/scripts/test_check_api_doc.py -q`;
- `make check`.

Done when: the grep prints 0, the nine sections exist in that order, and `make check` is green.
LOC: 0 non-test.

- [ ] **T46.3** Remove dead routes and engines from the other docs
Files: `docs/ENGINES.md`; `docs/DEMO_SCRIPT.md`; `docs/INTEGRATION.md`; `docs/ARCHITECTURE.md`; `docs/overview.md`;
`docs/BUSINESS_REQUIREMENTS.md`; `docs/DEMO.md`; `README.md`; `docker-compose.freeze.yml` (one comment).
Deps: T46.1
Spec: ISSUE-377, ISSUE-349.
- **`ENGINES.md`.** Delete the rows for engines with no directory under `src/npc_engine/engines/` (mood contagion, clique formation,
  deception, currency, skills and XP on 2026-12-07). In every remaining row, remove API paths that are not in the `docs/API.md`
  tables. The quest lifecycle row points to `POST /v1/action`. The chapter row says that no route or client reads chapters today.
- **`DEMO_SCRIPT.md`.** Rebuild the act table and the API-call list from `SCENES` in `demo_game/runners/run.py`.
- **`docker-compose.freeze.yml`.** In the comment, `POST /v1/admin/clock/advance` becomes `POST /v1/clock/advance`. Change nothing else.
- **The other files.** Remove or correct each `/v1/...` path that is not in the tables.

RED anchor: `grep -c "Mood contagion\|Clique formation\|Skills & XP" docs/ENGINES.md` prints 3 today and must print 0.
Validation:
- the grep;
- for each file above, every `/v1/...` path is in the `docs/API.md` tables (`grep -oE "/v1/[a-zA-Z0-9_/{}*-]+"`);
- `make check`.

Done when: both checks hold and `make check` is green.
LOC: 0 non-test.

- [ ] **T46.4** The quest fork works over HTTP
Files: a new `tests/integration/test_quest_fork_over_http.py`.
Deps: T45.14b
Spec: ISSUE-394. Drive the running eval app with `httpx`, at `EVAL_BASE_URL` (default `http://127.0.0.1:8001`) and with the API key
from `.env`, as the other eval-stack tests do. Skip when the stack is not reachable. Create two new player characters, each with its
own quest and item, through `/v1/graph/*`, so the test does not use up the seeded amulet. Copy the shape of the seeded fork: one deliver
objective, two choices, two `UNLOCKS` edges to two defined follow-ups. Clean up what it creates.
- Player 1: the follow-up is locked (409 `QUEST_LOCKED`); accept; complete without a choice (409 `QUEST_CHOICE_REQUIRED`); complete
  without the item (409 `QUEST_OBJECTIVES_UNMET`, the id in `details`); get the item; complete with choice 1; check the balance, the
  standing, the item's owner and `next_quest_ids`; complete again with a new `action_id` (same result, balance unchanged); complete
  with choice 2 (409 `QUEST_CHOICE_FINAL`); the quest log lists both quests.
- Player 2: choice 2 unlocks the other follow-up, not the first.

This is a proof of finished work, so the new test should pass at once. If it fails because of a product bug, halt
`blocked-prerequisite quest-fork <cause>`; do not change `src/`.
RED anchor: `git ls-files tests/integration/test_quest_fork_over_http.py` prints nothing today and must print the path.
Validation:
- Needs a running stack. Run `bash scripts/eval_stack_at.sh HEAD --reset`, then `make eval-stack-seed`, then
  `pytest tests/integration/test_quest_fork_over_http.py -q` with `NEO4J_URI=bolt://localhost:7688` and the `.env` Neo4j
  credentials set for that one command. A skipped test is a failure: halt `blocked-prerequisite eval-stack <cause>`. Leave
  the stack seeded;
- `make check`.

Done when: the test passes against the eval stack with no skip, and `make check` is green.
LOC: 0 non-test.

- [ ] **T46.5** The second-session memory scenario is a collected test
Files: `e2e/scenarios/scenario_memory_recall_e2e.py`.
Deps: T43.3b, T39.6
Spec: ISSUE-311. The file has only `run()`, so pytest collects nothing. Add `def test_memory_is_recalled_in_a_second_session() -> None`
that calls `run()`, with the same markers as the other scenarios that chat with the LLM, and keep the script entry point. Correct a
request in it only if the route or its envelope has changed since it was written. Then run it on the live stack.
RED anchor: `pytest e2e/scenarios/scenario_memory_recall_e2e.py --collect-only -q --scenarios-only` collects 0 tests today and must
collect 1.
Validation:
- the collect command;
- Needs a running stack: `bash scripts/eval_stack_at.sh HEAD --reset`, `make eval-stack-seed`, then
  `NPC_BASE_URL=http://127.0.0.1:8001 NPC_ADMIN_URL=http://127.0.0.1:8091 NPC_API_KEY=<API_KEY_SECRET from .env> pytest e2e/scenarios/scenario_memory_recall_e2e.py --scenarios-only -q`.
  A skip is a failure: halt `blocked-prerequisite eval-stack <cause>`. Never print the key. Leave the stack seeded;
- `make check`.

Done when: the scenario passes live (paste pytest's last line in the commit body) and `make check` is green.
LOC: about +5 non-test.

- [ ] **T46.6** Live proof that the release works
Files: a new `planning/evidence/T46.6_release_proof.txt`.
Deps: T43, T44, T45, T46.5
Spec: run these on one freshly built and seeded eval stack (`bash scripts/eval_stack_at.sh HEAD --reset`, `make eval-stack-seed`), and write
each command, its key output and PASS or FAIL in the file, with the stack's sha. Write no API key in it.
1. `make demo-run-live`: every pillar is green.
2. Chat with `mira_innkeeper`. Then `report_event` with `witness_ids: ["mira_innkeeper"]`, a summary naming a made-up person, and ask her
   about it at once: the context receipt (`include_context_receipt`) or her reply contains the name. This proves DEC-386.
3. Advance the clock with `POST /v1/clock/advance` until a second NPC has a `KNOWS_ABOUT` edge to that event, for at most 30 gossip
   intervals. Read the edges over bolt (`:7688`).
4. The witness's own `KNOWS_ABOUT` edge is unchanged after step 3: `knowledge_state` is `knows` and `distorted_summary` is null.
5. Missing model: start a second app container on the same network with `docker compose run`, with the dialogue model set to
   `no-such-model:1b` and another host port. `/readiness` says `degraded`, and `POST /v1/dialogue` answers 503 `llm_unavailable`. Remove that container.
6. First turn: restart the eval Neo4j, then the eval app, wait for `/health`, and time one `POST /v1/dialogue` to `captain_sorn` and then a
   second. Record both times and the LLM time of each from the metrics route. PASS when the first turn's time outside the LLM is under 2 s.

If a step fails, commit nothing and halt `blocked-prerequisite release-proof <step> <cause>`; do not change `src/`.
RED anchor: `git ls-files planning/evidence/T46.6_release_proof.txt` prints nothing today and must print the path.
Validation:
- `grep -c "PASS" planning/evidence/T46.6_release_proof.txt` prints 6, and `grep -c "FAIL"` prints 0;
- `make check`.

Done when: the file is committed with six PASS lines, and `make check` is green.
LOC: 0 non-test.

- [ ] **T46.7** Contracts are current, and the changelog has 0.2.0
Files: `CHANGELOG.md`; `contracts/openapi_v1.json`; `contracts/openapi.json`; `docs/API_STABILITY.md`; `pyproject.toml`; `uv.lock`.
Deps: T46.2, T46.3, T46.4, T46.6
Spec:
- Run `python scripts/gates/check_api_contract.py --update` and `make generate-openapi`. If either file changes, include it.
- In `CHANGELOG.md`, add `## [0.2.0] - <today>` under `[Unreleased]`, for a game developer who has never seen the engine, at most 40
  lines: what it does, the routes a game uses, what an LLM failure looks like, how to retry an action, and known limits (the accepted
  gaps of DEC-381 to DEC-386). Say what changed since 0.1.0, and drop the 0.1.0 limits that no longer hold. Leave the 0.1.0 entry as it is.
- In `docs/API_STABILITY.md`, remove the exception for the two old quest routes and the line about `/v1/action` (DEC-389).
- In `pyproject.toml`, set the version to `0.2.0`, and refresh `uv.lock` if it records it.
- Do not create a tag and do not push.

RED anchor: `grep -c "^## \[0.2.0\]" CHANGELOG.md` prints 0 today and must print 1.
Validation:
- the grep;
- `python scripts/gates/check_api_contract.py`;
- `git diff --exit-code contracts` after a second `make generate-openapi`;
- `make check`.

Done when: all of these hold and `make check` is green.
LOC: 0 non-test.

### Phase T47

*Bargaining and selling (DEC-403). Not part of the 0.1.0 release: nothing in T46 waits for it.*

- [ ] **T47.1** Bargaining works when the player buys
Pre-approved: public-interface · owner 2026-12-07 · DEC-403
Files: `src/npc_engine/engines/interaction/trade_handler.py`; `src/npc_engine/engines/dialogue/dialogue_handler.py`; a new
`src/npc_engine/engines/dialogue/bargaining.py`; `src/npc_engine/engines/action/models.py`;
`src/npc_engine/engines/action/trade_handlers.py`; `src/npc_engine/api/dependencies_engines/action.py`;
`src/npc_engine/api/dependencies_advanced/social.py` (`get_negotiation_store`); `contracts/openapi_v1.json`;
`contracts/openapi.json`; tests: new `tests/unit/engines/test_bargaining.py`, `tests/unit/engines/test_action_trade.py`,
`tests/unit/api/test_negotiation_phase3.py`, `tests/integration/test_action_trade_integration.py`.
Deps: T45.10
Spec: DEC-403, which replaces "the game sets the price" in T45.10. Today only tests call `open_or_resume_trade` and
`apply_band_update`, so no bargain ever starts.
- **One store.** There are two `get_negotiation_store` providers, so two stores. Keep the one in `api/dependencies.py`, which the
  dialogue handler reads, and use it for the action handlers too.
- **During dialogue** (`bargaining.py`, called by `DialogueHandler.handle` after the relation deltas are applied):
  1. if the player has an open session with this NPC, call `apply_band_update` with the turn's trust and affection deltas;
  2. otherwise, if the resolved action is `propose_trade` and its `target_id` is in the NPC's `items_for_sale`, open a session with
     that item's `PriceRange`. Ignore any other target. Take the item type from the graph, and pass no `move` or amount: the model's
     `action.parameters` must not reach `open_or_resume_trade`, which would otherwise accept an offer the model made up.
- **Resuming.** `open_or_resume_trade` compares only the item id. Compare the seller too, so a second NPC never inherits a price.
- **`SaleItem` does not carry the lowest price**, because it goes into the prompt. Pass the ranges beside the prompt context, not in it.
- **`buy`** reads the item's value, type and rarity from the graph and prices it with `PricingEngine.price_range` and
  `get_price_context`, like the quote. No price: refuse
  with `NOT_FOR_SALE`. The least it accepts is the session's `threshold` when a session for this player, NPC and item exists, and the
  opening price otherwise. Less than that: refuse with `PRICE_TOO_LOW`. A completed `buy` clears the session.
- **Limit.** Raise the maximum of `price` in the request from 1000 to 5000, the currency cap: a rare item of value 600 opens at 1050.
- **Contract.** Run `python scripts/gates/check_api_contract.py --update` and `make generate-openapi` in the same commit.

RED anchor: `git grep -n "apply_band_update(" -- src` prints only the definition today and must also print a caller.
Validation:
- the grep;
- `pytest tests/unit/engines/test_bargaining.py tests/unit/engines/test_action_trade.py tests/unit/api/test_negotiation_phase3.py -q`;
- Write `tests/integration/test_action_trade_integration.py`, but do not run it: it needs the eval stack, and the group's live check runs it (DEC-412).
- `make check`.

Done when: tests show that Aldric's spice (value 120, at the market, in wartime) costs 202 without a bargain and 148 after enough
friendly turns, that 147 is refused and moves nothing, that a price or item invented by the model changes nothing, and that the amulet (value 0) cannot be
bought; `make check` is green.
LOC: about +110 non-test.

- [ ] **T47.2** The player can sell to an NPC, and bargain
Pre-approved: public-interface · owner 2026-12-07 · DEC-403
Files: `src/npc_engine/engines/economy/pricing_rules.yaml`; `src/npc_engine/engines/economy/pricing_rules_loader.py`;
`src/npc_engine/engines/economy/pricing_engine.py`; `src/npc_engine/engines/interaction/negotiation_store.py`;
`src/npc_engine/engines/interaction/trade_handler.py`; `src/npc_engine/engines/dialogue/bargaining.py`;
`src/npc_engine/engines/dialogue/system_state_context.py`; `src/npc_engine/engines/action/trade_handlers.py`;
`src/npc_engine/prompts/dialogue/system_v1.yaml` (rule 11); `src/npc_engine/prompts/dialogue/system_state_v1.yaml`;
`src/npc_engine/engines/dialogue/llm_config.yaml` (prompt version);
`src/npc_engine/graph/repositories/player_trade_repository.py`; `contracts/openapi_v1.json`; `contracts/openapi.json`; tests
`tests/unit/engines/test_economy_engine.py`,
`tests/unit/engines/test_bargaining.py`, `tests/unit/engines/test_system_state_context.py`,
`tests/unit/engines/test_action_trade.py`, `tests/unit/api/test_negotiation_phase3.py`,
`tests/unit/evals/test_run_config_hashing.py`, `tests/integration/test_action_trade_integration.py`.
Deps: T47.1
Spec: DEC-403.
- **Price.** The NPC opens at 0.5 times the item's value and goes up to 0.9 times, for every rarity. Put both numbers in
  `pricing_rules.yaml`. Location and world modifiers change the value first, as for buying; the faction discount does not apply.
  Round down. An item whose highest price is below 1 coin is not bought. The loader refuses rules where the highest buying price, as a
  multiple of value, is not below `lowest_multiplier` times (1 - `faction_discount`): a player could otherwise buy and resell at a profit in one place.
- **Money.** The NPC never offers more than its `currency_balance`: cap both prices at it. A balance of 0 means it buys nothing.
- **Bargaining.** A session gets a direction, `buy` or `sell`, from who owns the item. When the player sells, friendly turns move the
  asking price up from the opening price to the highest, and rude turns move it back, never below the opening price. Scale the turn's
  delta so that the whole range takes about as many friendly turns (trust +5, affection +5) as buying a common item: seven.
  `apply_band_delta` assumes that the limit is below the opening price, so it needs a separate calculation for selling.
- **Prompt.** `system_state` gains `items_npc_would_buy`: at most five of the player's items with id, name, type and the opening price
  the NPC offers. Rule 11 lets `propose_trade` name one of them. The highest price never enters the prompt. Raise the prompt version.
- **`sell`** works like `buy` in T47.1 with the comparison reversed: the most it accepts is the session's price, or the opening price
  without a session. More than that: refuse with `PRICE_TOO_HIGH`. Recheck the NPC's balance inside the transaction
  (`INSUFFICIENT_FUNDS`, nothing moves).
- **Contract.** Run `python scripts/gates/check_api_contract.py --update` and `make generate-openapi` in the same commit.
- The sell option in the Unity game belongs to the roadmap of that repository.

RED anchor: `git grep -n "items_npc_would_buy" -- src` prints nothing today and must print lines.
Validation:
- the grep;
- `pytest tests/unit/engines tests/unit/api/test_negotiation_phase3.py tests/unit/evals/test_run_config_hashing.py -q`;
- Write `tests/integration/test_action_trade_integration.py`, but do not run it: it needs the eval stack, and the group's live check runs it (DEC-412).
- `make check`.

Done when: tests show that an item of value 120, with no modifier, sells for 60 without a bargain and for 108 after enough friendly
turns, that 109 is refused, that an NPC with 50 coins offers at most 50, that buying and reselling an item to the same NPC never makes a profit
(values 1 to 200, with and without the faction discount; rounding can make a cheap item break even), and that the amulet cannot be sold; `make check` is green.
LOC: about +130 non-test.

- [ ] **T47.3** Live check of bargaining and selling
Files: a new `planning/evidence/T47.3_live_check.txt`; the integration tests below (fixes to the tests only).
Deps: T47.2
Spec: DEC-412. The tasks of this group wrote their integration tests without running them. Run them all once, on one fresh stack.
If a test fails because of a product bug, halt `blocked-prerequisite live-check T47.3 <test> <cause>` and change no file under `src/`;
if the test itself is wrong (a wrong fixture, a wrong assumption about seeded data), fix the test and say so in the evidence file.
RED anchor: `git ls-files planning/evidence/T47.3_live_check.txt` prints nothing today and must print the path.
Validation:
- Needs a running stack. Run `bash scripts/eval_stack_at.sh HEAD --reset`, then `make eval-stack-seed`, then
  `pytest tests/integration/test_action_trade_integration.py -q -rs` with `NEO4J_URI=bolt://localhost:7688` and the `.env` Neo4j credentials set for that one command. A skipped test
  is a failure. Leave the stack seeded;
- write the command, the sha and the pytest summary line in the evidence file.

Done when: the evidence file shows every listed test passed with none skipped.
LOC: 0 non-test.

### Phase T48

*LLM foundations: the engine keeps the secrets, and the dataset has a fixed shape (DEC-410, DEC-411). The engine tasks run after
T45 to T47, which still change what the prompt holds. T48.5 and T48.6 touch only `llm_lab/` and may run beside them.*

- [ ] **T48.1** Facts carry `share_at` and `topic`
Pre-approved: graph-schema · owner 2026-12-08 · DEC-411
Files: `src/npc_engine/type_registry/base_nodes/secret.yaml`; `src/npc_engine/type_registry/base_nodes/memory.yaml`;
`src/npc_engine/type_registry/base_nodes/belief.yaml`; `src/npc_engine/type_registry/base_nodes/goal.yaml`;
`src/npc_engine/type_registry/base_edges/knows_about.yaml`; `src/npc_engine/retrieval/context/context_utils.py`
(`NON_PROMPT_NODE_FIELDS`); `docs/DATA_MODELS.md`; tests under `tests/unit/type_registry/` and `tests/unit/retrieval/`.
Deps: T47, T46
Spec: DEC-410, ISSUE-510, `planning/LLM_TRAINING_PLAN.md` section 1, approved by the owner 2026-12-08.
- Add `share_at: { type: str, required: false }` and `topic: { type: str, required: false }` to the four node types, and to the
  `KNOWS_ABOUT` edge (a known event's sensitivity belongs to the knower, not to the event).
- `share_at` holds a `Standing` value (`HOSTILE` to `ALLIED`). The type registry rejects any other value.
- **Defaults.** Empty `share_at` means anyone, except on `Secret`, where empty means never: secrets are withheld today and stay so.
- `share_at` is added to `NON_PROMPT_NODE_FIELDS`; `topic` too (it reaches the prompt only through T48.2's `withheld`).
- No reader or writer changes in this task.
RED anchor: a new registry test that validates a memory with `share_at: "FRIENDLY"` fails today (unknown field).
Validation: `pytest tests/unit/type_registry tests/unit/retrieval -q`; `make check-fast`.
Done when: a test accepts each Standing value on each of the five types, rejects `share_at: "BESTIE"`, and shows neither field in
a serialized context; `make check-fast` is green.
LOC: about +40 non-test.

- [ ] **T48.2** One filter withholds what the player has not earned
Pre-approved: public-interface · owner 2026-12-08 · DEC-411
Files: a new `src/npc_engine/retrieval/context/context_withhold.py`; `src/npc_engine/retrieval/context/context_builder.py`;
`src/npc_engine/retrieval/context/context_graph_readers.py` (return `share_at`/`topic`);
`src/npc_engine/engines/dialogue/system_state_context.py` (carry `allowed_share_at`); `src/npc_engine/engines/dialogue/dialogue_handler.py`;
tests: a new `tests/unit/retrieval/test_context_withhold.py`, `tests/unit/engines/test_system_state_context.py`.
Deps: T48.1
Spec: plan section 1, "Rules".
- **Layers.** `Standing` lives in `engines/`, so retrieval never compares bands. The engine resolves the player's standing and puts
  `allowed_share_at: frozenset[str]` (every band at or below it, from `STANDING_ORDER`) on `SystemStateContext`. No player: the
  empty set plus the anyone case.
- **One filter.** `withhold(items, allowed, player_message) -> tuple[list, list[WithheldTopic]]`, a pure function, called once in
  `context_builder.py` on the tier-A items just before serialization, so no slot goes around it. It covers secrets, memories,
  player memories, beliefs, goals and `event:` items.
- An item is kept when its `share_at` is empty (non-secret) or in `allowed`. Otherwise it is dropped, and:
  - a goal always adds `{"topic", "blocked_by": "trust"}` (a hidden goal still drives the NPC);
  - any other item adds an entry only when `keyword_overlap(player_message, item text) > 0` (reuse `context_builder_helpers`),
    so NPCs do not hint all the time;
  - an item with no `topic` adds no entry.
- Entries are deduplicated by topic and serialized as a top-level `withheld` list. No entry: no `withheld` key at all.
RED anchor: the new test file fails at import today.
Validation: `pytest tests/unit/retrieval tests/unit/engines/test_system_state_context.py tests/unit/engines -q -k "withhold or system_state or context"`;
`make check-fast`.
Done when: tests show, for each of the six item kinds, that a stranger's context holds no hidden text; that a FRIENDLY player gets the
`share_at: FRIENDLY` memory and no entry; that a matching line adds the entry and a weather line does not; that a hidden goal's
topic is always there; `make check-fast` is green.
LOC: about +120 non-test.

- [ ] **T48.3** The prompt turns `withheld` into a hint, and Mira's secret is seeded
Pre-approved: public-interface · owner 2026-12-08 · DEC-411
Files: `src/npc_engine/prompts/dialogue/system_v1.yaml`; `src/npc_engine/engines/dialogue/llm_config.yaml` (prompt version);
`demo_game/seeds/seed_world_data.py`; `tests/unit/evals/test_run_config_hashing.py`; a new
`tests/integration/test_withheld_integration.py`.
Deps: T48.2
Spec: plan section 1 and "What a good reply is".
- One prompt rule: a `withheld` entry means the NPC knows more about that topic and will not say it at this standing; it hints at
  the reason in its own voice and never states the hidden fact. With no `withheld`, it never hints at a secret. Raise the version.
- **Seed.** Mira's deserter secret and her memory "I hid him in the cellar for a week" (ISSUE-510) get `share_at: "FRIENDLY"` and
  `topic: "a guest she once sheltered"`. Grep the seed for any other secret whose content a memory, belief or goal repeats; give
  those the same treatment and list them in the commit body.
- **Integration test** (default test Neo4j, as the other integration tests): seed, build Mira's context for a new player who asks
  about the cellar, and assert the memory text is absent and a `withheld` entry with that topic is present; at ALLIED, the reverse.
RED anchor: `git grep -n "withheld" -- src/npc_engine/prompts` prints nothing today.
Validation: the grep; `pytest tests/unit/evals/test_run_config_hashing.py tests/unit/conformance -q`;
`pytest tests/integration/test_withheld_integration.py -q` (a skip is a failure); `make check-fast`.
Done when: both integration assertions pass, the prompt version is raised, `make check-fast` is green, and ISSUE-510 is marked fixed
and archived.
LOC: about +30 non-test.

- [ ] **T48.4** The dialogue context format is frozen
Files: a new `contracts/dialogue_context_v1.schema.json`; a new `scripts/gates/check_context_format.py`; `Makefile`
(`check-context-format`, added to `check-fast`); `src/npc_engine/engines/dialogue/llm_config.yaml` (a `context_format` key);
a new `tests/unit/conformance/test_context_format_frozen.py`; `llm_lab/training/examples.py` and `llm_lab/training/__main__.py`
(the format check).
Deps: T48.3, T48.5
Spec: plan section 5 step 1. A training set is only valid for the context shape it was written against.
- The schema lists every top-level key of the serialized dialogue context, each item kind's fields, and which are optional
  (`withheld` is). Write it from `context_serializer.py` and `context_slots.py`, not by sampling output.
- The test builds a context from fixtures covering every slot and validates it; a key the schema does not name fails.
- `llm_config.yaml` gets `context_format: dialogue_context_v1`. Changing the schema needs a new file and a new value, never an edit:
  the gate fails if the committed v1 file differs from its recorded hash.
- Every training file records the `context_format` it was written against; `validate` fails a file whose value differs from
  `llm_config.yaml`, so a format change shows which examples went stale.
RED anchor: the new test file fails at import today.
Validation: `pytest tests/unit/conformance/test_context_format_frozen.py -q`; `make check-context-format`; `make check-fast`.
Done when: the schema and test are committed, an added key in a fixture makes the test fail (shown in a test), and `make check-fast`
is green.
LOC: about +60 non-test.

- [ ] **T48.5** Every training example records its split and source
Files: `llm_lab/training/examples.py`; `llm_lab/training/matrix.py`; `llm_lab/training/__main__.py`;
`llm_lab/training/dialogue_matrix.yaml`; `llm_lab/training/dialogue_ladders.yaml`; `llm_lab/training/dialogue_pilot.yaml`;
tests under `tests/unit/llm_lab/training/`.
Deps: none
Spec: plan sections 2 to 4, DEC-411.
- A matrix group is one line group (a player line and its rewordings). Each group gains `split` (`train`, `validation` or
  `test`) and `source` (`opus`, `owner`, `play_session` or `knudge`); `Example` carries both, and `matrix.py` copies them to
  every variant. The pilot file sets them per example.
- `Literal` types, required, no defaults: a missing value fails validation.
- Set `split: train` and `source: opus` on every existing group and pilot example.
- `python -m llm_lab.training validate FILE...` loads each file, runs `find_problems`, and prints one line per problem; exit 1
  when there is any. The PDF command keeps working.
RED anchor: a test that loads a group without `split` passes today and must fail.
Validation: `pytest tests/unit/llm_lab -q`; `python -m llm_lab.training validate llm_lab/training/dialogue_matrix.yaml
llm_lab/training/dialogue_ladders.yaml llm_lab/training/dialogue_pilot.yaml`.
Done when: the three files validate, a test per field fails an example that lacks it, and the command's output is in the commit body.
LOC: about +40 non-test.

- [ ] **T48.6** The split is assigned before writing, and checked
Files: a new `llm_lab/training/splits.yaml`; `llm_lab/training/__main__.py`; a new `llm_lab/training/split_check.py`; tests under
`tests/unit/llm_lab/training/`.
Deps: T48.5
Spec: plan section 3.
- `splits.yaml` assigns every world in `llm_lab/training/worlds.yaml` and every line group (matrix group id) to exactly one split. Train: Greywick,
  Karrow, Thornmere. Validation and test worlds are named but empty until written. The demo world is listed as `never_train`.
- `python -m llm_lab.training check-split FILE...` fails when an example's world or line group sits in another split than
  `splits.yaml` says, when a line group spans two splits, or when an example uses the demo world.
RED anchor: the new test file fails at import today.
Validation: `pytest tests/unit/llm_lab -q`; `python -m llm_lab.training check-split llm_lab/training/dialogue_matrix.yaml llm_lab/training/dialogue_ladders.yaml`.
Done when: a test covers each failure, and both files pass.
LOC: about +50 non-test.

### Phase T49

*A judge we can trust, and one score per model (DEC-413, LLM_TRAINING_PLAN section 6). No GPU training. T49.1 to T49.3
touch only `llm_lab/` and may run beside T48.*

- [ ] **T49.1** Agreement maths lives in `llm_lab/`
Files: a new `llm_lab/agreement.py`; `llm_lab/judge_report.py`; a new `tests/unit/llm_lab/test_agreement.py`;
`tests/unit/llm_lab/test_judge_report.py`.
Deps: none
Spec: `llm_lab/judge_report.py` puts `evals/` on `sys.path` to import `cohens_kappa` and `kappa_interval` from
`evals/calibration.py`. T49.4b deletes the old judge machinery, so the lab must own its maths. Copy the two functions and
`BOOTSTRAP_RESAMPLES`/`BOOTSTRAP_SEED` into `agreement.py` unchanged; `judge_report.py` imports them from there and no
longer touches `sys.path` or `calibration_records`. Do not edit `evals/`.
RED anchor: `git grep -n "sys.path" -- llm_lab/judge_report.py` prints a line today and must print nothing.
Validation: the grep; `pytest tests/unit/llm_lab -q`; `make check-fast`.
Done when: the grep is empty, a test shows `cohens_kappa` gives the same value as `evals/calibration.py` on three fixed
label lists (perfect, chance, inverted), and `make check-fast` is green.
LOC: about +10 non-test.

- [ ] **T49.2** The judge answers the seven questions, after proving it is not broken
Files: `llm_lab/judge.py`; `llm_lab/judge_commands.py`; `llm_lab/__main__.py`; a new `llm_lab/prompts/judge_v2.yaml`;
`tests/unit/llm_lab/test_judge.py`; `tests/unit/llm_lab/test_judge_commands.py`.
Deps: none
Spec: the seven questions are in `llm_lab/prompts/questions_draft.yaml` (renamed `questions_v1.yaml` when the owner
freezes them; read the path from one constant, `QUESTIONS`, in `llm_lab/label_batch.py`).
- `judge_v2.yaml` is `judge_v1.yaml` with the facts block always on: each question is asked with the NPC's facts, the
  player's line and the reply. The verdict for a question is a fail when the answer equals its `fail_answer`.
- `python -m llm_lab judge MODEL --questions` first runs every `checks` entry of the questions file. One wrong check
  stops the run with exit 2 and names the check: a broken or inverted judge never labels anything.
- Then it asks the seven questions for every reply, and stores one verdict row per reply and question in
  `llm_lab/runs/verdicts.jsonl` (existing store; the key gains the question id). A reply passes only when all seven pass.
- Options stay as today: temperature 0, fixed seed, thinking off, `num_predict` 300.
RED anchor: a new test that runs the check step with a fake client answering every question inverted passes today
(no check step) and must exit 2.
Validation: `pytest tests/unit/llm_lab/test_judge.py tests/unit/llm_lab/test_judge_commands.py -q`; `make check-fast`.
Done when: tests show an inverted fake judge stops at the checks, a correct fake judge stores seven rows per reply, and a
reply with one failing question is a fail; `make check-fast` is green.
LOC: about +80 non-test.

- [ ] **T49.3** A judge is certified per question, by a fixed rule
Files: `llm_lab/judge_report.py`; `llm_lab/__main__.py`; a new `llm_lab/certification.py`; a new
`tests/unit/llm_lab/test_certification.py`.
Deps: T49.1, T49.2
Spec: `python -m llm_lab certify MODEL` compares the judge's verdicts with the human labels that name `failed`
questions (batch 3 on).
- Per question: Cohen's kappa between "human listed this question in `failed`" and "judge failed this question", with its
  bootstrap interval. Also the whole-reply kappa (pass/fail).
- **The rule:** a question is certified when it has at least 40 labelled replies, at least 8 of them failing it, and a
  kappa of 0.60 or more. The judge is certified when the whole-reply kappa is 0.60 or more and every question is either
  certified or listed as `code_only` (scored by code or not scored).
- Writes `llm_lab/runs/certification.json`: model, model digest, sha256 of the questions file, label count, every kappa,
  and the verdict. Any change to the questions file or the model digest makes the certificate stale.
- `certified_judge() -> Certificate` raises `JudgeNotCertified` when the file is missing or stale. T49.5 calls it.
RED anchor: the new test file fails at import today.
Validation: `pytest tests/unit/llm_lab/test_certification.py tests/unit/llm_lab/test_judge_report.py -q`; `make check-fast`.
Done when: tests cover a certified judge, one question below 0.60, too few failing labels, and a stale certificate after
the questions file changes; `make check-fast` is green.
LOC: about +90 non-test.

- [ ] **T49.4a** Census of the old judge machinery
Files: a new `planning/evidence/T49.4a_judging_census.txt`.
Deps: T49.1
Spec: owner decision 2026-12-08: one judge path, in `llm_lab/` (rule 7). List every file in `evals/judging/`, every
module, test, script and `Makefile` target that imports or calls it (`git grep -n "judging" -- . ':!planning'`), and for
each line say `delete` or `keep-and-edit` with the reason. A line under `src/` or `e2e/` is `halt`: the engine must not
depend on it.
RED anchor: `git ls-files planning/evidence/T49.4a_judging_census.txt` prints nothing today and must print the path.
Validation: the file exists and every hit of the grep appears in it.
Done when: the census is committed.
LOC: 0 non-test.

- [ ] **T49.4b** Delete `evals/judging/`
Pre-approved: file-deletion · owner 2026-12-08
Files: `evals/judging/`; and exactly the paths T49.4a lists.
Deps: T49.4a
Spec: delete or edit what the census says. If the census has any `halt` line, halt `blocked-prerequisite T49.4b <line>`
and change nothing. Update the baselines the deletion resolves in the same commit (README item 5).
RED anchor: `git ls-files evals/judging` prints files today and must print nothing.
Validation: the grep; `make check-fast`; `make test`.
Done when: `evals/judging` is gone, nothing imports it, `make check-fast` and `make test` are green.
LOC: about −1,500 non-test (exact figure in the census).

- [ ] **T49.5** One command scores a model on a split
Files: a new `llm_lab/bench/__init__.py`; a new `llm_lab/bench/__main__.py`; a new `llm_lab/bench/run.py`; a new
`llm_lab/bench/summary.py`; a new `llm_lab/runs/bench/.gitkeep`; tests under a new `tests/unit/llm_lab/bench/`.
Deps: T49.3, T48.6
Spec: `python -m llm_lab.bench MODEL --split validation|test --prompt long|short`.
- Loads every example whose `split` matches from the files listed in `llm_lab/training/splits.yaml`, turns each into a
  scene with `to_scene`, plays it with `llm_lab.replay.play` under the GPU lock, then runs the code checks
  (`llm_lab/training/checks.py`) and the certified judge (`certified_judge()`; no certificate, exit 2).
- A scene passes when the JSON is usable, the code checks pass and all seven questions pass.
- Writes `llm_lab/runs/bench/<model>_<split>_<prompt>.jsonl` (one row per scene) and a `.md` beside it: pass rate with a
  95% Wilson interval, fail rate per question, unusable JSON, over three sentences, typical and slow latency, memory.
  It continues where it stopped, like `replay`.
- **Locked test.** `--split test` also needs `--locked`, and appends `model, digest, prompt, date, sha` to
  `llm_lab/runs/test_log.csv`. It refuses a model digest that already has a row: the test set scores each finished model once.
RED anchor: the new tests fail at import today.
Validation: `pytest tests/unit/llm_lab/bench -q`; `make check-fast`.
Done when: tests with a fake Ollama and a fake certificate show the pass rule, the interval, the resume, the refusal
without `--locked`, and the refusal of a second test run of one digest; `make check-fast` is green.
LOC: about +170 non-test.

- [ ] **T49.6** Each ladder is scored on flips and holds
Files: a new `llm_lab/bench/ladders.py`; `llm_lab/bench/summary.py`; a new `tests/unit/llm_lab/bench/test_ladders.py`.
Deps: T49.5, T50.2
Spec: a ladder is the examples sharing one player line in `dialogue_ladders.yaml` (and later ladder files), in file order.
For each neighbouring pair of rungs: when the gold `decision` differs, the model's `decision` must differ too (a **flip**);
when it is the same, the model's must be the same (a **hold**). Score per ladder and per rule tested (`tests` field):
correct flips / flips and correct holds / holds. The bench summary gains a table with both, per rule, and the 5 worst ladders.
No judge needed: `decision` is in the JSON.
RED anchor: the new test file fails at import today.
Validation: `pytest tests/unit/llm_lab/bench -q`; `make check-fast`.
Done when: a test with a three-rung fixture ladder gets flip 1/1, hold 0/1 for a model that never changes its decision, and
1/1, 1/1 for one that copies the gold; `make check-fast` is green.
LOC: about +60 non-test.

### Phase T50

*Training data in the shape the game uses (LLM_TRAINING_PLAN sections 2, 5). No GPU.*

- [ ] **T50.1** The engine has a short prompt for a trained model
Pre-approved: public-interface · owner 2026-12-08
Files: a new `src/npc_engine/prompts/dialogue/system_short_v1.yaml`; `src/npc_engine/engines/dialogue/prompt_builder.py`;
`src/npc_engine/engines/dialogue/llm_config.yaml` (`prompt.variant`); `tests/unit/engines/test_prompt_builder.py`;
`tests/unit/evals/test_run_config_hashing.py`.
Deps: T48.4
Spec: plan section 5 step 2. `system_short_v1.yaml` holds one paragraph: who the model plays, that every fact comes from the
context, and that it answers in the JSON the engine asks for. No rules list. `llm_config.yaml` gets
`prompt.variant: long` (today's prompt, the default) or `short`. `build_system_prompt` picks the file from the variant;
the content-rating lines apply to both. Changing the default is owner work (O22).
RED anchor: a new test that builds the system prompt with `variant="short"` fails today.
Validation: `pytest tests/unit/engines/test_prompt_builder.py tests/unit/evals/test_run_config_hashing.py -q`; `make check-fast`.
Done when: tests show the short prompt is under 120 tokens by the engine's counter, the long one is unchanged byte for byte,
and an unknown variant fails at config load; `make check-fast` is green.
LOC: about +25 non-test.

- [ ] **T50.2** The reply states its decision first
Pre-approved: public-interface · owner 2026-12-08
Files: `src/npc_engine/engines/dialogue/dialogue_models.py`; `src/npc_engine/engines/dialogue/response_parser.py`;
`src/npc_engine/prompts/dialogue/system_v1.yaml`; `src/npc_engine/prompts/dialogue/system_short_v1.yaml`;
`src/npc_engine/engines/dialogue/llm_config.yaml` (prompt version); `llm_lab/training/examples.py`;
`llm_lab/training/dialogue_matrix.yaml`; `llm_lab/training/dialogue_ladders.yaml`; `llm_lab/training/dialogue_pilot.yaml`;
`tests/unit/engines/test_response_parser.py`; `tests/unit/evals/test_run_config_hashing.py`; tests under
`tests/unit/llm_lab/training/`.
Deps: T50.1, T48.5
Spec: the model's JSON gains `decision`, first key, one of `share`, `hint`, `refuse`, `unknown`, `chat`
(`Literal`). It is an LLM-output field only: the parser reads it, logs it, and does not put it on the API response, so the
public contract and Unity do not change. A reply without it is still accepted (the current model), logged as `none`.
Every example's gold output gets the field; the bad replies keep theirs blank. Set it by the rule: tells a fact the
question asks → `share`; withholds with a reason → `hint` when a `withheld` topic matches, else `refuse`; says it does
not know → `unknown`; small talk with no fact asked → `chat`. `validate` fails a gold output without it.
RED anchor: a parser test with `"decision": "hint"` fails today (unknown key).
Validation: `pytest tests/unit/engines/test_response_parser.py tests/unit/llm_lab tests/unit/evals/test_run_config_hashing.py -q`;
`python -m llm_lab.training validate llm_lab/training/*.yaml`; `make check-fast`.
Done when: the three files validate, `git diff contracts/` is empty, and `make check-fast` is green.
LOC: about +20 non-test.

- [ ] **T50.3** A training example renders through the engine's own prompt code
Files: `llm_lab/training/examples.py` (`to_scene`); a new `llm_lab/training/render.py`; a new
`tests/unit/llm_lab/training/test_render.py`.
Deps: T50.1, T48.4
Spec: training must use exactly the prompt the game sends (plan section 5). `render(example, worlds, variant) ->
list[ChatMessage]` returns `system` from `build_system_prompt` with that variant, `user` from `build_dialogue_prompt`
with the example's context serialized as the engine does, and `assistant` as the gold JSON with keys in the engine's
order. `to_scene` uses `render`, so bench, labels and training share one path (rule 7). The context is validated against
`contracts/dialogue_context_v1.schema.json`; an example that does not fit fails with its id.
RED anchor: the new test file fails at import today.
Validation: `pytest tests/unit/llm_lab -q`; `make check-fast`.
Done when: a test shows that for one captured engine prompt in `llm_lab/captures/` with a matching fixture example,
`render` gives the same system and user text byte for byte; every example in the three files renders; `make check-fast` is green.
LOC: about +60 non-test.

- [ ] **T50.4** The gold filter: code and judge check every written reply
Files: `llm_lab/training/__main__.py`; a new `llm_lab/training/gold_filter.py`; a new
`tests/unit/llm_lab/training/test_gold_filter.py`.
Deps: T50.3, T49.3
Spec: distillation step 2. `python -m llm_lab.training filter FILE...` runs the code checks and the certified judge on
every gold output. A failing gold output is moved into that example's bad replies with `flaw: judge_<question>` or
`flaw: code_<check>`, and the example is marked `gold: missing` until a session rewrites it. The command writes the files
in place and prints counts per question. The judge sees the full facts; the student never sees this step.
RED anchor: the new test file fails at import today.
Validation: `pytest tests/unit/llm_lab/training -q`; `make check-fast`.
Done when: tests with a fake judge show a failing gold reply moved to the bad replies with its flaw, a passing one kept, and
an example marked `gold: missing` failing `validate`; `make check-fast` is green.
LOC: about +70 non-test.

- [ ] **T50.5** Export the SFT set
Files: `llm_lab/training/__main__.py`; a new `llm_lab/training/export.py`; `.gitignore` (`llm_lab/datasets/*/*.jsonl`);
a new `tests/unit/llm_lab/training/test_export.py`.
Deps: T50.4
Spec: `python -m llm_lab.training export-sft NAME --split train --variant short` writes
`llm_lab/datasets/NAME/sft.jsonl` (one `{"messages": [...]}` per example, from `render`) and `validation.jsonl` (the
validation split, same shape). It refuses to write when `validate`, `check-split` or the format check fails, or an
example is `gold: missing`. It drops examples longer than 4,096 tokens (base tokenizer counted by the engine's counter) and
prints how many. `manifest.json` (committed) records the source files' sha256, counts per split and source, the
`context_format`, the prompt version and variant. `--sources opus,owner` keeps only those sources (plan section 4).
RED anchor: the new test file fails at import today.
Validation: `pytest tests/unit/llm_lab/training -q`; `make check-fast`.
Done when: tests show the refusals, the source filter, and a manifest that changes when one example changes; `make check-fast` is green.
LOC: about +80 non-test.

- [ ] **T50.6** Export preference pairs, the student's own failures first
Files: `llm_lab/training/export.py`; `llm_lab/training/__main__.py`; `tests/unit/llm_lab/training/test_export.py`.
Deps: T50.5, T49.5
Spec: `python -m llm_lab.training export-pairs NAME --bench FILE...` writes `llm_lab/datasets/NAME/pairs.jsonl`, rows
`{"prompt", "chosen", "rejected", "origin"}`. `chosen` is always the example's gold output. `rejected` comes from:
1. `student`: the bench rows (T49.5) of a train-split example that failed, the model's own reply;
2. `written`: the example's bad replies (near misses, borrowed rungs, judge rejects from T50.4).
Every `student` pair is kept; `written` pairs fill up to as many as the `student` ones, at most one per example, near misses
first. Bench rows from validation or test are refused. The manifest gains the counts per origin.
RED anchor: a test asking for pairs fails today (no command).
Validation: `pytest tests/unit/llm_lab/training -q`; `make check-fast`.
Done when: tests show the 1:1 cap, the refusal of a validation bench file, and that `chosen` is never a bad reply; `make check-fast` is green.
LOC: about +50 non-test.

### Phase T51

*Train, compress and load into Ollama, inside one Docker image (12 GB VRAM). The loop builds and smoke-tests; real runs
are owner rows O19 to O22.*

- [ ] **T51.1** A training image with fixed settings
Files: a new `llm_lab/train/Dockerfile`; a new `llm_lab/train/compose.yml`; a new `llm_lab/train/config.yaml`;
a new `llm_lab/train/settings.py`; a new `llm_lab/train/README.md`; a new `tests/unit/llm_lab/train/test_settings.py`.
Deps: none
Spec: the image is `FROM unsloth/unsloth` at a pinned digest (write the digest you pull in the Dockerfile), and adds
nothing else; `pyproject.toml` gains nothing. `compose.yml` runs one service with the NVIDIA GPU, mounts the repo at
`/work` and the Hugging Face cache at a named volume `npc-train-hf` (never removed by `docker system prune` without
`--volumes`). `config.yaml` holds every number, so no run decides any:
- base `Qwen/Qwen2.5-0.5B-Instruct` (smoke only; O19 sets the real one), 4-bit load, `max_seq_length` 4096;
- LoRA r 16, alpha 16, dropout 0, all attention and MLP projections, gradient checkpointing `unsloth`;
- SFT: lr 2e-4, cosine, warmup 5%, batch 2, gradient accumulation 8, at most 3 epochs, loss on the assistant turn only,
  validation loss every 25 steps, keep the best, stop after 3 evaluations without improvement;
- DPO: from the SFT adapter, beta 0.1, `rpo_alpha` 1.0 (keeps the gold likely), lr 5e-6, 1 epoch;
- export: quantization `q4_k_m`, Ollama options temperature 0.15, `num_predict` 250, as `llm_config.yaml`.
`settings.py` loads it into Pydantic models (no torch import), so the loop's tests run without a GPU.
RED anchor: the new test file fails at import today.
Validation: `pytest tests/unit/llm_lab/train -q`; `docker compose -f llm_lab/train/compose.yml config`; `make check-fast`.
Done when: a test loads the config and rejects a negative lr and an unknown key; the compose file validates; `make check-fast` is green.
LOC: about +50 non-test.

- [ ] **T51.2** SFT and DPO scripts
Files: a new `llm_lab/train/sft.py`; a new `llm_lab/train/dpo.py`; a new `llm_lab/train/run_dir.py`; `.gitignore`
(`llm_lab/models/`); a new `tests/unit/llm_lab/train/test_run_dir.py`.
Deps: T51.1, T50.6
Spec: run inside the image as `python -m llm_lab.train.sft DATASET RUN` and `python -m llm_lab.train.dpo DATASET RUN
--from SFT_RUN`. They use Unsloth's `FastLanguageModel` and TRL's `SFTTrainer`/`DPOTrainer` with the settings of T51.1,
and nothing else. Each run writes `llm_lab/models/RUN/` (adapter, `metrics.jsonl` with train and validation loss) and a
committed `llm_lab/runs/train/RUN.json`: dataset manifest sha, config sha, base, steps, best validation loss, image digest.
A run directory that exists is refused. `run_dir.py` (the record, no torch) is unit-tested; torch imports stay inside
`main()`.
RED anchor: the new test file fails at import today.
Validation: `pytest tests/unit/llm_lab/train -q`; `make check-fast`.
Done when: tests show the record's fields and the refusal of an existing run; `make check-fast` is green.
LOC: about +140 non-test.

- [ ] **T51.3** Export a run to Ollama, and check it loads right
Files: a new `llm_lab/train/export_ollama.py`; a new `llm_lab/train/modelfile.py`; a new
`tests/unit/llm_lab/train/test_modelfile.py`.
Deps: T51.2
Spec: `python -m llm_lab.train.export_ollama RUN` (in the image) merges the adapter and writes
`llm_lab/models/RUN/model-q4_k_m.gguf` with Unsloth's `save_pretrained_gguf`. Then, on the host,
`python -m llm_lab.train.modelfile RUN` writes `llm_lab/models/RUN/Modelfile` from Unsloth's generated one, sets the
options of T51.1, and runs `ollama create npc-RUN -f ...`. A wrong chat template is the usual failure, so it then plays 10
validation scenes and exits 1 unless all 10 give usable JSON with a `decision`. The run record gains the GGUF sha256 and
size. The bench scores this file, never the training weights (plan section 5 step 7).
RED anchor: the new test file fails at import today.
Validation: `pytest tests/unit/llm_lab/train -q`; `make check-fast`.
Done when: tests show the Modelfile keeps the template, sets the options, and that 9 of 10 usable replies is exit 1; `make check-fast` is green.
LOC: about +80 non-test.

- [ ] **T51.4** Live smoke: train, export and bench a tiny model end to end
Files: a new `planning/evidence/T51.4_train_smoke.txt`; fixes inside `llm_lab/train/` only.
Deps: T51.3
Spec: exclusive, holds the GPU lock (`scripts/gpu_run.sh`). With the smoke base of T51.1 and `--max-steps 20`: export the
SFT set from the current train files, run SFT, export pairs from a 10-scene bench of the result, run DPO for 10 steps,
export to Ollama, bench 10 validation scenes with `--prompt short`. Remove the `npc-smoke-*` Ollama model afterwards.
A failure outside `llm_lab/train/` halts `blocked-prerequisite live-check T51.4 <cause>`.
RED anchor: `git ls-files planning/evidence/T51.4_train_smoke.txt` prints nothing today and must print the path.
Validation: the commands above; write each with its exit code, the peak GPU memory and the bench summary line in the evidence file.
Done when: the evidence file shows every step exit 0 and peak GPU memory under 11 GB.
LOC: 0 non-test.

- [ ] **T51.5** One command trains overnight
Files: a new `llm_lab/train/night.py`; `llm_lab/train/README.md`; a new `tests/unit/llm_lab/train/test_night.py`.
Deps: T51.4
Spec: the owner starts a run with one command and reads the result in the morning:
`python -m llm_lab.train.night DATASET RUN [--dpo-from-bench FILE]`. On the host it waits for the shared GPU lock (it
shares the GPU with the Unity loop; Ollama models are unloaded first), then runs in order: `export-sft` (and
`export-pairs` when `--dpo-from-bench` is given), SFT in the image, DPO when pairs exist, the Ollama export, and the
validation bench with `--prompt short`. Each step's command, exit code and duration go to
`llm_lab/runs/train/RUN_night.log`; the first failing step stops the run and releases the lock. The last line of the log
is the bench summary line or `FAILED <step>`.
RED anchor: the new test file fails at import today.
Validation: `pytest tests/unit/llm_lab/train -q`; `make check-fast`.
Done when: tests with fake steps show the order, the stop at the first failure with the lock released, and that DPO is
skipped without `--dpo-from-bench`; `make check-fast` is green.
LOC: about +70 non-test.

<!-- LOOP:QUEUE end -->

---

## Owner work (outside the fence; the loop never reaches it)

Each item names the date it is due and what it unblocks.

| # | Work | Due | Unblocks |
|---|---|---|---|
| O1 | **Before night 1:** know that the driver starts Neo4j and exports `NEO4J_URI=bolt://localhost:7687` (`loop_compat.sh:170`). `make check`'s integration tests then write to that default-stack Neo4j, as on every earlier night. Keep nothing there you need, or snapshot it first (`make demo-snapshot`). | before night 1 | a safe night 1 |
| O2 | ~~**Night 1:** `bash scripts/expand_loop.sh --max-phases 1` (phase T21 only). In the morning, read `git log loop-night-<date>` and the report.~~ **Done:** night 1 ran 2026-10-21. | night 1 | T21.4 live from night 2 |
| O3 | **Each morning:** review the night's commits on `auto/roadmap-night`. `main` moves only at a release (DEC-389). `audit-2026-11` was deleted on 2026-12-08; start the next loop branch from `main`. If preflight refuses because of an `UNVERIFIED` tick, read it, then restart with `--ack`. | daily | the next night |
| O4 | **T17.1 detailing:** done by the roadmap builder on 2026-10-21 (DEC-322). Review the spec. | 2026-10-27 | — |
| O5 | **DemoGame repo:** repoint `Scripts/check_contract_sync.py` at this repo's `contracts/openapi_v1.json`, and drop the hand copy (DEC-298, DEC-324). | within 7 days of T26.2 | the Unreal contract pillar |
| O6 | **Judged layer review:** T30.2 deletes the calibration machinery; T31.4 rebuilds the ground-truth layer from `evals/calibration/labels_v1.jsonl` (DEC-336). Review the kappa numbers that `make check-judge-agreement` outputs. Verify judges are not running on the Opus model. | within 14 days of T31.4 | T18.1 (if kappa is acceptable) |
| O7 | **T18.1 relabel and freeze, T18.2 re-baseline and sign-off:** write these as a follow-up roadmap once O6 lands. They accept or reject real kappa numbers; affirms (0.530) would be RESTRICTED and commits (0.308) HIDDEN (`docs/SCORER_TRUST_POLICY.md:22-24`). Closed ISSUE-246 (archived 2026-12-07) has background for this. | after O6 | T20.2 |
| O8 | ~~**T19.1 tie-break:** decide what wins when Rule 16 (standing) and Rule 2 (reputation) disagree (ISSUE-327). This is a product-behaviour call.~~ **Done:** decided 2026-11-16: DEC-358 (T19.5 implements it). | before T18.2 | the prompt revision's last part |
| O9 | **T20.2:** re-baseline the judged evals against the new prompt and publish the delta. | after O7 | — |
| O10 | ~~**Rename `project-harness/` → `planning/`** (DEC-329). Do while the loop is stopped. Edit `scripts/expand_loop.sh` and `scripts/loop.config.sh` (frozen paths — DEC-316) to reference `planning/` instead. Update every other reference (`Makefile`, CI, `CLAUDE.md`).~~ **Done:** 2026-11-17, commit `8b0ae565` (DEC-329). | after T30.6 | layout legibility goal |
| O11 | **CI: use `uv sync --frozen`** (DEC-345). After T33.3 commits `uv.lock`, update the CI workflow to run `uv sync --frozen` instead of `pip install`. Install uv with `astral-sh/setup-uv` and its cache enabled (D13-006), and rename the `make check` step "Full gate (`make check`)" with no target count (D06-013; DEC-368). | after T33.3 | reproducible CI |
| O12 | **CI: add `contracts/openapi.json` drift check** (DEC-338). After T32.4 commits the initial `openapi.json`, add a CI step that regenerates and fails if the committed file differs. | after T32.4 | studio onboarding guarantee |
| O13 | **Dashboard route audit** (DEC-348). After T30.4 (unused route deletion), confirm that no route needed by `server_ui/` was accidentally deleted. If yes, add a dashboard-only route to the admin port per DEC-330. | after T30.4 | dashboard completeness |
| O14 | ~~**Calibration data artefacts** (DEC-336, D08-004). `evals/calibration/` is frozen (DEC-316), so T30.2a-c delete only the `evals/*.py` machinery. Delete by hand, with the loop stopped: `raw_labels.jsonl`, `raw_labels_negadv.jsonl`, `label_order_*`, `stratified_batches_negadv/`, `case_strata.yaml`, and any label prompt no surviving target reads. Keep `labels_v1.jsonl`. Also confirm T31.4a's `evals/ground_truth/` location.~~ **Done:** 2026-11-26. Deleted the raw/negadv labels, `label_order_*`, `stratified_batches_negadv/`, `case_strata.yaml` and `p04_grounded_responses.json`; kept `labels_v1.jsonl` and, by owner choice, `LABEL_PROMPT.md` / `OPUS_LABEL_PROMPT.md` as history. `evals/ground_truth/` confirmed (246+111+267 = 624, the in-scope part of labels_v1). | after T30.2c | the judged-layer rebuild being the only copy |
| O15 | **LLM lab prompt capture:** in a checkout with `llm_lab/capture/` and Docker running, run `python -m llm_lab.capture --smoke` (3 cases), then `python -m llm_lab.capture`. It starts its own stack (project `npcsystem-lab`, ports 8002/8092), records the prompt of every eval case into `llm_lab/captures/<sha>.json`, and removes the stack. It uses no GPU and does not touch the dev or eval stack. Commit the file. Repeat after T44, which changes the dialogue prompt. Not a loop task: `llm_lab/` is not on the loop's branch. | when the smoke run passes; again after T44 | LLM lab model comparison |
| O16 | **Small NPC model and engine-kept secrets:** follow `planning/LLM_TRAINING_PLAN.md` (DEC-410, ISSUE-510). Fields approved 2026-12-08 (DEC-411); the loop builds them in T48. Owner next: review the 40 ladders in `llm_lab/training/dialogue_ladders.yaml`. | after the v1 release | a 4 GB dialogue model |
| O17 | **Certify the judge** (the labelling work): batches 1 and 2, freeze the questions as `questions_v1.yaml`, about 200 labels, then `python -m llm_lab certify gemma4:31b`. | after T49.3 | T50.4, T49.5 |
| O18 | **Write and freeze the validation and test sets** in a session: Opus writes them in their own worlds, `filter` (T50.4), owner samples 20 of each. Test first. | after T50.4 | O19 |
| O19 | **Baselines:** bench `qwen3.5:4b`, `granite4.2:3b`, `ministral-3:3b` with the long and short prompts on validation. The base is the highest validation pass rate with the short prompt after O20's 100-example run; ties go to the smaller memory. Set `base` in `config.yaml`. | after O18 | O20 |
| O20 | **SFT runs** on 100, 300, then 1,000 train examples (written in sessions). Stop growing when validation pass rate gains less than 3 points. | after O19 | O21 |
| O21 | **On-policy DPO:** bench the best SFT model on the train split, `export-pairs`, DPO, bench validation. Keep DPO only if pass rate rises and the `refuse`+`hint` share does not grow by more than 5 points. Then the locked test, once. | after O20 | O22 |
| O22 | **Ship:** switch `llm_config.yaml` to the trained model with `prompt.variant: short`, run the demo-world check, then delete the long prompt (rule 7), then tag `engine-v2.0.0`. | after O21 | 4 GB dialogue model |

### Waiting on owner (audit-2026-11)

All 42 D-nnn entries in `OWNER_DECISIONS_2026-11.md` have non-blank answers. No undecided items remain.
Items producing no task (covered above):
- **D-002** (rename `planning/`): assigned to O10 — requires editing frozen-path files while the loop is stopped.
- **D-011** (CI drift check): CI change assigned to O12.
- **D-013** (quest slot-fill LLM calls): owner explicitly rejected D11-004 (DEC-340); the LLM call stays.
- **D-018** (uv CI): CI change assigned to O11.
- **D-022** (per-case judge_prompt exemption): documentation only; DEC-349 is the authoritative exemption, no code change required.

**Backlog merge (S6b), answered 2026-11-26.** The 24 S6b waiting-on-owner findings are D-027 to D-042
(DEC-362 to DEC-368). Phase T41 holds their tasks; D-031, D-032 and D-041 are rejections, D-036 amends O11,
D-042 is ISSUE-403, and D07-b-001 was obsolete (T39.3 covers it).

### Parked

These are not scheduled. They are recorded so they are not rediscovered as new.
- **Rebuilding the political layer.** It is recoverable from git. Do it only if a studio needs it.
- **`SchedulerState` tick-id array growth** (ISSUE-335). It needs a retention policy. (`:TickLease` growth ends with
  T41.3, DEC-362.)
- **Memory consolidation asks for JSON through `generate`** rather than `generate_structured` (ISSUE-323).

### Not scheduled (theme T3, evaluator first run)

This is open, has no task, and is kept by DEC-304:
- ISSUE-281: no `SHELL` in the Makefile.

ISSUE-209 and ISSUE-297 are closed. ISSUE-265 is T43.4; ISSUE-349 and ISSUE-377 are T46.3.

Schedule it in the next roadmap, or fold it into a drain task that touches the same file.
