#!/usr/bin/env bash
# ==============================================================================
# project-harness/audit-2026-11/run_audit.sh -- the unattended multi-night audit runner.
# ==============================================================================
# Git Bash only (C:\Program Files\Git\bin\bash.exe; bare `bash` from PowerShell is WSL).
#
#   bash run_audit.sh                    Part 1: stages 0-5, then stops at OWNER_DECISIONS_2026-11.md
#   bash run_audit.sh                    ...re-run the SAME command after any crash/limit/reboot: resumes
#   bash run_audit.sh --stage roadmap    Part 2: stage 6 only (refuses until stage 5 is done + answered)
#   bash run_audit.sh --dry-run          print manifest, waves and resolved commands; touches nothing
#   bash run_audit.sh --only S0-freeze,S1-measure,D14   run just those agents (smoke tests)
#   AUDIT_PARALLEL=3 bash run_audit.sh   knobs: see "config" below
#
# DESIGN INVARIANT (same as scripts/expand_loop.sh): an agent is DONE exactly when its output
# files exist AND pass validate.py. There is no cursor and no run-state to reconcile; kill this
# at any instant and the next launch derives everything from the files. state/ holds only retry
# counts, flags and run facts.
#
# FREEZE MODE: main tree + guard (README explains why a worktree was not used). Before every
# batch HEAD and branch must equal the frozen ones and the tree outside this folder must be clean.
# Do not commit, switch branch or edit files in this checkout while Part 1 runs.
# ==============================================================================
set -uo pipefail

AUDIT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(git -C "$AUDIT_DIR" rev-parse --show-toplevel 2>/dev/null)" || { echo "FATAL: not in a git repo" >&2; exit 1; }
cd "$REPO_ROOT" || exit 1
AUDIT_REL="project-harness/audit-2026-11"
# shellcheck source=lib/compat.sh
source "$AUDIT_DIR/lib/compat.sh"

# --- config (env overrides) --------------------------------------------------------------
AUDIT_PARALLEL="${AUDIT_PARALLEL:-2}"                    # concurrent claude sessions
AUDIT_MODEL="${AUDIT_MODEL:-sonnet}"                     # owner decision 2: every agent is sonnet
AUDIT_CLAUDE_CMD="${AUDIT_CLAUDE_CMD:-claude}"           # tests substitute a dummy agent here
AUDIT_TIMEOUT_MIN="${AUDIT_TIMEOUT_MIN:-}"               # overrides the manifest's per-agent timeout
AUDIT_MAX_LIMIT_RESTARTS="${AUDIT_MAX_LIMIT_RESTARTS:-6}" # usage-limit sleeps per invocation
AUDIT_MIN_LIMIT_GAP_SECS="${AUDIT_MIN_LIMIT_GAP_SECS:-300}"
AUDIT_USAGE_SLEEP_SECS="${AUDIT_USAGE_SLEEP_SECS:-18000}" # used when the message names no reset time
AUDIT_MAX_WALL_SECS="${AUDIT_MAX_WALL_SECS:-216000}"     # 60 h per invocation
AUDIT_MAX_CONSEC_FAILS="${AUDIT_MAX_CONSEC_FAILS:-4}"    # non-limit failures in a row
AUDIT_MEASURE_TIMEOUT_SECS="${AUDIT_MEASURE_TIMEOUT_SECS:-14400}"
# Same permission args as scripts/expand_loop.sh: unattended sessions cannot answer prompts.
CLAUDE_PERMISSION_ARGS="${CLAUDE_PERMISSION_ARGS:---dangerously-skip-permissions}"

MODE=part1; DRY=0; ONLY=""; NO_SLEEP=0
while [ $# -gt 0 ]; do
  case "$1" in
    --stage)     [ "${2:-}" = "roadmap" ] || { echo "only '--stage roadmap' exists" >&2; exit 2; }; MODE=roadmap; shift 2 ;;
    --dry-run)   DRY=1; shift ;;
    --only)      ONLY="${2:-}"; shift 2 ;;
    --parallel)  AUDIT_PARALLEL="${2:-2}"; shift 2 ;;
    --no-sleep)  NO_SLEEP=1; shift ;;
    -h|--help)   awk 'NR==1{next} !/^#/{exit} {sub(/^# ?/,""); print}' "$0"; exit 0 ;;
    *) echo "unknown flag: $1" >&2; exit 2 ;;
  esac
done

if [ -x "$REPO_ROOT/.venv/Scripts/python.exe" ]; then PY="$REPO_ROOT/.venv/Scripts/python.exe"
elif [ -x "$REPO_ROOT/.venv/bin/python" ]; then PY="$REPO_ROOT/.venv/bin/python"
else PY=python; fi
T() { "$PY" "$AUDIT_DIR/tools.py" "$@"; }
V() { "$PY" "$AUDIT_DIR/validate.py" "$@"; }
J() { "$PY" -c "import json,sys;print(json.load(open(sys.argv[1])).get(sys.argv[2],''))" "$@" 2>/dev/null; }
TS() { date '+%Y-%m-%d %H:%M:%S'; }
log() { echo "[$(TS)] $*"; }
fatal() { log "FATAL: $*"; exit 1; }

if [ "$MODE" = "roadmap" ]; then MIN_STAGE=6; MAX_STAGE=6; else MIN_STAGE=0; MAX_STAGE=5; fi

# Paths the fence excludes: the audit folder always; stage 6 may also edit these three ledgers.
EXCL=(":(exclude)$AUDIT_REL")
if [ "$MODE" = "roadmap" ]; then
  EXCL+=(":(exclude)project-harness/ROADMAP.md" ":(exclude)project-harness/DECISIONS.md" ":(exclude)project-harness/ISSUES.md")
fi
RUNNER_PATHS=("$AUDIT_REL/run_audit.sh" "$AUDIT_REL/validate.py" "$AUDIT_REL/tools.py" "$AUDIT_REL/measure.py"
              "$AUDIT_REL/manifest.tsv" "$AUDIT_REL/finding.schema.json" "$AUDIT_REL/RUBRIC.md"
              "$AUDIT_REL/lib" "$AUDIT_REL/prompts")

col() { awk -F'\t' -v id="$1" -v c="$2" '$1==id{print $c}' "$AUDIT_DIR/manifest.tsv"; }  # 2 stage 3 shard 4 prompt 5 deps 6 timeout

# ======================================================================================
# dry run: read-only
# ======================================================================================
dry_run() {
  echo "== audit-2026-11 dry run (mode=$MODE, parallel=$AUDIT_PARALLEL, model=$AUDIT_MODEL) =="
  echo "repo=$REPO_ROOT  branch=$(git rev-parse --abbrev-ref HEAD)  HEAD=$(git rev-parse --short HEAD)"
  echo "python=$PY"
  [ -e "$REPO_ROOT/project-harness/.loop-state/loop.lock" ] && echo "WARNING: overnight loop lock present -- a real run would refuse"
  command -v "${AUDIT_CLAUDE_CMD%% *}" >/dev/null 2>&1 && echo "claude: $(command -v "${AUDIT_CLAUDE_CMD%% *}")" || echo "WARNING: $AUDIT_CLAUDE_CMD not on PATH"
  echo; echo "== manifest (run order) =="; column -t -s "$(printf '\t')" "$AUDIT_DIR/manifest.tsv" | cut -c1-110
  echo; echo "== dependency waves =="; T plan
  echo; echo "== resolved commands =="
  echo "stage 1 : $PY $AUDIT_REL/measure.py            (timeout ${AUDIT_MEASURE_TIMEOUT_SECS}s, no LLM)"
  echo "agent   : $AUDIT_CLAUDE_CMD -p \"Read <prompt.md> ...\" --model $AUDIT_MODEL --output-format stream-json --verbose $CLAUDE_PERMISSION_ARGS"
  echo "          cwd=$REPO_ROOT  ECC_DISABLED_HOOKS=session:start,stop:session-end"
  echo "          prompt = prompts/_common.md + the agent's prompt, rendered to logs/<id>.prompt.md"
  echo "per-agent timeout (min):"
  tail -n +2 "$AUDIT_DIR/manifest.tsv" | awk -F'\t' -v o="$AUDIT_TIMEOUT_MIN" '$4!="@runner"{printf "  %-28s %s\n",$1,(o==""?$6:o)}' | head -60
  echo; echo "== guards =="
  echo "max limit restarts=$AUDIT_MAX_LIMIT_RESTARTS  min gap=${AUDIT_MIN_LIMIT_GAP_SECS}s  wall cap=${AUDIT_MAX_WALL_SECS}s  consecutive-failure cap=$AUDIT_MAX_CONSEC_FAILS  fallback sleep=${AUDIT_USAGE_SLEEP_SECS}s"
  echo "(dry run wrote nothing)"
}
if [ "$DRY" = "1" ]; then dry_run; exit 0; fi

# ======================================================================================
# preflight
# ======================================================================================
mkdir -p "$AUDIT_DIR/logs" "$AUDIT_DIR/state"
exec > >(tee -a "$AUDIT_DIR/logs/runner.log") 2>&1
compat_force_utf8
# Task sessions must not inherit the interactive session's summary hooks (see expand_loop.sh).
export ECC_DISABLED_HOOKS="${ECC_DISABLED_HOOKS:+$ECC_DISABLED_HOOKS,}session:start,stop:session-end"

[ -e "$REPO_ROOT/project-harness/.loop-state/loop.lock" ] && fatal "the overnight loop holds project-harness/.loop-state/loop.lock. Stop it first; the audit and the loop must not run together."
command -v "${AUDIT_CLAUDE_CMD%% *}" >/dev/null 2>&1 || fatal "$AUDIT_CLAUDE_CMD not on PATH"
command -v make >/dev/null 2>&1 || fatal "make not on PATH"
LOCK_DIR="$AUDIT_DIR/state/run.lock"
compat_lock_acquire "$LOCK_DIR" || fatal "another audit runner holds $LOCK_DIR (pid $(cat "$LOCK_DIR/pid" 2>/dev/null)). If none is running: rm -rf \"$LOCK_DIR\""
trap 'compat_lock_release "$LOCK_DIR"' EXIT INT TERM
rmdir "$AUDIT_DIR/state/fence.lock" 2>/dev/null  # stale from a killed run

if [ "$MODE" = "part1" ] && [ -z "$ONLY" ] && V S5-report --quiet; then
  log "Part 1 is already COMPLETE. Answer $AUDIT_REL/OWNER_DECISIONS_2026-11.md, then: bash $AUDIT_REL/run_audit.sh --stage roadmap"
  exit 0
fi
if [ "$MODE" = "roadmap" ]; then
  V S5-report --quiet || fatal "stage 5 is not complete (REPORT.md / OWNER_DECISIONS_2026-11.md); run Part 1 first"
  answered="$(grep -cE '^\*\*Answer:\*\*[[:space:]]*[^[:space:]]' "$AUDIT_DIR/OWNER_DECISIONS_2026-11.md")"
  [ "${answered:-0}" -gt 0 ] || fatal "OWNER_DECISIONS_2026-11.md has no answered entries (a blank answer means undecided)"
  log "stage 6: $answered answered decisions found"
fi

PROTECT=0
if git diff --quiet HEAD -- "${RUNNER_PATHS[@]}" 2>/dev/null && git ls-files --error-unmatch "$AUDIT_REL/run_audit.sh" >/dev/null 2>&1; then PROTECT=1; fi
START_EPOCH="$(date +%s)"
T reset-running
T runinfo set note "runner started $(TS) (mode $MODE)" >/dev/null
log "audit runner start | mode=$MODE parallel=$AUDIT_PARALLEL model=$AUDIT_MODEL protect_runner=$PROTECT only=${ONLY:-all}"

# ======================================================================================
# freeze + guards + fence
# ======================================================================================
outside_dirty() { git status --porcelain --untracked-files=all -- . "${EXCL[@]}" 2>/dev/null; }

do_freeze() {
  [ -z "$(outside_dirty)" ] || { log "tree outside $AUDIT_REL is dirty:"; outside_dirty; fatal "cannot freeze a dirty tree; commit or stash first"; }
  local sha br
  sha="$(git rev-parse HEAD)"; br="$(git rev-parse --abbrev-ref HEAD)"
  printf '{"sha":"%s","branch":"%s","mode":"main-tree-guard","at":"%s"}\n' "$sha" "$br" "$(TS)" > "$AUDIT_DIR/state/frozen.json"
  log "stage 0: frozen at $sha on $br (main tree + guard)"
}

guard_tree() {
  local f="$AUDIT_DIR/state/frozen.json" fsha fbr
  [ -f "$f" ] || return 0
  fsha="$(J "$f" sha)"; fbr="$(J "$f" branch)"
  if [ "$MODE" = "part1" ]; then
    [ "$(git rev-parse HEAD)" = "$fsha" ] || { log "GUARD: HEAD moved from frozen $fsha to $(git rev-parse HEAD)"; return 1; }
    [ "$(git rev-parse --abbrev-ref HEAD)" = "$fbr" ] || { log "GUARD: branch changed from $fbr"; return 1; }
  fi
  if [ -n "$(outside_dirty)" ]; then log "GUARD: tree outside $AUDIT_REL is dirty:"; outside_dirty; return 1; fi
  return 0
}

fence_check() {
  # After every agent, under a lock (agents run in parallel). 0 = clean, 1 = violation (restored).
  local id="$1" dirty rc=0 spins=0
  until mkdir "$AUDIT_DIR/state/fence.lock" 2>/dev/null; do sleep 1; spins=$((spins + 1)); [ "$spins" -gt 120 ] && break; done
  dirty="$(outside_dirty)"
  if [ -n "$dirty" ]; then
    { echo "FENCE VIOLATION by $id at $(TS)"; echo "$dirty"; echo; git diff HEAD -- . "${EXCL[@]}"; } > "$AUDIT_DIR/logs/$id.fence.diff" 2>&1
    git reset -q 2>/dev/null
    git checkout -q -- . "${EXCL[@]}" 2>/dev/null
    git clean -fdq -- . "${EXCL[@]}" 2>/dev/null
    log "FENCE: $id wrote outside $AUDIT_REL; diff saved to logs/$id.fence.diff and the tree restored"
    rc=1
  fi
  if [ "$PROTECT" = "1" ] && ! git diff --quiet HEAD -- "${RUNNER_PATHS[@]}" 2>/dev/null; then
    git diff HEAD -- "${RUNNER_PATHS[@]}" >> "$AUDIT_DIR/logs/$id.fence.diff"
    git checkout -q HEAD -- "${RUNNER_PATHS[@]}" 2>/dev/null
    log "FENCE: $id modified runner files; restored"
    rc=1
  fi
  rmdir "$AUDIT_DIR/state/fence.lock" 2>/dev/null
  return "$rc"
}

# ======================================================================================
# one agent (runs in a background subshell; reports through logs/<id>.result)
# ======================================================================================
agent_timeout_secs() {
  local m="${AUDIT_TIMEOUT_MIN:-$(col "$1" 6)}"
  echo $(( ${m:-60} * 60 ))
}

run_agent() {
  local id="$1" stage secs prompt log_f rc=0 result fence=0 hits
  stage="$(col "$id" 2)"; secs="$(agent_timeout_secs "$id")"
  prompt="$(T render "$id")" || { echo "FAIL could not render prompt" > "$AUDIT_DIR/logs/$id.result"; return; }
  log_f="$AUDIT_DIR/logs/$id.$(date +%Y%m%d-%H%M%S).log"
  T runinfo set "started_$id" "$(TS)" >/dev/null
  T running "$id" on
  log "start $id (stage $stage, timeout ${secs}s) -> ${log_f#"$REPO_ROOT"/}"
  # shellcheck disable=SC2086
  compat_run_timeout "$secs" "$log_f" $AUDIT_CLAUDE_CMD -p \
    "Read $AUDIT_REL/logs/$id.prompt.md in full and carry out every instruction in it. There is no human to ask: never ask questions, decide and continue." \
    --model "$AUDIT_MODEL" --output-format stream-json --verbose $CLAUDE_PERMISSION_ARGS
  rc=$?
  fence_check "$id" || fence=1
  if V "$id" --quiet; then result="OK"
  elif [ "$rc" -eq 124 ]; then result="FAIL timeout after ${secs}s"
  elif T is-limit "$log_f"; then result="LIMIT"
  else result="FAIL rc=$rc $(V "$id" 2>&1 | head -1 | cut -c1-200)"; fi
  [ "$fence" = "1" ] && T mark "$id" fence
  [ "$result" = "OK" ] && T apply-flags "$id"
  if [ "$stage" -le 3 ] && [ "$stage" -ge 2 ]; then
    hits="$(T blind-check "$log_f" 2>/dev/null)"
    if [ -n "$hits" ]; then echo "$hits" > "$AUDIT_DIR/logs/$id.blind.txt"; T mark "$id" blind; log "BLIND: $id read banned files (see logs/$id.blind.txt)"; fi
  fi
  T running "$id" off
  echo "$result" > "$AUDIT_DIR/logs/$id.result"
  echo "$log_f" > "$AUDIT_DIR/logs/$id.lastlog"
  log "end   $id -> $result"
}

# ======================================================================================
# runner-internal stages
# ======================================================================================
run_measure() {
  local logf="$AUDIT_DIR/logs/S1-measure.$(date +%Y%m%d-%H%M%S).log"
  log "stage 1: measuring (no LLM) -> ${logf#"$REPO_ROOT"/}"
  compat_run_timeout "$AUDIT_MEASURE_TIMEOUT_SECS" "$logf" "$PY" "$AUDIT_DIR/measure.py"
  local rc=$?
  tail -n 20 "$logf" | while IFS= read -r l; do log "  $l"; done
  fence_check "S1-measure" || T mark "S1-measure" fence
  if V S1-measure --quiet; then return 0; fi
  T fail S1-measure "measure.py rc=$rc"; return 1
}

stage6_after() {
  # The runner, not the agent, verifies and commits stage 6. Failure restores the ledgers.
  log "stage 6: verifying roadmap grammar and ledger ids"
  if make roadmap-verify >"$AUDIT_DIR/logs/S6.verify.log" 2>&1 && make check-ledger-ids >>"$AUDIT_DIR/logs/S6.verify.log" 2>&1; then
    git add project-harness/ROADMAP.md project-harness/DECISIONS.md project-harness/ISSUES.md "$AUDIT_REL" 2>/dev/null
    git commit -q -m "docs(roadmap): merge audit-2026-11 sprints" && log "stage 6: committed $(git rev-parse --short HEAD)"
    return 0
  fi
  log "stage 6: roadmap-verify / check-ledger-ids FAILED; restoring the ledgers"
  tail -n 15 "$AUDIT_DIR/logs/S6.verify.log"
  stage6_restore
  return 1
}

stage6_restore() {
  # Any unsuccessful stage-6 attempt (verify failure, timeout, crash, usage limit) leaves
  # half-edited ledgers; a retry must start from the committed ones or it duplicates entries.
  git checkout -q -- project-harness/ROADMAP.md project-harness/DECISIONS.md project-harness/ISSUES.md
  rm -f "$AUDIT_DIR/roadmap/STAGE6.md"
  log "stage 6: ledgers restored to HEAD"
}

# ======================================================================================
# usage limits (guards ported from scripts/expand_loop.sh scar 6.3)
# ======================================================================================
LIMIT_RESTARTS=0
handle_limit() {
  local id="$1" logf now last_ts last_done done_now secs
  logf="$(cat "$AUDIT_DIR/logs/$id.lastlog" 2>/dev/null)"
  now="$(date +%s)"
  done_now="$(T count-done)"
  last_ts="$(T runinfo get last_limit_ts)"; last_ts="${last_ts:-0}"
  last_done="$(T runinfo get last_limit_done)"; last_done="${last_done:--1}"
  T runinfo set last_limit "$(TS) (agent $id)" >/dev/null
  if [ "$LIMIT_RESTARTS" -ge "$AUDIT_MAX_LIMIT_RESTARTS" ]; then STOP_NOTE="guard: $LIMIT_RESTARTS usage-limit restarts this invocation"; return 1; fi
  if [ "$last_ts" -gt 0 ] && [ $((now - last_ts)) -lt "$AUDIT_MIN_LIMIT_GAP_SECS" ]; then STOP_NOTE="guard: two limit hits ${AUDIT_MIN_LIMIT_GAP_SECS}s apart"; return 1; fi
  if [ "$last_done" = "$done_now" ]; then STOP_NOTE="guard: no agent finished between two limit hits"; return 1; fi
  T runinfo set last_limit_ts "$now" >/dev/null; T runinfo set last_limit_done "$done_now" >/dev/null
  secs="$(T limit-wait "${logf:-/dev/null}")"; secs="${secs:-$AUDIT_USAGE_SLEEP_SECS}"
  LIMIT_RESTARTS=$((LIMIT_RESTARTS + 1))
  T runinfo set next_wake "$(date -d "+$secs seconds" '+%Y-%m-%d %H:%M:%S' 2>/dev/null || echo "in ${secs}s")" >/dev/null
  T status
  log "usage limit hit by $id -- sleeping ${secs}s (restart $LIMIT_RESTARTS of $AUDIT_MAX_LIMIT_RESTARTS); not counted as a failure"
  [ "$NO_SLEEP" = "1" ] || sleep "$secs"
  T runinfo set next_wake "" >/dev/null
  return 0
}

# ======================================================================================
# main loop
# ======================================================================================
STOP_NOTE=""; CONSEC_FAILS=0
stop_run() {  # usage: stop_run <exit-code> <note>
  T runinfo set note "STOPPED $(TS): $2" >/dev/null; T status; log "STOP: $2"; exit "$1"
}

main() {
  local line ids id res limit_id="" pids=() p ready_args
  while :; do
    [ $(( $(date +%s) - START_EPOCH )) -gt "$AUDIT_MAX_WALL_SECS" ] && stop_run 6 "wall-clock cap of ${AUDIT_MAX_WALL_SECS}s reached; re-run to resume"
    T status
    ready_args=(ready "$AUDIT_PARALLEL" --min-stage "$MIN_STAGE" --max-stage "$MAX_STAGE")
    [ -n "$ONLY" ] && ready_args+=(--only "$ONLY")
    line="$(T "${ready_args[@]}")"
    case "$line" in
      DONE) break ;;
      BLOCKED*) stop_run 3 "$line" ;;
      WAIT) stop_run 4 "nothing runnable: remaining agents wait on inputs outside this run's scope ($line)" ;;
      IDS*) ids="${line#IDS }" ;;
      *) stop_run 1 "unparseable scheduler output: $line" ;;
    esac
    guard_tree || stop_run 5 "freeze guard tripped; fix the tree and re-run"
    limit_id=""; pids=()

    case "$ids" in
      S0-freeze) do_freeze; continue ;;
      S1-measure) run_measure && CONSEC_FAILS=0 || CONSEC_FAILS=$((CONSEC_FAILS + 1)); [ "$CONSEC_FAILS" -ge "$AUDIT_MAX_CONSEC_FAILS" ] && stop_run 6 "stage 1 keeps failing"; continue ;;
    esac

    for id in $ids; do
      case "$(col "$id" 2)" in 2|3|4|5|6) T inputs "$(col "$id" 2)" ;; esac
      rm -f "$AUDIT_DIR/logs/$id.result"
      ( run_agent "$id" ) &
      pids+=("$!")
    done
    for p in "${pids[@]}"; do wait "$p"; done

    for id in $ids; do
      res="$(cat "$AUDIT_DIR/logs/$id.result" 2>/dev/null || echo 'FAIL runner lost the result')"
      case "$res" in
        OK)
          CONSEC_FAILS=0
          if [ "$(col "$id" 2)" = "6" ]; then stage6_after || { T fail "$id" "roadmap-verify or check-ledger-ids failed"; CONSEC_FAILS=$((CONSEC_FAILS + 1)); }; fi ;;
        LIMIT) limit_id="$id"; [ "$(col "$id" 2)" = "6" ] && stage6_restore ;;
        FAIL*) T fail "$id" "${res#FAIL }"; CONSEC_FAILS=$((CONSEC_FAILS + 1)); log "FAIL $id: ${res#FAIL }"
               [ "$(col "$id" 2)" = "6" ] && stage6_restore ;;
      esac
    done
    [ "$CONSEC_FAILS" -ge "$AUDIT_MAX_CONSEC_FAILS" ] && stop_run 6 "$CONSEC_FAILS consecutive non-limit failures"
    if [ -n "$limit_id" ]; then handle_limit "$limit_id" || stop_run 6 "$STOP_NOTE"; fi
  done

  T status
  if [ "$MODE" = "part1" ] && [ -z "$ONLY" ] && V S5-report --quiet; then
    git add "$AUDIT_REL" >/dev/null 2>&1 && git commit -q -m "docs(audit): audit-2026-11 findings, report and owner decisions" >/dev/null 2>&1 \
      && log "checkpointed audit outputs at $(git rev-parse --short HEAD)"
    T runinfo set note "Part 1 complete $(TS)" >/dev/null; T status
    log "PART 1 COMPLETE. Answer: $AUDIT_REL/OWNER_DECISIONS_2026-11.md   then: bash $AUDIT_REL/run_audit.sh --stage roadmap"
  else
    log "run finished (see STATUS.md)"
  fi
}
main
