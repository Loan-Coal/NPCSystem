#!/usr/bin/env bash
# ==============================================================================
# scripts/loop_pool.sh — the parallel loop: worker pool, landing, slow gate (DEC-372).
# ==============================================================================
#
# Sourced by scripts/expand_loop.sh, after its own functions, and driven by run_pool.
# It reuses the driver's log / cursor / flag_for_human / run_one_task / owner_run_gate.
#
#   cursor --ready ──► start_worker (pool worktree w<k>, branch loop/<task>, background)
#                          │ the worker commits ONE task commit and prints a token
#                          ▼
#   reap_workers ──► LAND_QUEUE ──► land_next: loop_integrate.py (detached HEAD in the
#                                   -int worktree: cherry-pick + tick + issue ids)
#                                   ──► gate_t1 ──► git merge --ff-only (the loop branch)
#   every T2_EVERY landings, and at the end of the run (DEC-412): start_t2 (make check +
#   test-integration on a fixed sha, in the background; landings pause meanwhile).
#
# THE INVARIANT IS UNCHANGED: progress lives only as ticks on the loop branch, and each
# tick is inside its task's commit. Only a red slow gate is persisted (T2_RED_FILE, a stop
# sign, not progress). A killed run relaunches,
# lands any pool branch whose tip says `Loop-Status: TASK_COMPLETE`, and re-runs the rest.
#
# Exit codes of run_one_task inside a worker (see handle_task_result):
#   0 committed   2 halt the night   5 this task is blocked   7 usage limit (drain, wait, resume)

POOL_PARENT="${POOL_PARENT:-$(dirname "$REPO_ROOT")}"
POOL_NAME="$(basename "$REPO_ROOT")"
INT_WT="$POOL_PARENT/$POOL_NAME-int"
T2_RED_FILE="$LOOP_STATE_DIR/t2-red"    # read by preflight_t2_red (ISSUE-407)

TASK_RC_BLOCKED=5
TASK_RC_USAGE=7
LAND_RC_CONFLICT=3
LAND_RC_SCOPE=4

# --- pool state (memory only) ----------------------------------------------------------
declare -A SLOT_PID=() SLOT_TASK=() SLOT_BASE=() SLOT_STASH=() LAND_ATTEMPTS=() RETRY_SHA=() RETRY_WHY=()
RETRY_NOTE=""       # set per dispatch by seed_retry; the worker prompt carries it
LAND_QUEUE=()       # "task sha" entries, finished workers waiting to land
BLOCKED_IDS=""
BLOCKED_COUNT=0
DRY_DONE=""
HALT_NIGHT=0        # no new task starts; finished work still lands behind its gates
LAND_HALT=0         # the landing path itself broke: nothing lands, the queue is parked
FROZEN=0
USAGE_HIT=0
T2_PID=""
T2_SHA=""
T2_LOG=""
LANDINGS_SINCE_T2=0
LOOP_TIP=""
LAST_GREEN_T2=""

pool_path() { echo "$POOL_PARENT/$POOL_NAME-w$1"; }

guard_ignore_args() {
  # The loop's own worktrees move by design while a task runs, and so do the owner's named in
  # GUARD_IGNORE_NAMES (DEC-388). Any other worktree that moves halts the run.
  local name
  printf -- '--ignore %s --ignore %s --ignore %s-w' "$REPO_ROOT" "$INT_WT" "$POOL_PARENT/$POOL_NAME"
  for name in $GUARD_IGNORE_NAMES; do printf -- ' --ignore %s' "$POOL_PARENT/$name"; done
}

_csv_add() { if [ -n "$1" ]; then echo "$1,$2"; else echo "$2"; fi; }

running_count() { echo "${#SLOT_PID[@]}"; }

in_flight_ids() {
  # Running or waiting to land: their files are in use, and they must not start again.
  local ids="" k entry
  for k in "${!SLOT_TASK[@]}"; do ids="$(_csv_add "$ids" "${SLOT_TASK[$k]}")"; done
  for entry in "${LAND_QUEUE[@]}"; do ids="$(_csv_add "$ids" "${entry%% *}")"; done
  echo "$ids"
}

free_slot() {
  local k
  for ((k = 1; k <= WORKERS; k++)); do
    [ -z "${SLOT_PID[$k]:-}" ] && { echo "$k"; return 0; }
  done
  return 1
}

worker_env_path() { echo "$1/.venv/Scripts:$1/.venv/bin:$PATH"; }

# ======================================================================================
# provisioning
# ======================================================================================
pool_provision() {
  # Usage: pool_provision <worktree>. Creates the worktree and its own .venv once (several
  # minutes), and reinstalls only when pyproject.toml changed. Never links the primary .venv:
  # its editable install imports the PRIMARY checkout's src/.
  local wt="$1" py want
  if [ ! -e "$wt/.git" ]; then
    git worktree add -q --detach "$wt" HEAD || { log "pool: git worktree add $wt failed"; return 1; }
  fi
  [ -f "$wt/.env" ] || cp "$REPO_ROOT/.env" "$wt/.env"
  want="$(git hash-object "$REPO_ROOT/pyproject.toml")"
  [ "$(cat "$wt/.venv/.loop-pyproject" 2>/dev/null)" = "$want" ] && return 0
  log "pool: provisioning .venv in $wt (one-off, several minutes)"
  (
    cd "$wt" || exit 1
    [ -d .venv ] || "$POOL_BOOTSTRAP_PYTHON" -m venv .venv || exit 1
    py=".venv/Scripts/python.exe"; [ -x "$py" ] || py=".venv/bin/python"
    "$py" -m pip install -q -e ".[dev]" && "$py" -m pip install -q -r demo_game/requirements.txt
  ) >> "$SESSION_LOG" 2>&1 || { log "pool: venv provisioning failed in $wt"; return 1; }
  echo "$want" > "$wt/.venv/.loop-pyproject"
}

release_task_branch() {
  # Usage: release_task_branch <task>. Detaches whichever worktree has loop/<task> checked
  # out (a killed run leaves it there), so the branch can be re-created or deleted.
  local wt
  wt="$(git worktree list --porcelain \
        | awk -v b="branch refs/heads/loop/$1" '/^worktree /{w=substr($0,10)} $0==b{print w}')"
  [ -n "$wt" ] && git -C "$wt" checkout -q --detach 2>/dev/null
  return 0
}

pool_prepare() {
  # Usage: pool_prepare <worktree> <task> <base-sha>. A fresh task branch, a clean tree.
  release_task_branch "$2"
  git -C "$1" checkout -q -f -B "loop/$2" "$3" \
    && git -C "$1" clean -q -fdx -e .venv -e .env -e .mypy_cache -e .ruff_cache -e .pytest_cache
}

# ======================================================================================
# workers
# ======================================================================================
start_worker() {
  # Usage: start_worker <slot> <phase> <task> [<session> <base>]. Runs run_one_task in the
  # background, inside the slot's worktree, with no Neo4j in reach (integration tests skip) and
  # its own venv. With a session, the worktree is kept as it is and that session continues.
  local k="$1" phase="$2" task="$3" session="${4:-}" wt base rc
  base="${5:-$(git rev-parse HEAD)}"
  wt="$(pool_path "$k")"; RETRY_NOTE=""
  if [ "$DRY_RUN" = "1" ]; then
    wt="$REPO_ROOT"
  elif [ -z "$session" ]; then
    { pool_provision "$wt" && pool_prepare "$wt" "$task" "$base" && seed_retry "$wt" "$task"; } || return 1
  fi
  rm -f "$LOOP_STATE_DIR/w$k.rc" "$LOOP_STATE_DIR/resume-w$k"
  (
    cd "$wt" || exit 2
    unset NEO4J_URI NEO4J_USER NEO4J_PASSWORD ROADMAP_FILE
    export PATH="$(worker_env_path "$wt")" PYTEST_WORKERS="$WORKER_PYTEST_WORKERS"
    run_one_task "$phase" "$task" "-w$k" ${session:+"$session" "$base"}; rc=$?
    if [ "$rc" -eq "$TASK_RC_USAGE" ]; then
      stack=0; [ "$task" = "${GPU_TASK:-}" ] && stack=1
      echo "$phase $task $LAST_SESSION_ID $base $stack" > "$LOOP_STATE_DIR/resume-w$k"
    fi
    echo "$rc" > "$LOOP_STATE_DIR/w$k.rc"
  ) < /dev/null &
  SLOT_PID[$k]=$!
  SLOT_TASK[$k]="$task"
  SLOT_BASE[$k]="$base"; SLOT_STASH[$k]="$(git stash list | wc -l)"
  log "dispatched $task (phase $phase) to worker $k"
}

resume_interrupted() {
  # Continues every session a usage limit cut off (resume-w<k>), in the worktree it left. A
  # record that no longer fits is dropped, and the scheduler offers that task fresh. Returns 1
  # while an eval-stack task still waits for its turn: nothing else may start (it runs alone).
  local f k phase task session base stack wt
  [ "$DRY_RUN" = "1" ] && return 0
  for f in "$LOOP_STATE_DIR"/resume-w*; do
    [ -f "$f" ] || continue
    k="${f##*resume-w}"; wt="$(pool_path "$k")"
    read -r phase task session base stack < "$f"
    if [ "$k" -gt "$WORKERS" ] || [ -n "${SLOT_PID[$k]:-}" ] || ! grep -qF -- "- [ ] **$task**" "$ROADMAP_FILE" \
       || [ "$(git -C "$wt" symbolic-ref --short HEAD 2>/dev/null)" != "loop/$task" ] \
       || ! git -C "$wt" merge-base --is-ancestor "$base" HEAD 2>/dev/null; then
      log "cannot continue the interrupted session of $task; it starts fresh"; rm -f "$f"; continue
    fi
    if [ "$stack" = "1" ]; then
      # As in dispatch_ready: no slow gate beside it, and the shared GPU in hand.
      [ -z "$T2_PID" ] || return 1
      if ! compat_gpu_lock_try "npcsystem-$task"; then
        : "${GPU_WAIT_SINCE:=$(date +%s)}"
        [ $(( $(date +%s) - GPU_WAIT_SINCE )) -gt "$GPU_LOCK_WAIT_SECS" ] || return 1
        log "GPU busy for ${GPU_LOCK_WAIT_SECS}s: $task starts fresh later"; GPU_WAIT_SINCE=""; rm -f "$f"; continue
      fi
      GPU_WAIT_SINCE=""; GPU_TASK="$task"
    fi
    log "continuing the interrupted session $session of $task"
    start_worker "$k" "$phase" "$task" "$session" "$base"
  done
  return 0
}

seed_retry() {
  # Usage: seed_retry <worktree> <task>. A retry after a failed landing starts from the failed
  # commit, uncommitted on the new tip, and RETRY_NOTE tells the worker what failed (DEC-379).
  local wt="$1" task="$2" sha="${RETRY_SHA[$2]:-}" how
  RETRY_NOTE=""
  [ -n "$sha" ] || return 0
  if git -C "$wt" cherry-pick --no-commit "$sha" >/dev/null 2>&1; then
    git -C "$wt" reset -q
    how="Its changes are already applied to your working tree, uncommitted. Fix what failed; do not start over."
  else
    { git -C "$wt" reset -q --hard && git -C "$wt" clean -q -fd; } || return 1
    how="It no longer applies to the new tip. Read it with: git show $sha  Port it; do not design it again."
  fi
  RETRY_NOTE="## This is a retry

A previous attempt at $task (commit $sha) did not land. $how

Why it did not land:

${RETRY_WHY[$task]}"
}

block_task() {
  # Usage: block_task <task> <reason>. The task, and so everything depending on it, is
  # not attempted again this run. Independent work carries on, up to MAX_BLOCKED_TASKS.
  BLOCKED_IDS="$(_csv_add "$BLOCKED_IDS" "$1")"
  BLOCKED_COUNT=$((BLOCKED_COUNT + 1))
  flag_for_human "task $1 blocked (its dependents wait)" "$2"
  log "BLOCKED $1 ($BLOCKED_COUNT of $MAX_BLOCKED_TASKS this run): $(printf '%s' "$2" | head -1)"
  if [ "$BLOCKED_COUNT" -ge "$MAX_BLOCKED_TASKS" ]; then
    log "HALT: $BLOCKED_COUNT tasks blocked this run"
    HALT_NIGHT=1
  fi
}

is_finished_commit() {
  # Usage: is_finished_commit <sha> <base>. A worker's finished task is exactly ONE commit
  # above <base> whose message carries the completion trailer. Anything else is not landed:
  # the integrator cherry-picks the tip alone, so a second commit would silently be dropped.
  [ -n "$1" ] && [ -n "$2" ] && [ "$(git rev-list --count "$2..$1" 2>/dev/null)" = "1" ] \
    && git log -1 --format=%B "$1" | grep -q '^Loop-Status: TASK_COMPLETE'
}

on_worker_done() {
  # Usage: on_worker_done <slot> <task> <base> <rc> [<stash count at dispatch>]. The commit is
  # the transaction: a finished commit is queued whatever the session's exit looked like (a
  # timeout or a missing token after the commit, a usage limit, even a halt), exactly as a
  # relaunch would recover it. The stash is ONE ref shared by every worktree (ISSUE-409): a
  # count that moved while the worker ran means work may have crossed between workers.
  local k="$1" task="$2" base="$3" rc="$4" wt sha=""
  wt="$(pool_path "$k")"
  [ "$task" = "${GPU_TASK:-}" ] && { compat_gpu_free; GPU_TASK=""; }
  if [ "$DRY_RUN" = "1" ]; then
    [ "$rc" -eq 0 ] && { DRY_DONE="$(_csv_add "$DRY_DONE" "$task")"; TASKS_DONE=$((TASKS_DONE + 1))
                         log "dry run: $task would land now"; }
  else
    sha="$(git -C "$wt" rev-parse HEAD 2>/dev/null)"
    # A session cut off by the usage limit keeps its branch and its tree: it continues later.
    if [ "$rc" -ne "$TASK_RC_USAGE" ] || is_finished_commit "$sha" "$base"; then
      git -C "$wt" checkout -q --detach 2>/dev/null
      rm -f "$LOOP_STATE_DIR/resume-w$k"
    fi
    if [ -n "${5:-}" ] && [ "$(git stash list | wc -l)" != "$5" ]; then
      rm -f "$LOOP_STATE_DIR/resume-w$k"
      block_task "$task" "the shared git stash changed while worker $k ran (ISSUE-409)"; return 0
    elif is_finished_commit "$sha" "$base"; then
      LAND_QUEUE+=("$task $sha")
      [ "$rc" -ne 0 ] && log "worker $k ($task) exited $rc after committing its task — landing the commit"
    elif [ "$rc" -eq 0 ]; then
      block_task "$task" "reported TASK_COMPLETE but loop/$task is not exactly one commit ending in Loop-Status (worker $k)"
      return 0
    fi
  fi
  case "$rc" in
    0) ;;
    "$TASK_RC_BLOCKED") [ -n "$sha" ] && in_land_queue "$task" && return 0
                        block_task "$task" "halted or gave no token; see planning/.loop-logs/task-$task-w$k-*.log" ;;
    "$TASK_RC_USAGE")   USAGE_HIT=1; log "usage limit hit by $task — draining the pool" ;;
    *)                  HALT_NIGHT=1; log "HALT: worker $k ($task) returned $rc" ;;
  esac
}

in_land_queue() {
  local entry
  for entry in "${LAND_QUEUE[@]}"; do [ "${entry%% *}" = "$1" ] && return 0; done
  return 1
}

reap_workers() {
  local k pid task base rc stash0
  for k in "${!SLOT_PID[@]}"; do
    pid="${SLOT_PID[$k]}"
    kill -0 "$pid" 2>/dev/null && continue
    wait "$pid" 2>/dev/null
    rc="$(cat "$LOOP_STATE_DIR/w$k.rc" 2>/dev/null || echo 2)"
    task="${SLOT_TASK[$k]}"; base="${SLOT_BASE[$k]}"; stash0="${SLOT_STASH[$k]:-}"
    unset "SLOT_PID[$k]" "SLOT_TASK[$k]" "SLOT_BASE[$k]" "SLOT_STASH[$k]"
    on_worker_done "$k" "$task" "$base" "$rc" "$stash0"
  done
}

# ======================================================================================
# landing (tier T1)
# ======================================================================================
check_loop_tree() {
  # Workers never write the loop worktree (the guard ignores it, because landings move it).
  # So the driver checks it itself: exactly the tip it last set, and clean.
  [ "$(git rev-parse HEAD)" = "$LOOP_TIP" ] && [ -z "$(git status --porcelain)" ] && return 0
  flag_for_human "the loop worktree changed under the driver" \
    "HEAD is $(git rev-parse --short HEAD), the driver last set $(git rev-parse --short "$LOOP_TIP"), status:
$(git status --porcelain | head -20)
Something wrote outside its own worktree. Landings stopped; reconcile before relaunching."
  return 1
}

failed_make_targets() {
  # Make's own error lines name each failed target: "make: *** [Makefile:12: lint] Error 1".
  grep -aoE '\[Makefile:[0-9]+: [A-Za-z0-9_-]+\]' "$1" | sed -E 's/.*: ([A-Za-z0-9_-]+)\]/\1/' | sort -u
}

int_run() {
  # Usage: int_run <timeout> <logfile> <cmd...>. Runs in the integrator worktree, Neo4j and the
  # eval stack out of reach (those tests skip; ISSUE-410), killed after <timeout> (rc 124).
  local secs="$1" logf="$2"; shift 2
  compat_run_timeout "$secs" "$logf" bash -c \
    'cd "$1" && unset NEO4J_URI NEO4J_USER NEO4J_PASSWORD ROADMAP_FILE && export PATH="$2" EVAL_BASE_URL=http://127.0.0.1:9 EVAL_NEO4J_URI=bolt://127.0.0.1:9 && shift 2 && "$@"' \
    int_run "$INT_WT" "$(worker_env_path "$INT_WT")" "$@"
}

int_make() { local secs="$1" logf="$2"; shift 2; int_run "$secs" "$logf" make --no-print-directory "$@"; }

rerun_failed_tests() {
  # Usage: rerun_failed_tests <pytest log>. 0 when every failed test passes alone, once. CPU is
  # cheaper than a new session (DEC-379). No clean failure list, or a long one, is a real red.
  local testlog="$1" ids=() count
  grep -qaE '^ERROR |INTERNALERROR|Interrupted|crashed' "$testlog" && return 1
  mapfile -t ids < <(grep -a '^FAILED ' "$testlog" | sed -E 's/^FAILED //; s/ - .*//' | tr -d '\r' | sort -u)
  [ "${#ids[@]}" -gt 0 ] && [ "${#ids[@]}" -le "$MAX_FLAKY_RERUN" ] || return 1
  count="$(grep -aoE '[0-9]+ failed' "$testlog" | tail -1)"
  [ "${count% failed}" = "${#ids[@]}" ] || return 1
  int_run "$T1_TIMEOUT_SECS" "$testlog.rerun" python -m pytest -q "${ids[@]}" || return 1
  log "T1: ${#ids[@]} failed test(s) passed when rerun alone — flaky, not red: ${ids[*]}"
  flag_for_human "flaky at landing: passed when rerun alone" "${ids[*]}"
}

# The eval stack's Neo4j: the Makefile's EVAL_NEO4J_URI default (a unit test pins them equal).
# The graph integration step below never reads the dev or the release stack's address.
T1_EVAL_NEO4J_URI="${T1_EVAL_NEO4J_URI:-bolt://localhost:7688}"
GRAPH_TESTS_PY="$REPO_ROOT/scripts/graph_integration_tests.py"

graph_tests_for_landing() {
  # Prints the tests/integration files covering the graph modules the landed commit (HEAD of the
  # integrator worktree, against HEAD~1) changed; nothing when it changed none, or none match.
  local changed=()
  mapfile -t changed < <(git -C "$INT_WT" diff --name-only HEAD~1 HEAD 2>/dev/null | tr -d '\r')
  [ "${#changed[@]}" -gt 0 ] || return 0
  $PY_RUN "$GRAPH_TESTS_PY" select --tests-dir "$INT_WT/tests/integration" "${changed[@]}" | tr -d '\r'
}

eval_stack_in_use() {
  # Prints who has the eval stack, or nothing when it is free. An eval-stack task (GPU_TASK) runs
  # on it while queued landings still land, and the slow gate resets it (T2_PID; landings pause
  # then, so this is a second line of defence).
  [ -n "${GPU_TASK:-}" ] && { echo "the eval-stack task ${GPU_TASK}"; return; }
  [ -n "${T2_PID:-}" ] && echo "the slow gate (T2)"
  return 0
}

int_neo4j_run() {
  # Usage: int_neo4j_run <timeout> <logfile> <cmd...>. Like int_run, but the eval stack's Neo4j
  # is in reach: NEO4J_* come from the worktree's .env (read as the Makefile's test-integration-fresh
  # does) inside the child, so the password is in no argument, no log and no echo here. The app
  # stays out of reach (EVAL_BASE_URL dead, ISSUE-410): tests that drive it skip.
  local secs="$1" logf="$2"; shift 2
  compat_run_timeout "$secs" "$logf" bash -c \
    'cd "$1" && unset ROADMAP_FILE && export PATH="$2" EVAL_BASE_URL=http://127.0.0.1:9 EVAL_NEO4J_URI=bolt://127.0.0.1:9 \
     && env_value() { sed -n "s/^$1=//p" .env | head -1 | tr -d "\r\""; } \
     && export NEO4J_URI="$3" NEO4J_USER="$(env_value NEO4J_USER)" NEO4J_PASSWORD="$(env_value NEO4J_PASSWORD)" \
     && shift 3 && "$@"' \
    int_neo4j_run "$INT_WT" "$(worker_env_path "$INT_WT")" "$T1_EVAL_NEO4J_URI" "$@"
}

graph_integration_not_run() {
  # Usage: graph_integration_not_run <task> <why>. Not red, not blocking: T2 still runs everything.
  log "T1: graph integration tests not run for $1: $2"
  flag_for_human "T1: graph integration tests not run for $1" \
    "$2. The commit landed on the unit gates alone; the slow gate (T2) still covers it."
}

gate_t1_graph_integration() {
  # Usage: gate_t1_graph_integration <task> <logfile>. When the landed commit changed graph code,
  # runs the matching integration files on the eval stack's Neo4j (graph_integration_tests.py picks
  # them and judges the output). 0 green or not run; 1 red. Not run: no stack to use (a worker or T2
  # has it, or it is down), or every test skipped. T1 never starts, rebuilds or resets the stack.
  # A red puts the failed test names in "$logf.test", where requeue_or_block and t1_failure_text
  # read them; the unit log moves to "$logf.unit". rerun_failed_tests is not used: it has no Neo4j,
  # so a failed integration test would skip there and look like a pass.
  local task="$1" logf="$2" tests=() verdict=() rc busy
  mapfile -t tests < <(graph_tests_for_landing)
  [ "${#tests[@]}" -gt 0 ] || return 0
  busy="$(eval_stack_in_use)"
  [ -z "$busy" ] || { graph_integration_not_run "$task" "the eval stack is in use by $busy"; return 0; }
  $PY_RUN "$GRAPH_TESTS_PY" probe "$T1_EVAL_NEO4J_URI" \
    || { graph_integration_not_run "$task" "the eval stack's Neo4j is not reachable at $T1_EVAL_NEO4J_URI"; return 0; }
  int_neo4j_run "$T1_TIMEOUT_SECS" "$logf.int" python -m pytest -q --tb=short -rfE -p no:cacheprovider "${tests[@]}"
  rc=$?
  mapfile -t verdict < <($PY_RUN "$GRAPH_TESTS_PY" judge "$logf.int" "$rc" | tr -d '\r')
  case "${verdict[0]:-}" in
    GREEN)   log "T1: ${#tests[@]} graph integration file(s) green for $task"; return 0 ;;
    NOT_RUN) graph_integration_not_run "$task" "${verdict[1]:-no test really ran} (${tests[*]})"; return 0 ;;
  esac
  mv -f "$logf.test" "$logf.unit" 2>/dev/null
  { printf '%s\n' "${verdict[@]:1}"; cat "$logf.int"; } > "$logf.test"
  return 1
}

gate_t1() {
  # Usage: gate_t1 <task> <logfile>. 0 green; 1 red or timed out. The unit gates first, then (only
  # when green) the graph integration step.
  local logf="$2"
  [ "$DRY_RUN" = "1" ] && return 0
  int_make "$T1_TIMEOUT_SECS" "$logf" -k check-fast || return 1
  int_make "$T1_TIMEOUT_SECS" "$logf.test" test || rerun_failed_tests "$logf.test" || return 1
  gate_t1_graph_integration "$1" "$logf"
}

t1_failure_text() {
  # Usage: t1_failure_text <logfile>. What a retry needs to see of a red T1, and no more.
  if [ -s "$1.test" ]; then
    grep -aE '^(FAILED|ERROR|E  )' "$1.test" | head -40
  else
    grep -aE -B12 '\*\*\* \[Makefile:' "$1" | head -80
  fi
}

requeue_or_block() {
  # Usage: requeue_or_block <task> <reason> <sha> [<failure text>]. Not blocked = the scheduler
  # offers it again, from this commit (seed_retry), which is also kept as loop-failed/<task>-<n>.
  local n=$(( ${LAND_ATTEMPTS[$1]:-0} + 1 ))
  LAND_ATTEMPTS[$1]="$n"
  RETRY_SHA[$1]="$3"
  RETRY_WHY[$1]="$2
${4:-}"
  git branch -q -f "loop-failed/$1-$n" "$3" 2>/dev/null || true
  if [ "$n" -gt "$MAX_LAND_ATTEMPTS" ]; then block_task "$1" "$2 (attempt $n)"; return; fi
  log "requeue $1 on the new tip ($2; attempt $n of $MAX_LAND_ATTEMPTS)"
}

save_dropped_edits() {
  # Usage: save_dropped_edits <task> <worker sha> <integrator output>. The integrator drops ledger
  # edits a worker may not make and still lands (exit 0), naming them in one `DROPPED: a, b` line.
  # The worker's branch is deleted after landing, so its edits to those paths are kept here as a
  # patch (from its commit) and named for the morning: nothing a worker wrote is lost silently.
  local line paths=() patch note
  line="$(printf '%s\n' "$3" | tr -d '\r' | sed -n 's/^DROPPED: //p' | head -1)"
  [ -n "$line" ] || return 0
  mapfile -t paths < <(printf '%s\n' "$line" | sed 's/, /\n/g')
  patch="$LOOP_LOG_DIR/dropped-$1-$(date +%s).patch"
  if git diff --binary "$2^" "$2" -- "${paths[@]}" > "$patch" 2>/dev/null; then
    note="Saved as $patch (apply with: git apply $patch)"
  else
    note="Could not write the patch ($patch); the worker's commit is $2"
  fi
  log "$1: ledger edits dropped by the integrator: $line -> $patch"
  flag_for_human "dropped ledger edits from $1: $line" \
    "The integrator landed $1 without the worker's edits to: $line
$note
Review them: they may hold an ISSUE or a roadmap note the owner wants."
}

land_next() {
  # Lands the first queued entry. Returns 0 when it consumed one (landed or not), 1 when idle.
  [ "${#LAND_QUEUE[@]}" -gt 0 ] || return 1
  local entry="${LAND_QUEUE[0]}" task sha out rc landed logf
  check_loop_tree || { stop_landing; return 1; }
  LAND_QUEUE=("${LAND_QUEUE[@]:1}")
  task="${entry%% *}"; sha="${entry#* }"
  out="$($PY_RUN "$REPO_ROOT/scripts/loop_integrate.py" land --worktree "$INT_WT" --task "$task" \
         --commit "$sha" --onto "$LOOP_TIP" --date "$(TODAY)" 2>&1)"; rc=$?
  case "$rc" in
    0) landed="$(printf '%s\n' "$out" | sed -n 's/^LANDED=//p')"
       save_dropped_edits "$task" "$sha" "$out" ;;
    "$LAND_RC_CONFLICT") requeue_or_block "$task" "does not apply on the new tip" "$sha"; return 0 ;;
    "$LAND_RC_SCOPE")    block_task "$task" "$out"; return 0 ;;
    *)                   block_task "$task" "integrator error: $out"; return 0 ;;
  esac
  logf="$LOOP_LOG_DIR/t1-$task-$(date +%s).log"
  log "T1 gate for $task on $(git rev-parse --short "$landed") -> $logf"
  if ! gate_t1 "$task" "$logf"; then
    requeue_or_block "$task" "tier-1 gate red: $(failed_make_targets "$logf" | tr '\n' ' ')$(grep -a '^FAILED ' "$logf.test" 2>/dev/null | head -3 | cut -d' ' -f2 | tr '\n' ' ')(log $logf)" \
      "$sha" "$(t1_failure_text "$logf")"
    return 0
  fi
  if ! git merge -q --ff-only "$landed"; then
    flag_for_human "fast-forward to $landed failed" "$task"
    LAND_QUEUE=("$entry" "${LAND_QUEUE[@]}"); stop_landing; return 1
  fi
  LOOP_TIP="$landed"
  release_task_branch "$task"
  git branch -q -D "loop/$task" 2>/dev/null || true
  TASKS_DONE=$((TASKS_DONE + 1))
  LANDINGS_SINCE_T2=$((LANDINGS_SINCE_T2 + 1))
  log "LANDED $task as $(git rev-parse --short "$landed") (tasks this run: $TASKS_DONE)"
  after_landing "$task"
  return 0
}

stop_landing() {
  # The landing path itself is broken (the loop tree moved, a fast-forward failed): nothing
  # more lands and nothing new starts. The queue stays on its loop/<task> branches.
  LAND_HALT=1; HALT_NIGHT=1
  log "HALT: landing stopped — ${#LAND_QUEUE[@]} finished task(s) parked"
}

report_parked() {
  # Finished work that did not land this run. Nothing is lost: each entry is a loop/<task>
  # branch, and the next launch lands it (recover_pool_branches). Name it for the morning.
  [ "${#LAND_QUEUE[@]}" -gt 0 ] || return 0
  local entry list=""
  for entry in "${LAND_QUEUE[@]}"; do list="$list
  ${entry%% *}  loop/${entry%% *} at ${entry#* }"; done
  flag_for_human "${#LAND_QUEUE[@]} finished task(s) parked, not landed" \
    "Their commits are safe on these branches; relaunching the loop lands them:$list"
}

after_landing() {
  # A phase whose tasks are all ticked gets its soft review. Pushing waits for a green slow
  # tier (reap_t2), so nothing reaches origin that only the fast gate has seen.
  local phase="${1%%.*}"
  phase_now_complete "$phase" || return 0
  log "=== phase complete: $phase ==="
  run_soft_review "$phase"
  PHASES_DONE=$((PHASES_DONE + 1))
}

recover_pool_branches() {
  # Stateless crash recovery: a loop/<task> branch whose tip carries the completion trailer
  # and whose task is unticked is finished work from a killed run. Land it; drop the rest.
  local ref sha task
  while read -r ref sha; do
    [ -n "$ref" ] || continue
    task="${ref#loop/}"
    if grep -qF -- "- [x] **$task**" "$ROADMAP_FILE"; then
      [ "$DRY_RUN" = "1" ] && continue
      release_task_branch "$task"; git branch -q -D "$ref" 2>/dev/null || true; continue
    fi
    git merge-base --is-ancestor "$sha" HEAD && continue
    git log -1 --format=%B "$sha" | grep -q '^Loop-Status: TASK_COMPLETE' || continue
    # The loop branch only fast-forwards, so the merge-base is the tip the task started on.
    if is_finished_commit "$sha" "$(git merge-base "$sha" HEAD)"; then
      # A dry run gates nothing, so it must land nothing: count the task as done and move on.
      if [ "$DRY_RUN" = "1" ]; then
        log "dry run: would gate and land recovered $task"; DRY_DONE="$(_csv_add "$DRY_DONE" "$task")"; continue
      fi
      LAND_QUEUE+=("$task $sha"); log "recovered finished work from a previous run: $task"
    else
      flag_for_human "loop/$task not recovered" \
        "Its tip says TASK_COMPLETE but it is not exactly one commit above the loop branch, and the
integrator lands one commit. Squash it (or land it by hand), or delete the branch to re-run the task."
    fi
  done < <(git for-each-ref --format='%(refname:short) %(objectname)' refs/heads/loop/)
}

# ======================================================================================
# slow tier (T2)
# ======================================================================================
# What make test-integration-fresh prints when the suite did not really run (DEC-387): no eval
# stack, or fewer tests than check_integration_baseline.py's floor.
T2_NOT_RUN_RE='no integration test ran|FAIL - only [0-9]+ test\(s\) executed'

start_t2() {
  if [ "$DRY_RUN" = "1" ]; then LANDINGS_SINCE_T2=0; log "dry run: T2 skipped"; return 0; fi
  T2_SHA="$LOOP_TIP"
  T2_LOG="$LOOP_LOG_DIR/t2-$(git rev-parse --short "$T2_SHA")-$(date +%s).log"
  git -C "$INT_WT" checkout -q --detach "$T2_SHA" || { log "T2: cannot check out $T2_SHA"; return 1; }
  compat_run_timeout "$T2_TIMEOUT_SECS" "$T2_LOG" bash -c \
    'cd "$1" && export PATH="$2" && make --no-print-directory check && make --no-print-directory test-integration-fresh' \
    t2 "$INT_WT" "$(worker_env_path "$INT_WT")" < /dev/null &
  T2_PID=$!
  LANDINGS_SINCE_T2=0
  log "T2 (make check + test-integration) started on $(git rev-parse --short "$T2_SHA") -> $T2_LOG; landings pause"
}

push_verified() {
  # Usage: push_verified <sha>. Pushes exactly the commit the slow tier passed.
  [ "$PUSH_ENABLED" = "1" ] || return 0
  git push origin "$1:refs/heads/$START_BRANCH" 2>&1 | while read -r l; do log "  push: $l"; done
}

reap_t2() {
  [ -n "$T2_PID" ] || return 0
  kill -0 "$T2_PID" 2>/dev/null && return 0
  local rc=0
  wait "$T2_PID" || rc=$?
  T2_PID=""
  if [ "$rc" -eq 0 ]; then
    LAST_GREEN_T2="$T2_SHA"; log "T2 GREEN at $(git rev-parse --short "$T2_SHA")"
    rm -f "$T2_RED_FILE"
    push_verified "$T2_SHA"
    return 0
  fi
  FROZEN=1
  printf 'sha=%s\nlog=%s\ntime=%s\n' "$T2_SHA" "$T2_LOG" "$(TIMESTAMP)" > "$T2_RED_FILE"
  if grep -qaE "$T2_NOT_RUN_RE" "$T2_LOG"; then
    flag_for_human "slow gate (T2) could not run at $(git rev-parse --short "$T2_SHA") — landings frozen" \
      "The integration tests did not run, so no commit is accused. Check Docker and the eval stack, then relaunch with --ack-red.
Log: $T2_LOG
$(tail -30 "$T2_LOG")"
    log "T2 DID NOT RUN — landings frozen; workers finish and park their branches"
    return 0
  fi
  flag_for_human "slow gate (T2) red at $(git rev-parse --short "$T2_SHA") — landings frozen" \
    "Task commits since the last green T2 ($(git rev-parse --short "$LAST_GREEN_T2")); one of them broke it:
$(git log --oneline "$LAST_GREEN_T2..$T2_SHA")

The loop refuses to start until you fix it and relaunch with --ack-red.
Failed targets: $(failed_make_targets "$T2_LOG" | tr '\n' ' ')
Log: $T2_LOG
$(tail -30 "$T2_LOG")"
  log "T2 RED — landings frozen; workers finish and park their branches"
}

# ======================================================================================
# dispatch + the main loop
# ======================================================================================
dispatch_ready() {
  local free out line phase task excl stack k rc
  free=$(( WORKERS - $(running_count) ))
  [ "$free" -gt 0 ] || return 0
  out="$(cursor --ready --slots "$free" --running "$(in_flight_ids)" --blocked "$BLOCKED_IDS" \
         --assume-done "$DRY_DONE")" || { log "cursor --ready failed: $out"; HALT_NIGHT=1; return 0; }
  case "$out" in ALL_DONE|WAIT*) return 0 ;; esac
  while read -r line <&3; do
    phase="$(echo "$line" | sed -n 's/.*PHASE=\([^ ]*\).*/\1/p')"
    task="$(echo "$line"  | sed -n 's/.*TASK=\([^ ]*\).*/\1/p')"
    excl="$(echo "$line"  | sed -n 's/.*EXCLUSIVE=\([01]\).*/\1/p')"
    stack="$(echo "$line" | sed -n 's/.*STACK=\([01]\).*/\1/p')"
    [ -n "$task" ] || continue
    if [ "$excl" = "1" ]; then
      # An exclusive task (a ledger, a phase's last task, the eval stack) runs on a quiet
      # tree: nothing running, no T2 running. Landings since the last T2 do not delay it (DEC-412).
      [ -n "$T2_PID" ] && return 0
      # Only a task that drives the eval stack (Ollama) holds the shared GPU, else retry at the
      # next poll. A ledger-only exclusive task never touches the GPU, so AssetLab keeps running.
      if [ "$stack" = "1" ]; then
        [ "$DRY_RUN" = "1" ] || compat_gpu_lock_try "npcsystem-$task" || continue
        GPU_TASK="$task"
      fi
    fi
    owner_run_gate "$task"; rc=$?
    if [ "$rc" -eq 3 ]; then block_task "$task" "owner run needed first (see the flag above)"; continue; fi
    if [ "$rc" -eq 2 ]; then HALT_NIGHT=1; return 0; fi
    k="$(free_slot)" || return 0
    start_worker "$k" "$phase" "$task" || block_task "$task" "could not prepare worker $k"
  done 3<<< "$out"
}

draining_reason() {
  # Prints why no new task may start, or nothing when dispatch may continue.
  if [ "$HALT_NIGHT" = "1" ]; then echo "halt"; return; fi
  if [ "$FROZEN" = "1" ]; then echo "T2 red"; return; fi
  if [ "$USAGE_HIT" = "1" ]; then echo "usage limit"; return; fi
  if [ -f "$PAUSE_FILE" ]; then echo "pause requested"; return; fi
  if past_stop_deadline; then echo "stop deadline $STOP_AT"; return; fi
  if [ "$MAX_TASKS" -gt 0 ] && [ $((TASKS_DONE + $(running_count) + ${#LAND_QUEUE[@]})) -ge "$MAX_TASKS" ]; then
    echo "--max-tasks $MAX_TASKS"; return
  fi
  if [ "$MAX_PHASES" -gt 0 ] && [ "$PHASES_DONE" -ge "$MAX_PHASES" ]; then echo "--max-phases $MAX_PHASES"; return; fi
}

pool_idle() {
  # Queued landings count as parked once landings are frozen or the landing path broke. A
  # plain halt still lands them: one worker's failure must not strand its siblings' work.
  [ "$(running_count)" -eq 0 ] && [ -z "$T2_PID" ] || return 1
  [ "${#LAND_QUEUE[@]}" -eq 0 ] || [ "$FROZEN" = "1" ] || [ "$LAND_HALT" = "1" ]
}

finish_pool() {
  # Final slow gate over whatever landed since the last one, then the leftovers' report.
  if [ "$LAND_HALT" != "1" ] && [ "$FROZEN" != "1" ] && [ "$LANDINGS_SINCE_T2" -gt 0 ]; then
    start_t2
    while [ -n "$T2_PID" ]; do sleep "$POOL_POLL_SECS"; reap_t2; done
  fi
  report_parked
}

run_pool() {
  # The main loop. Returns 0 at the end of the run; waits out usage limits on the way.
  local reason
  LOOP_TIP="$(git rev-parse HEAD)"
  LAST_GREEN_T2="$LOOP_TIP"
  if [ "$DRY_RUN" != "1" ]; then
    pool_provision "$INT_WT" || fatal "cannot provision the integrator worktree $INT_WT"
    rm -f "$T2_RED_FILE"   # preflight only lets a red through once it is acknowledged
  fi
  recover_pool_branches
  log "pool: $WORKERS worker(s), slow gate every $T2_EVERY landings, integrator at $INT_WT"
  while :; do
    reap_workers
    reap_t2
    if [ -z "$T2_PID" ] && [ "$FROZEN" != "1" ] && [ "$LAND_HALT" != "1" ]; then
      while land_next; do [ "$LAND_HALT" = "1" ] && break; done
      [ "$LANDINGS_SINCE_T2" -ge "$T2_EVERY" ] && [ "$LAND_HALT" != "1" ] && start_t2
    fi
    reason="$(draining_reason)"
    if [ -z "$reason" ]; then
      resume_interrupted || { sleep "$POOL_POLL_SECS"; continue; }
      dispatch_ready
    fi
    if pool_idle; then
      if [ "$USAGE_HIT" = "1" ] && [ "$HALT_NIGHT" != "1" ] && [ "$FROZEN" != "1" ]; then
        # The slow gate costs no tokens, so it runs before the wait.
        [ "$LANDINGS_SINCE_T2" -gt 0 ] && start_t2 && continue
        wait_for_usage_reset && { USAGE_HIT=0; continue; }
      fi
      if [ "$reason" = "pause requested" ]; then wait_while_paused; continue; fi
      [ -n "$reason" ] && log "stopping: $reason"
      [ -z "$reason" ] && log "nothing left to start: $(cursor --ready --slots 1 --blocked "$BLOCKED_IDS" --assume-done "$DRY_DONE")"
      break
    fi
    sleep "$POOL_POLL_SECS"
  done
  finish_pool
  return 0
}
