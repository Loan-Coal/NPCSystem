#!/usr/bin/env bash
# ==============================================================================
# scripts/expand_loop.sh — the overnight roadmap loop (Git Bash / Windows).
# ==============================================================================
#
# Runs unattended: reads the LOOP:QUEUE fence in planning/ROADMAP.md and implements its
# tasks, ONE per fresh `claude -p` worker session, up to --workers at once (DEC-372). Each
# worker commits its task on its own branch in its own worktree; the integrator lands those
# commits one at a time — tick included — behind a gate, and keeps going until the queue
# drains or something genuinely warrants a human. The pool lives in scripts/loop_pool.sh.
#
# ------------------------------------------------------------------------------
# THE DESIGN INVARIANT
# ------------------------------------------------------------------------------
# Progress lives ONLY as ticked checkboxes in ROADMAP.md, and each task's commit
# contains its own tick (the integrator adds it, in the same commit). The commit IS the transaction. Kill this script at any instant
# — Ctrl-C, power cut, laptop lid — and there is nothing to reconcile: the next launch
# reads the roadmap, lands any finished worker branch (its tip says `Loop-Status:
# TASK_COMPLETE`), and continues. There is no cursor file and no run-state JSON. Do not add one.
# The one exception is a hint, never a source of truth: .loop-state/resume-w<k> names the session
# a usage limit interrupted (DEC-379). It is used once; losing it only costs a fresh start.
# And one is a stop sign, never progress: .loop-state/t2-red names the last red slow gate
# (ISSUE-407). Preflight refuses while it exists; a green slow gate or --ack-red removes it.
#
# RESUME ONCE (DEC-361): each task session gets a fresh `--session-id <uuid>`. If it ends
# with no status token (and it is not a usage limit, a timeout or a bare "Execution
# error"), the driver resumes THAT session once with `--resume <uuid>` and the prompt in
# .claude/commands/expand-linear-resume.md. A second missing token blocks the task.
#
# OWNER-RUN STOP (DEC-361): a task whose roadmap body carries an `Owner-run:` line is
# dispatched only once every evidence file it names exists and is tracked. Until then the
# loop prints "owner run needed: <command>", flags it, and blocks that task (and so its
# dependents) BEFORE spawning a session (DEC-372: independent tasks carry on).
#
# ------------------------------------------------------------------------------
# STATUS TOKENS (the skill's last line, bare, never in backticks — scar 6.9)
# ------------------------------------------------------------------------------
#   TASK_COMPLETE                 committed on loop/<task>         -> the integrator lands it
#   HALT <reason>                 cannot proceed                   -> block it and its dependents
#
# ------------------------------------------------------------------------------
# THE SCARS — each is a lost night upstream. Do not remove these.
# ------------------------------------------------------------------------------
#  6.1  Never background anything (the gate first). A headless turn ends when it stops calling
#       tools; a session that backgrounds `make check` dies with work uncommitted.
#       Enforced in the SKILL prompt, in bold, three times. It is load-bearing.
#  6.2  Commit before you stop. Leftovers in the tree make the next run's clean-tree
#       preflight refuse, and the work is lost.
#  6.3  A usage-limit wait needs a runaway guard and a stop time (wait_for_usage_reset).
#  6.4  A blocked prerequisite BLOCKS its dependents; it does not halt the night (DEC-372).
#  6.5  A red gate must not lose the work: it never lands, but its branch loop/<task> keeps
#       it, and the morning report names it.
#  6.6  One bad task must not forfeit the rest of the queue. Cap (MAX_BLOCKED_TASKS), then halt.
#  6.7  The loop's own logs must never be tracked by git (.gitignore:1-2 covers this).
#  6.8  Report artifacts must be checkpointed, or the next task's clean-tree gate trips.
#  6.9  Status tokens must be bare on their own line.
#  6.10 Phase completion is read from ROADMAP state, never from tokens.
#
# ------------------------------------------------------------------------------
# WINDOWS NOTES
# ------------------------------------------------------------------------------
# Everything platform-specific lives in scripts/loop_compat.sh. The critical one: a
# timed-out `claude` leaves its process tree ALIVE under Git Bash, so timeouts go
# through compat_run_timeout, which reaps via taskkill and VERIFIES the reap.
#
# Usage:
#   bash scripts/expand_loop.sh --max-tasks 1            # first bring-up, watch it
#   bash scripts/expand_loop.sh --max-phases 1
#   bash scripts/expand_loop.sh --start-at 20:00 --stop-at 08:00
#   bash scripts/expand_loop.sh --stop-at none           # run the queue out, any hour
#   bash scripts/expand_loop.sh --dry-run                # the dispatch schedule, no model calls at all
#   bash scripts/expand_loop.sh                          # a night: up to three tasks at once (DEC-372)
#   bash scripts/expand_loop.sh --workers 1              # one task at a time
#   bash scripts/expand_loop.sh --status                 # queue, what may start now, pool branches
#   bash scripts/expand_loop.sh --ack-red                # start although the last slow gate was red
#
# Pause / resume a RUNNING loop (e.g. before losing wifi). Run from any cwd:
#   bash scripts/expand_loop.sh --pause         # start nothing new; idle once running tasks land
#   bash scripts/expand_loop.sh --pause-status  # wait for "paused (idle ...)" to unplug
#   bash scripts/expand_loop.sh --resume        # carry on with the next task
# A pause keeps the lock, docker services, counters and stop deadline. The request file
# survives a restart: a loop launched while it exists idles until --resume.
#
# Stale lock: a killed run can leave the lock dir behind. A dead holder is reclaimed
# automatically; a holder pid that is still alive (a reused MSYS pid) is not, and the run
# aborts with "FATAL: another loop holds ...". Confirm no loop is running, then:
#   rm -rf planning/.loop-state/loop.lock
#
# --stop-at resolves ONCE at startup to the next occurrence of that time, so a run
# started at 09:00 stops at 08:00 TOMORROW, and one started at 06:00 stops at 08:00
# today. It only stops new work from STARTING; a running task is never interrupted.
# ==============================================================================

set -uo pipefail

# Anchored on the script's own directory, not the cwd, so `--pause` invoked by absolute
# path from any checkout reaches THIS worktree's state dir.
REPO_ROOT="$(git -C "$(dirname "${BASH_SOURCE[0]}")" rev-parse --show-toplevel 2>/dev/null)" || {
  echo "FATAL: not inside a git repository" >&2; exit 1; }
cd "$REPO_ROOT" || exit 1

# shellcheck source=scripts/loop_compat.sh
source "$REPO_ROOT/scripts/loop_compat.sh"
# shellcheck source=scripts/loop.config.sh
source "$REPO_ROOT/scripts/loop.config.sh"
# shellcheck source=scripts/loop_pool.sh
source "$REPO_ROOT/scripts/loop_pool.sh"

# Every git the loop starts — its own, the workers', their claude sessions' — shares ONE
# object store and ref namespace across the pool worktrees. A commit's background `gc --auto`
# repacks refs and objects while another worktree commits or deletes a branch: a ref-lock
# failure in a worker reads as a failed task. No background gc while the pool runs.
if [ "${LOOP_GIT_NO_GC:-}" != "1" ]; then
  _gc_n="${GIT_CONFIG_COUNT:-0}"
  export "GIT_CONFIG_KEY_$_gc_n=gc.auto" "GIT_CONFIG_VALUE_$_gc_n=0"
  export "GIT_CONFIG_KEY_$((_gc_n + 1))=maintenance.auto" "GIT_CONFIG_VALUE_$((_gc_n + 1))=false"
  export GIT_CONFIG_COUNT=$((_gc_n + 2)) LOOP_GIT_NO_GC=1
  unset _gc_n
fi

# --- CLI defaults ---------------------------------------------------------------------
MAX_TASKS=0                 # 0 = unlimited
MAX_PHASES=0
START_AT=""
DRY_RUN=0
COMMIT_DIRTY=0
STATUS_ONLY=0
# Unattended sessions cannot answer permission prompts. Overridable; see --permission-args.
CLAUDE_PERMISSION_ARGS="${CLAUDE_PERMISSION_ARGS:---dangerously-skip-permissions}"

LOCK_DIR="$LOOP_STATE_DIR/loop.lock"
STOP_AT="$MORNING_STOP_HOUR_LOCAL"

# --- run state (in memory only; the roadmap is the durable state) ----------------------
TASKS_DONE=0
PHASES_DONE=0
# Transient-failure retries used so far. Each task runs in its own worker subshell, so this
# counts one task's retries (ISSUE-370, ISSUE-388).
TRANSIENT_RETRIES=0
ACK_UNVERIFIED=0
ACK_RED=0
START_BRANCH=""
SESSION_LOG=""
# Absolute epoch instant, resolved once in main(). Empty = the stop guard is disabled.
STOP_EPOCH=""

# Paths that task sessions must never write (DEC-316). Defined here — not in Python — so
# the running session cannot edit the list it is checked against.
TASK_FROZEN_RE='^(evals/calibration/|evals/generations/k3_73e6c36/|scripts/(expand_loop\.sh|loop\.config\.sh|loop_compat\.sh|loop_pool\.sh|loop_integrate\.py|loop_gates\.py|scan_fix_diff\.py|check_commit_msg\.py|gate_baseline\.py|classify_gate_failure\.py|worktree_guard\.py|quiet_gate\.py|loop_usage\.py|_roadmap_cursor_core\.py|_roadmap_dag\.py|roadmap_cursor\.py)$|\.claude/commands/expand-linear-(next|resume)\.md$|\.claude/settings)'

KEEP_SERVICES="${KEEP_SERVICES:-0}"

# Exit trap. --with-services brought the containers up, so the loop takes them down
# (compat_services_down; no volumes removed) unless --keep-services. The lock always goes.
on_loop_exit() {
  if [ "$WITH_SERVICES" = "1" ] && [ "$KEEP_SERVICES" != "1" ]; then
    log "exit: stopping loop docker services (--keep-services to leave them up)"
    compat_services_down
  fi
  # The ack means "this loop is idle"; a dead loop is not. The REQUEST is the operator's.
  rm -f "$PAUSE_ACK_FILE"
  compat_gpu_lock_release
  compat_lock_release "$LOCK_DIR"
  return 0
}

# Operator pause protocol: PAUSE_FILE is the request (operator-owned), PAUSE_ACK_FILE is
# written by the loop only while it is actually idle — the safe-to-disconnect signal.
PAUSE_FILE="$LOOP_STATE_DIR/pause"
PAUSE_ACK_FILE="$LOOP_STATE_DIR/paused"

pause_ctl() {
  # Usage: pause_ctl pause|resume|status. Acts on the state dir and exits; never preflights.
  mkdir -p "$LOOP_STATE_DIR"
  case "$1" in
    pause)  touch "$PAUSE_FILE"
            echo "pause requested — nothing new starts; the loop idles once running tasks land (check --pause-status)" ;;
    resume) rm -f "$PAUSE_FILE"; echo "resume requested — the loop starts its next task within ${PAUSE_POLL_SECS}s" ;;
    status)
      if [ ! -d "$LOCK_DIR" ]; then echo "no loop running (no lock at $LOCK_DIR)"; fi
      if [ -f "$PAUSE_FILE" ] && [ -f "$PAUSE_ACK_FILE" ]; then
        echo "paused (idle — safe to disconnect)"
      elif [ -f "$PAUSE_FILE" ]; then
        echo "pause requested (task still running — do not disconnect yet)"
      else
        echo "running"
      fi ;;
  esac
  exit 0
}

usage() {
  # Prints the header block: every comment line after the shebang, stopping at the first
  # line that is not a comment. A hardcoded range silently truncated whenever the header
  # grew, which is how the --stop-at docs went missing from --help.
  awk 'NR == 1 { next } !/^#/ { exit } { sub(/^# ?/, ""); print }' "$0"
  exit 0
}

while [ $# -gt 0 ]; do
  case "$1" in
    --max-tasks)        MAX_TASKS="$2"; shift 2 ;;
    --max-phases)       MAX_PHASES="$2"; shift 2 ;;
    --start-at)         START_AT="$2"; shift 2 ;;
    --stop-at)          STOP_AT="$2"; shift 2 ;;
    --timeout-secs)     CLAUDE_TIMEOUT="$2"; shift 2 ;;
    --model)            MODEL="$2"; shift 2 ;;
    --review-model)     REVIEW_MODEL="$2"; shift 2 ;;
    --workers)          WORKERS="$2"; shift 2 ;;
    --permission-args)  CLAUDE_PERMISSION_ARGS="$2"; shift 2 ;;
    --max-blocked)      MAX_BLOCKED_TASKS="$2"; shift 2 ;;
    --t2-every)         T2_EVERY="$2"; shift 2 ;;
    --with-services)    WITH_SERVICES=1; shift ;;
    --no-services)      WITH_SERVICES=0; shift ;;
    --keep-services)    KEEP_SERVICES=1; shift ;;
    --no-review)        SOFT_REVIEW_ENABLED=0; shift ;;
    --no-push)          PUSH_ENABLED=0; shift ;;
    --push)             PUSH_ENABLED=1; shift ;;
    --allow-main)       ALLOW_MAIN=1; shift ;;
    --commit-dirty)     COMMIT_DIRTY=1; shift ;;
    --dry-run)          DRY_RUN=1; shift ;;
    --ack)              ACK_UNVERIFIED=1; shift ;;
    --ack-red)          ACK_RED=1; shift ;;
    --pause)            pause_ctl pause ;;
    --resume)           pause_ctl resume ;;
    --pause-status)     pause_ctl status ;;
    --status)           STATUS_ONLY=1; shift ;;
    -h|--help)          usage ;;
    *) echo "unknown flag: $1" >&2; exit 2 ;;
  esac
done

# ======================================================================================
# logging
# ======================================================================================
# Plain `date`, no TZ prefix: Git Bash ships no tzdata, so TZ=<any name> silently
# returns UTC (measured — TZ=Foo/Bar behaves identically to TZ=Europe/Paris). The bare
# system clock is the only one that reads correct local time here.
TIMESTAMP() { date '+%Y-%m-%d %H:%M:%S'; }
TODAY()     { date '+%Y-%m-%d'; }

log() {
  local line="[$(TIMESTAMP)] $*"
  if [ -n "$SESSION_LOG" ]; then echo "$line" | tee -a "$SESSION_LOG"; else echo "$line"; fi
}

fatal() { log "FATAL: $*"; exit 1; }

cursor() { $PY_RUN "$REPO_ROOT/scripts/roadmap_cursor.py" "$@"; }
clock()  { $PY_RUN "$REPO_ROOT/scripts/loop_clock.py"     "$@"; }

# ======================================================================================
# preflight
# ======================================================================================
check_unverified_ticks() {
  # Returns 0 if any task line in ROADMAP_FILE carries the UNVERIFIED marker.
  # Matches only lines starting with "- [x]"; plain prose is not matched.
  grep -qE "^\- \[x\].*AUTO ⚠️ UNVERIFIED" "$ROADMAP_FILE" 2>/dev/null
}

preflight_worktree() {
  # ISSUE-139 / T0.1. Sessions commit with `git add -A`, so in a shared checkout a concurrent
  # interactive edit lands in a commit nobody gated. A worktree makes that impossible.
  local git_dir common_dir
  git_dir="$(cd "$(git rev-parse --git-dir)" && pwd -P)"
  common_dir="$(cd "$(git rev-parse --git-common-dir)" && pwd -P)"
  if [ "$git_dir" = "$common_dir" ]; then
    fatal "refusing to run in the primary checkout — interactive edits here get swept into
  the loop's commits (ISSUE-139). Run it from a dedicated worktree:
    git worktree add C:/Users/lohan/loops/NPCSystem/NPCSystem-loop -b auto/roadmap-night main
  then provision it and start the loop there — see planning/OVERNIGHT_LOOP.md § Quick start."
  fi

  # A fresh worktree has no .venv/.env (gitignored); every gate would die on a missing tool.
  # Do NOT link the primary .venv: its editable install imports the PRIMARY checkout's src/.
  local py=""
  [ -x "$REPO_ROOT/.venv/Scripts/python.exe" ] && py="$REPO_ROOT/.venv/Scripts/python.exe"
  [ -z "$py" ] && [ -x "$REPO_ROOT/.venv/bin/python" ] && py="$REPO_ROOT/.venv/bin/python"
  # pygame: without it make test-demo cannot collect demo_game/tests/ui (ISSUE-360).
  if [ -z "$py" ] || ! "$py" -c "import pytest, mypy, ruff, pygame" >/dev/null 2>&1; then
    fatal "no working .venv in this worktree ($REPO_ROOT). Provision it:
    python -m venv .venv && .venv/Scripts/python.exe -m pip install -e \".[dev]\"
    .venv/Scripts/python.exe -m pip install -r demo_game/requirements.txt"
  fi
  [ -f "$REPO_ROOT/.env" ] || fatal "no .env in this worktree ($REPO_ROOT). Copy it:
    cp <primary-checkout>/.env \"$REPO_ROOT/.env\""
}

preflight_t2_red() {
  # ISSUE-407: the freeze after a red slow gate must outlive the process that saw it. Otherwise
  # a relaunch lands on the red tip, and the next red accuses only the new commits.
  [ -f "$T2_RED_FILE" ] || return 0
  local sha logf when
  sha="$(sed -n 's/^sha=//p' "$T2_RED_FILE")"
  logf="$(sed -n 's/^log=//p' "$T2_RED_FILE")"
  when="$(sed -n 's/^time=//p' "$T2_RED_FILE")"
  if [ "$ACK_RED" != "1" ]; then
    fatal "the last slow gate (T2) was red, or could not run, at $sha ($when).
  Log: $logf
  Fix the cause, then relaunch with --ack-red."
  fi
  log "preflight: red slow gate at $sha ($when) acknowledged (--ack-red); log: $logf"
  # run_pool deletes the record: a launch that dies later in preflight must not forget the red.
}

preflight_claude_auth() {
  # ISSUE-396: one tiny call finds an expired login now, not in the first task. Any other
  # failure only warns: the task sessions have their own retries.
  [ "$DRY_RUN" = "1" ] && return 0
  local logf="$LOOP_LOG_DIR/auth-probe.log" rc=0
  echo "Reply with: ok" > "$logf.prompt"
  COMPAT_STDIN="$logf.prompt" compat_run_timeout "$AUTH_PROBE_TIMEOUT_SECS" "$logf" \
    claude -p --model "$REVIEW_MODEL" "${CLAUDE_LEAN_ARGS[@]}" || rc=$?
  if is_logged_out "$logf"; then log "$AUTH_HALT_LINE"; exit 1; fi
  [ "$rc" -eq 0 ] && log "preflight: claude login works" \
    || log "WARNING: claude login probe exited $rc: $(head -1 "$logf")"
}

preflight() {
  compat_force_utf8
  export ROADMAP_FILE
  # 2026-09-17: the ECC plugin's session:start hook injected the interactive session's summary
  # ("Worktree: ...\NPCSystem, Branch: remediation-2026-08") into T3.2, which cd'd there and
  # committed into the primary checkout. Silence it for task sessions, and silence
  # stop:session-end so loop sessions stop writing the summaries interactive sessions read.
  export ECC_DISABLED_HOOKS="${ECC_DISABLED_HOOKS:+$ECC_DISABLED_HOOKS,}session:start,stop:session-end"
  mkdir -p "$LOOP_LOG_DIR" "$LOOP_STATE_DIR"
  SESSION_LOG="$LOOP_LOG_DIR/loop-$(date '+%Y%m%d-%H%M%S').log"
  : > "$SESSION_LOG"
  preflight_worktree

  if ! compat_lock_acquire "$LOCK_DIR"; then
    # ISSUE-126. compat_lock_acquire already reclaims a lock whose holder pid is dead, so
    # reaching here means the recorded pid is ALIVE: a real loop, or an MSYS pid reused by
    # an unrelated process after a killed run. Tell the operator how to tell them apart.
    fatal "another loop holds $LOCK_DIR (pid $(cat "$LOCK_DIR/pid" 2>/dev/null || echo unknown)).
  If a loop IS running, stop it first. If none is (a stale lock left by a killed run whose
  pid was reused), check with:  ps -p $(cat "$LOCK_DIR/pid" 2>/dev/null || echo PID)
  then recover with:             rm -rf \"$LOCK_DIR\"   and relaunch."
  fi
  # HUP too: closing the PowerShell window must still tear down. taskkill /F cannot be trapped.
  trap on_loop_exit EXIT
  trap 'exit 130' INT HUP
  trap 'exit 143' TERM

  [ -f "$PAUSE_FILE" ] && log "WARNING: a pause request is pending — the loop will idle until --resume"

  preflight_t2_red
  command -v claude >/dev/null 2>&1 || fatal "claude CLI not on PATH"
  command -v make   >/dev/null 2>&1 || fatal "make not on PATH"
  preflight_claude_auth

  START_BRANCH="$(git rev-parse --abbrev-ref HEAD)"
  [ "$START_BRANCH" != "HEAD" ] || fatal "detached HEAD — check out a branch first"
  if [ "$START_BRANCH" = "$DEFAULT_BRANCH" ] && [ "$ALLOW_MAIN" != "1" ]; then
    fatal "refusing to run on '$DEFAULT_BRANCH' (use --allow-main to override)"
  fi

  # Scar 6.2 / 6.7: a dirty tree means the previous run lost work, or the user has
  # edits the loop would sweep into a task commit. Refuse, or checkpoint deliberately.
  if [ -n "$(git status --porcelain)" ]; then
    if [ "$COMMIT_DIRTY" = "1" ]; then
      git add -A && git commit -q -m "chore(loop): checkpoint dirty tree before run" \
        || fatal "startup checkpoint commit failed — halting cleanly, nothing lost"
      log "preflight: committed a dirty tree (--commit-dirty)"
    else
      fatal "working tree not clean (use --commit-dirty to checkpoint it first)"
    fi
  fi

  cursor --verify >/dev/null || fatal "roadmap failed --verify; fix the grammar first"

  if [ "$ACK_UNVERIFIED" != "1" ] && check_unverified_ticks; then
    fatal "roadmap has UNVERIFIED ticks — review them and pass --ack to proceed
  (grep -E '^- \[x\].*AUTO ⚠️ UNVERIFIED' $ROADMAP_FILE)"
  fi

  # Fail fast on the clock flags, BEFORE the multi-minute baseline seed. Defaulting an
  # unparseable stop time to "stop now" would silently reproduce the bug this replaced.
  clock --next-stop "$STOP_AT" >/dev/null \
    || fatal "unparseable --stop-at '$STOP_AT' (want HH:MM[:SS], or 'none' to disable)"
  [ -z "$START_AT" ] || clock --next-stop "$START_AT" >/dev/null \
    || fatal "unparseable --start-at '$START_AT' (want HH:MM[:SS])"

  if [ "$WITH_SERVICES" = "1" ]; then
    if compat_services_up "$SERVICES_HEALTH_TIMEOUT"; then
      log "preflight: services healthy (dev Neo4j)"
    else
      # Never red: an unreachable daemon is infrastructure, not a code regression.
      log "preflight: dev Neo4j unavailable (not red: T2 uses the eval stack's own)"
    fi
  fi
  compat_ollama_ready && log "preflight: ollama reachable" || log "preflight: ollama not reachable (fine unless a live task runs)"
  # The slow gate and the live-check tasks rebuild the eval stack (scripts/eval_stack_at.sh).
  # Without Docker the first slow gate would freeze landings, so refuse now (DEC-387).
  if [ "$DRY_RUN" != "1" ]; then
    compat_start_docker 180 || fatal "docker is not running and did not start: the slow gate (T2) needs it"
    log "preflight: docker reachable"
  fi

  log "preflight OK | branch=$START_BRANCH model=$MODEL push=$PUSH_ENABLED services=$WITH_SERVICES"
  log "queue: $(cursor --status | tail -1)"
  report_deferred start
}

# T0B.2: flagged tasks are never dispatched, so say out loud which ones wait on a human —
# at startup (log only, so the tree stays clean) and at the end (into the morning report,
# before checkpoint_reports commits it). A report, not a gate: never fails the run.
report_deferred() {
  local when="$1" out rc=0
  out="$(cursor --audit-deferred 2>&1)" || rc=$?
  if [ "$rc" -eq 0 ]; then log "deferred work ($when): none"; return 0; fi
  log "deferred work ($when): $(printf '%s\n' "$out" | tail -1) — the loop will NOT do these"
  printf '%s\n' "$out" | grep -v '^    ' | grep -v '^DEFERRED_TOTAL=' \
    | while IFS= read -r row; do log "  $row"; done
  if [ "$when" = "end" ]; then
    flag_for_human "deferred tasks the loop skipped (standing debt)" \
      "$(printf '%s\n\n%s' 'Run `make roadmap-audit` to see the line that raised each flag.' "$out")"
  fi
  return 0
}

# T2.4 / DEC-280(a): play the scripted demo live at the end of the night, into the morning
# report next to the deferred-work audit. A report, never a gate — it cannot fail a task,
# touch the red-commit count, or stop the run, and always returns 0. It rebuilds the ISOLATED
# eval stack at HEAD (eval_stack_at.sh --reset), reseeds, and runs `make demo-run-live`.
# make exits 2 on any recipe failure, so the verdict is read from the DEMO_LIVE= line, not rc.
DEMO_LIVE_TIMEOUT_SECS="${DEMO_LIVE_TIMEOUT_SECS:-2700}"
report_demo_live() {
  local logfile rc=0 sha verdict
  if [ "$DRY_RUN" = "1" ]; then log "demo-run-live: skipped (dry run)"; return 0; fi
  if ! docker info >/dev/null 2>&1; then
    log "demo-run-live: stack unavailable (docker not reachable) — not run"; return 0
  fi
  if ! compat_gpu_lock_wait npcsystem-demo-live "$GPU_LOCK_WAIT_SECS"; then
    log "demo-run-live: GPU busy for ${GPU_LOCK_WAIT_SECS}s (holder: $(cat "$GPU_LOCK_DIR/owner" 2>/dev/null)) — not run"
    return 0
  fi
  logfile="$LOOP_LOG_DIR/demo-run-live-$(date +%Y%m%d-%H%M%S).log"
  sha="$(git -C "$REPO_ROOT" rev-parse --short HEAD)"
  compat_run_timeout "$DEMO_LIVE_TIMEOUT_SECS" "$logfile" bash -c "
    cd '$REPO_ROOT' || exit 2
    { bash scripts/eval_stack_at.sh HEAD --reset && make --no-print-directory eval-stack-seed; } \
      || { echo 'DEMO_LIVE=STACK_UNAVAILABLE reason=eval-stack rebuild or seed failed'; exit 2; }
    make --no-print-directory demo-run-live ARGS='--expect-sha $sha'" || rc=$?
  verdict="$(grep '^DEMO_LIVE=' "$logfile" 2>/dev/null | tail -1)"
  case "$verdict" in
    DEMO_LIVE=PASS*)              log "demo-run-live: $verdict" ;;
    DEMO_LIVE=STACK_UNAVAILABLE*) log "demo-run-live: stack unavailable — $verdict (log: $logfile)" ;;
    *)
      [ "$rc" -eq 124 ] && verdict="timed out after ${DEMO_LIVE_TIMEOUT_SECS}s"
      flag_for_human "live demo broke (make demo-run-live @ $sha)" \
        "$(printf '%s\n\nLog: %s\n\n%s' "${verdict:-no DEMO_LIVE verdict line (rc=$rc)}" "$logfile" \
           "$(grep -v 'HTTP Request' "$logfile" 2>/dev/null | tail -15)")" ;;
  esac
  compat_gpu_free
  return 0
}

# ======================================================================================
# clocks
# ======================================================================================
wait_until_start() {
  [ -n "$START_AT" ] || return 0
  local now target delta
  now="$(date +%s)"
  target="$(clock --next-stop "$START_AT")" || return 0
  [ -n "$target" ] || return 0
  delta=$((target - now))
  log "sleeping ${delta}s until $(clock --describe "$target") before starting work"
  sleep "$delta"
}

resolve_stop_deadline() {
  # Resolved ONCE, and only after wait_until_start returns, so --start-at 09:00 gets a
  # deadline of 08:00 TOMORROW rather than one that has already passed.
  STOP_EPOCH="$(clock --next-stop "$STOP_AT")"
  if [ -n "$STOP_EPOCH" ]; then
    log "stop deadline: $(clock --describe "$STOP_EPOCH") — new work will not START past it"
  else
    log "stop deadline: disabled (--stop-at $STOP_AT) — running until the queue drains"
  fi
}

wait_while_paused() {
  # Called before each task. Idles while the operator's pause request exists, writing the
  # ack so --pause-status can say it is safe to disconnect. Never interrupts running work.
  [ -f "$PAUSE_FILE" ] || return 0
  local started last_beat now
  started="$(date +%s)"; last_beat="$started"
  touch "$PAUSE_ACK_FILE"
  log "PAUSED — idle until: bash scripts/expand_loop.sh --resume"
  while [ -f "$PAUSE_FILE" ]; do
    sleep "$PAUSE_POLL_SECS"
    now="$(date +%s)"
    if [ $((now - last_beat)) -ge "$PAUSE_HEARTBEAT_SECS" ]; then
      log "still paused ($((now - started))s)"; last_beat="$now"
    fi
  done
  rm -f "$PAUSE_ACK_FILE"
  log "RESUMED after $(( $(date +%s) - started ))s"
}

past_stop_deadline() {
  # Compares two absolute epochs, so it is immune to the time-of-day ambiguity that made
  # the old guard exit a 13:21 run instantly. Never interrupts work already running.
  [ -n "$STOP_EPOCH" ] || return 1
  [ "$(date +%s)" -ge "$STOP_EPOCH" ]
}

# ======================================================================================
# reports (scar 6.8 — uncommitted reports trip the NEXT task's clean-tree gate)
# ======================================================================================
flag_for_human() {
  # Workers flag concurrently into one report. Each entry is written whole, under a mkdir
  # lock: separate appends from several processes interleave their lines. A lock left by a
  # killed writer is waited out for ~10 s, then ignored — a flag is never dropped.
  local title="$1" detail="$2" lock="$HUMAN_VERIFICATION_FILE.lock" tries=0 entry
  mkdir -p "$(dirname "$HUMAN_VERIFICATION_FILE")"
  entry="$(printf '\n## %s — %s\n\n%s' "$(TIMESTAMP)" "$title" "$detail")"
  until mkdir "$lock" 2>/dev/null; do
    tries=$((tries + 1)); [ "$tries" -ge 100 ] && { lock=""; break; }
    sleep 0.1
  done
  printf '%s\n' "$entry" >> "$HUMAN_VERIFICATION_FILE"
  [ -n "$lock" ] && rmdir "$lock" 2>/dev/null
  log "FLAGGED FOR HUMAN: $title"
}

checkpoint_reports() {
  # Report files now live under overnight_logs/ (gitignored). Stage ROADMAP.md only.
  local changed
  changed="$(git status --porcelain -- "$HARNESS_DIR/ROADMAP.md" 2>/dev/null)"
  [ -n "$changed" ] || return 0
  git add -- "$HARNESS_DIR/ROADMAP.md" >/dev/null 2>&1 || true
  git commit -q -m "chore(loop): checkpoint roadmap" >/dev/null 2>&1 || true
  log "checkpointed roadmap"
}

# ======================================================================================
# claude sessions
# ======================================================================================
run_claude_session() {
  # Usage: run_claude_session <logfile> <timeout> <model> <prompt-file> [<session-args>]
  # The prompt goes in on stdin: as an argument, Git Bash rewrites a leading slash into a path.
  # <session-args> is "--session-id <uuid>" for a task, "--resume <uuid>" for its resume.
  local logfile="$1" timeout="$2" model="$3" prompt="$4" session_args="${5:-}" rc=0
  if [ "$DRY_RUN" = "1" ]; then
    echo "DRY-RUN: would run claude with the prompt in $prompt" > "$logfile"
    echo "AUTO_STATUS: DRY_RUN" >> "$logfile"
    return 0
  fi
  # shellcheck disable=SC2086
  COMPAT_STDIN="$prompt" compat_run_timeout "$timeout" "$logfile" \
    claude -p --model "$model" "${CLAUDE_LEAN_ARGS[@]}" $session_args $CLAUDE_PERMISSION_ARGS --disallowedTools 'Bash(git stash:*)'
  rc=$?
  [ "$rc" -eq 124 ] && log "session TIMED OUT after ${timeout}s (tree reaped)"
  return "$rc"
}

read_status_token() {
  # Scar 6.9: the token must be BARE on its own line. Backticked tokens are ignored
  # here deliberately, so a malformed skill surfaces as "no token" rather than silently
  # reading as a halt.
  grep -aoE '^AUTO_STATUS: [A-Z_]+( .*)?$' "$1" 2>/dev/null | tail -1 | sed 's/^AUTO_STATUS: //'
}

# A random version-4 UUID for `claude --session-id` (verified in `claude --help`, 2.1.191:
# "--session-id <uuid>  Use a specific session ID for the conversation (must be a valid
# UUID)"). Pure bash: Git Bash has no /proc/sys/kernel/random/uuid and no uuidgen.
new_session_id() {
  printf '%04x%04x-%04x-4%03x-%x%03x-%04x%04x%04x\n' "$RANDOM" "$RANDOM" "$RANDOM" \
    $((RANDOM & 0xfff)) $((8 + RANDOM % 4)) $((RANDOM & 0xfff)) "$RANDOM" "$RANDOM" "$RANDOM"
}

command_body() {
  # Usage: command_body <name>. A .claude/commands file without its YAML frontmatter.
  awk 'NR == 1 && /^---/ { skip = 1; next } skip && /^---/ { skip = 0; next } !skip' \
    "$REPO_ROOT/.claude/commands/$1.md"
}

write_task_prompt() {
  # Usage: write_task_prompt <phase> <task> <file>. The whole prompt: contract, then the sprint
  # goal, phase intro and this one task, then why the last attempt failed (if there was one).
  local brief
  brief="$(cursor --brief "$2")" || return 1
  { command_body expand-linear-next
    printf '\n---\n\n# Your task: %s (phase %s)\n\n%s\n' "$2" "$1" "$brief"
    [ -z "${RETRY_NOTE:-}" ] || printf '\n%s\n' "$RETRY_NOTE"
  } > "$3"
}

write_resume_prompt() {
  # Usage: write_resume_prompt <task> <file> <why the last turn ended>.
  { printf '%s\n\n' "$3"; command_body expand-linear-resume | sed "s/<TASK>/$1/g"; } > "$2"
}

record_usage() {
  # Usage: record_usage <task> <session-id>. Logs calls, context and tokens; never fails a task.
  [ "$DRY_RUN" = "1" ] && return 0
  log "usage $1: $($PY_RUN "$REPO_ROOT/scripts/loop_usage.py" --session "$2" --task "$1" \
    --csv "$LOOP_LOG_DIR/usage.csv" 2>&1 | tail -1)"
}

looks_like_usage_limit() {
  # The CLI's own wording changes: "You've hit your session limit · resets 5:50pm (Zone)" (2026-09-18).
  grep -qaiE 'usage limit reached|approaching your usage limit|hit your [a-z ]*limit|resets (at )?[0-9]|rate.?limit exceeded' "$1" 2>/dev/null
}

usage_reset_sleep_secs() {
  # Seconds until the reset the log names, plus 5 min; USAGE_RESET_SLEEP_SECS when it names none.
  local when now target
  when="$(grep -aoiE 'resets (at )?[^(]*' "$1" 2>/dev/null | tail -1 | sed -E 's/^resets (at )?//I; s/,//g; s/[[:space:]]+$//')"
  now="$(date +%s)"
  target="$( [ -n "$when" ] && date -d "$when" +%s 2>/dev/null )" || { echo "$USAGE_RESET_SLEEP_SECS"; return 0; }
  [ "$target" -le "$now" ] && target=$((target + 86400))
  echo $((target - now + 300))
}

# ISSUE-396: the CLI prints this as its whole output. Only a first line counts, so a worker's
# report that mentions the message is not an expired login.
AUTH_HALT_LINE="HALT: claude auth expired - run claude /login"
is_logged_out() {
  grep -am1 '[^[:space:]]' "$1" 2>/dev/null | grep -qa '^Not logged in'
}

# ISSUE-370: a session whose whole log is the CLI's "Execution error" did no work and is
# transient. Anything else in the log (a traceback, partial output) is not.
is_bare_execution_error() {
  [ "$(tr -d '[:space:]' < "$1" 2>/dev/null)" = "Executionerror" ]
}

# ISSUE-388: the CLI prints only its last message, so a log that is just this line can still
# be a session with work in it. It is continued, not re-run.
is_api_unreachable() {
  [[ "$(tr -d '[:space:]' < "$1" 2>/dev/null)" =~ ^APIError:UnabletoconnecttoAPI(\([A-Za-z]*\))?\.?$ ]]
}

next_transient_wait() {
  # Prints the wait before the next retry, or nothing when every retry is used.
  local waits
  read -ra waits <<< "$TRANSIENT_RETRY_SLEEP_SECS"
  echo "${waits[$TRANSIENT_RETRIES]:-}"
}

# ======================================================================================
# usage limit: wait in this process, then carry on (DEC-379)
# ======================================================================================
# Waiting here, not re-executing, is what keeps --workers, the stop time, the blocked list and
# the attempt counts. The interrupted sessions continue afterwards (resume_interrupted).
LAST_USAGE_WAKE=0
wait_for_usage_reset() {
  # 0 = waited until the reset. 1 = stop the run: the reset is past the stop time, or the limit
  # came back right after the last wait (a misread reset, not real quota; scar 6.3).
  local now secs target
  now="$(date +%s)"
  if [ "$LAST_USAGE_WAKE" -gt 0 ] && [ $((now - LAST_USAGE_WAKE)) -lt "$MIN_SECS_BETWEEN_USAGE_WAITS" ]; then
    flag_for_human "usage limit again right after its reset" \
      "Hit $((now - LAST_USAGE_WAKE))s after the last wait. Interrupted sessions resume at the next launch."
    return 1
  fi
  secs="$(usage_reset_sleep_secs "$LOOP_STATE_DIR/last_usage.log")"
  target=$((now + secs))
  if [ -n "$STOP_EPOCH" ] && [ "$target" -ge "$STOP_EPOCH" ]; then
    log "usage limit: the reset (in ${secs}s) is past the stop time; interrupted sessions resume at the next launch"
    return 1
  fi
  log "usage limit hit — waiting ${secs}s (until the named reset), then continuing the interrupted sessions"
  # Short sleeps against the wall clock: one long sleep overshoots when the machine suspends.
  while now="$(date +%s)"; [ "$now" -lt "$target" ]; do
    sleep $(( target - now < 60 ? target - now : 60 ))
  done
  LAST_USAGE_WAKE="$now"
  log "usage window reset — carrying on"
}

# ======================================================================================
# phase boundary — deterministic bash, no LLM. Never spend a model call on something
# `make` can answer.
# ======================================================================================
run_soft_review() {
  local phase="$1" reviewlog="$LOOP_LOG_DIR/review-$phase-$(date +%s).log"
  [ "$SOFT_REVIEW_ENABLED" = "1" ] || return 0
  [ "$DRY_RUN" = "1" ] && return 0
  log "soft review of phase $phase (model=$REVIEW_MODEL)"
  printf '%s\n' \
"Review ONLY the diff of the commits made for roadmap phase $phase on this branch.
Run: git log --oneline -20 and git diff HEAD~\$(git rev-list --count HEAD ^origin/HEAD 2>/dev/null || echo 1)..HEAD
Report at most 5 concrete findings (correctness, missed edge cases, project-rule
violations from planning/CLAUDE.md). Be terse. Do NOT edit any file." > "$reviewlog.prompt"
  run_claude_session "$reviewlog" "$REVIEW_SESSION_TIMEOUT" "$REVIEW_MODEL" "$reviewlog.prompt"
  {
    echo ""; echo "## $(TIMESTAMP) — phase $phase"; echo ""
    tail -60 "$reviewlog"
  } >> "$SOFT_REVIEW_FILE"
}

check_frozen_paths() {
  # Usage: check_frozen_paths <phase> <task> <before_sha>
  # 0 clean. 5 the session wrote a frozen path: this task is blocked and its commit kept as
  # loop-failed/<task>-frozen for review (DEC-379). 2 it rewrote history: halt the night.
  # Any hit resets HEAD to <before_sha> and flags for human (DEC-316).
  local phase="$1" task="$2" before="$3"
  local hits ancestry_ok=1 reason rc="$TASK_RC_BLOCKED"

  if ! git merge-base --is-ancestor "$before" HEAD 2>/dev/null; then
    ancestry_ok=0
  fi

  hits="$({ git diff --name-only "$before" 2>/dev/null; \
            git ls-files --others --exclude-standard 2>/dev/null; } \
          | grep -E "$TASK_FROZEN_RE" || true)"

  [ -z "$hits" ] && [ "$ancestry_ok" = "1" ] && return 0

  if [ "$ancestry_ok" = "0" ]; then
    rc=2
    reason="history rewritten (before=$before is no longer an ancestor of HEAD)"
    [ -n "$hits" ] && reason="$reason; frozen paths: $hits"
  else
    reason="$hits"
    if [ "$(git rev-parse HEAD)" != "$before" ]; then
      git branch -q -f "loop-failed/$task-frozen" HEAD
      reason="$reason
Its commit is kept on loop-failed/$task-frozen. If the edit is right, land it by hand."
    fi
  fi

  git reset --hard "$before" 2>/dev/null && git clean -fd 2>/dev/null || true
  flag_for_human "frozen path written by $task" "$reason"
  return "$rc"
}

write_night_tag() {
  # Stamps the run's end as a local git tag. Idempotent: -f overwrites a prior tag
  # for the same date so a second run on the same night always moves it to HEAD.
  local tag="loop-night-$(date +%F)"
  [ "$DRY_RUN" = "1" ] && return 0
  git tag -f "$tag" >/dev/null 2>&1 && log "night tag: $tag" \
    || log "WARN: could not write night tag $tag"
}

push_branch() {
  [ "$PUSH_ENABLED" = "1" ] || { log "push disabled — staying local"; return 0; }
  git push origin "$START_BRANCH" 2>&1 | while read -r l; do log "  push: $l"; done
}

# ======================================================================================
# per-task handling
# ======================================================================================
phase_now_complete() {
  # Scar 6.10: ask the ROADMAP, never count tokens.
  cursor --phase-done "$1" >/dev/null 2>&1
}

handle_task_result() {
  # Usage: handle_task_result <phase> <task> <token> <tasklog>. Runs INSIDE a worker, so it
  # only answers; the pool acts (DEC-372): 0 committed, 2 halt, 5 block this task, 7 usage limit.
  local phase="$1" task="$2" token="$3" tasklog="$4"
  case "$token" in
    TASK_COMPLETE|DRY_RUN) return 0 ;;
    HALT*)
      flag_for_human "task $task halted" "${token#HALT }"
      log "task $task halted: ${token#HALT }"
      return "$TASK_RC_BLOCKED" ;;
    "")
      if is_logged_out "$tasklog"; then
        flag_for_human "$AUTH_HALT_LINE" "Task $task was not done. Log: $tasklog"
        log "$AUTH_HALT_LINE"
        return 2
      fi
      looks_like_usage_limit "$tasklog" && { cp "$tasklog" "$LOOP_STATE_DIR/last_usage.log" 2>/dev/null; return "$TASK_RC_USAGE"; }
      flag_for_human "no status token from task $task" \
        "The session ended without a bare AUTO_STATUS line, and so did its one resume
(DEC-361), or a transient failure outlasted every retry (ISSUE-388). Log: $tasklog"
      return "$TASK_RC_BLOCKED" ;;
    *)
      flag_for_human "unknown status token from task $task" "token=$token"
      return "$TASK_RC_BLOCKED" ;;
  esac
}

post_session_checks() {
  # Usage: post_session_checks <phase> <task> <rc> <before_sha> <wt_before>
  # The guards after ANY session of a task (first run or resume): 0 carry on, 2 halt the
  # night, 5 block the task. Re-run after a resume: it can write as much as a fresh session.
  local phase="$1" task="$2" rc="$3" before_sha="$4" wt_before="$5" leaks="" guard_rc=0
  check_frozen_paths "$phase" "$task" "$before_sha" || return $?

  # A task that writes into ANOTHER worktree (the 2026-09-17 T3.2 leak) halts the run. This
  # also trips on your own interactive commits/edits in another worktree during the task.
  # The guard prints one line per changed worktree. A non-zero exit that prints nothing is a
  # crash (Python exits 1 for that too), not a leak (ISSUE-388).
  if [ -s "$wt_before" ]; then
    # shellcheck disable=SC2046
    leaks="$($PY_RUN "$REPO_ROOT/scripts/worktree_guard.py" check "$wt_before" $(guard_ignore_args))" || guard_rc=$?
  fi
  if [ "$guard_rc" -ne 0 ] && [ -z "$leaks" ]; then
    flag_for_human "worktree guard failed after task $task" \
      "It exited $guard_rc without naming a worktree, so this task was not checked for leaks. The run carried on."
  elif [ "$guard_rc" -ne 0 ]; then
    flag_for_human "task $task changed another worktree" \
      "$leaks
If that was your own interactive work, restart the loop. Otherwise the task leaked: its
changes are NOT on $(git rev-parse --abbrev-ref HEAD) — reconcile before resuming."
    log "HALT: task $task changed another worktree"
    return 2
  fi

  if [ "$rc" -eq 124 ]; then
    # The task is too big for one session (DEC-371): block it. Its worktree is reset when
    # the slot takes its next task, so nothing is stashed.
    flag_for_human "task $task timed out" "Killed after ${CLAUDE_TIMEOUT}s; split it (DEC-371)."
    return "$TASK_RC_BLOCKED"
  fi
  return 0
}

run_one_task() {
  # Usage: run_one_task <phase> <task> [<log-suffix>] [<session-to-continue> <base-sha> [<why>]]
  # The suffix marks the retry's log. The last three continue a session that was cut off, by a
  # usage limit unless <why> says otherwise.
  local phase="$1" task="$2" suffix="${3:-}" continue_id="${4:-}"
  local tasklog="$LOOP_LOG_DIR/task-$task$suffix-$(date +%s).log"
  local rc token session_id wait_secs

  local wt_before="$LOOP_STATE_DIR/worktrees-before-$task.json"
  local before_sha
  before_sha="${5:-$(git rev-parse HEAD)}"
  session_id="${continue_id:-$(new_session_id)}"
  LAST_SESSION_ID="$session_id"
  log "--- task $task (phase $phase, session $session_id) -> $tasklog"
  # shellcheck disable=SC2046
  $PY_RUN "$REPO_ROOT/scripts/worktree_guard.py" snapshot $(guard_ignore_args) > "$wt_before" 2>>"$SESSION_LOG" \
    || log "WARNING: worktree snapshot failed — this task runs without the leak guard"
  local session_args="--session-id $session_id"
  if [ -n "$continue_id" ]; then
    session_args="--resume $session_id"
    write_resume_prompt "$task" "$tasklog.prompt" "${6:-The usage limit cut your last turn off. It has reset.}"
  elif ! write_task_prompt "$phase" "$task" "$tasklog.prompt"; then
    flag_for_human "no brief for task $task" "roadmap_cursor.py --brief $task failed; no session was started."
    return "$TASK_RC_BLOCKED"
  fi
  run_claude_session "$tasklog" "$CLAUDE_TIMEOUT" "$MODEL" "$tasklog.prompt" "$session_args"
  rc=$?
  record_usage "$task" "$session_id"
  post_session_checks "$phase" "$task" "$rc" "$before_sha" "$wt_before" || return $?

  token="$(read_status_token "$tasklog")"
  log "status token: '${token:-<none>}'"

  # The interrupted session is gone: its half-done tree means nothing to a new one. Start over.
  if [ -n "$continue_id" ] && [ -z "$token" ] && grep -qa 'No conversation found' "$tasklog"; then
    log "task $task: session $session_id cannot be continued; starting fresh"
    git reset -q --hard "$before_sha" && git clean -q -fd
    run_one_task "$phase" "$task" "$suffix"
    return $?
  fi

  # ISSUE-370, ISSUE-388: wait out a transient failure, longer each time, then block the task.
  if [ -z "$token" ] && { is_bare_execution_error "$tasklog" || is_api_unreachable "$tasklog"; }; then
    wait_secs="$(next_transient_wait)"
    if [ -n "$wait_secs" ]; then
      TRANSIENT_RETRIES=$((TRANSIENT_RETRIES + 1))
      log "task $task: session printed only '$(head -1 "$tasklog")'; retry $TRANSIENT_RETRIES in ${wait_secs}s"
      sleep "$wait_secs"
      if is_api_unreachable "$tasklog"; then
        run_one_task "$phase" "$task" "-retry" "$session_id" "$before_sha" \
          "The API was unreachable and cut your last turn off."
      else
        run_one_task "$phase" "$task" "-retry"
      fi
      return $?
    fi
  # DEC-361: resume the same session once. Never for a usage limit (its own restart path), an
  # expired login (halts the night) or a transient failure (handled above).
  elif [ -z "$token" ] && ! looks_like_usage_limit "$tasklog" && ! is_logged_out "$tasklog"; then
    tasklog="$LOOP_LOG_DIR/task-$task$suffix-resume-$(date +%s).log"
    log "task $task: no status token; resuming session $session_id once -> $tasklog"
    write_resume_prompt "$task" "$tasklog.prompt" "Your last turn ended without a status token."
    run_claude_session "$tasklog" "$CLAUDE_TIMEOUT" "$MODEL" "$tasklog.prompt" "--resume $session_id"
    rc=$?
    record_usage "$task" "$session_id"
    post_session_checks "$phase" "$task" "$rc" "$before_sha" "$wt_before" || return $?
    token="$(read_status_token "$tasklog")"
    log "status token after resume: '${token:-<none>}'"
  fi
  handle_task_result "$phase" "$task" "$token" "$tasklog"
}

owner_run_gate() {
  # Usage: owner_run_gate <task>  -> 0 dispatch, 3 owner run needed (clean stop), 2 halt.
  # DEC-361. Deterministic and before any session: the cursor reads the task's Owner-run:
  # line and checks every evidence file exists and is tracked. A failing CHECK halts rather
  # than dispatches: a session must never get a task whose evidence it might go and make.
  local task="$1" out rc=0
  out="$(cursor --owner-run-check "$task" 2>&1)" || rc=$?
  [ "$rc" -eq 0 ] && return 0
  if [ "$rc" -eq 3 ]; then
    printf '%s\n' "$out" | while IFS= read -r line; do log "$line"; done
    flag_for_human "owner run needed before $task" "$out

The loop stopped before spawning a session for $task. Run the command above by hand (it
is not loop work), let its evidence be committed, then relaunch the loop."
    return 3
  fi
  flag_for_human "owner-run check failed for $task" "rc=$rc: $out"
  log "HALT: owner-run check failed for $task (rc=$rc)"
  return 2
}

# ======================================================================================
# main
# ======================================================================================
show_status() {
  # --status: read-only. The roadmap, what could start now, and the pool's branches.
  cursor --status
  echo "--- could start now with $WORKERS worker(s):"
  cursor --ready --slots "$WORKERS"
  echo "--- pool branches (finished work ends in a Loop-Status: TASK_COMPLETE commit):"
  git for-each-ref --format='%(refname:short) %(objectname:short) %(subject)' refs/heads/loop/
  pause_ctl status
}

main() {
  preflight
  wait_until_start
  resolve_stop_deadline
  [ "$(cursor --status | tail -1)" ] && log "starting: $(cursor --status | tail -1)"

  run_pool

  report_deferred end
  report_demo_live
  checkpoint_reports
  write_night_tag
  log "=== run finished | tasks=$TASKS_DONE phases=$PHASES_DONE blocked=[${BLOCKED_IDS:-none}] ==="
  log "queue now: $(cursor --status | tail -1)"
  [ -s "$HUMAN_VERIFICATION_FILE" ] && log "REVIEW: $HUMAN_VERIFICATION_FILE"
  return 0
}

# Run only when executed, so tests can `source` this file and call its functions.
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  if [ "$STATUS_ONLY" = "1" ]; then show_status; exit 0; fi
  main
fi
