#!/usr/bin/env bash
# lib/compat.sh -- Git Bash helpers for run_audit.sh, vendored from scripts/loop_compat.sh.
#
# Vendored (not sourced) so the audit runner survives the loop's harness cuts (ROADMAP T22).
# Why each helper exists, measured upstream:
#   - mkdir is the atomic lock on Windows (no flock).
#   - A timed-out `claude` leaves its process tree ALIVE under Git Bash; `timeout` returns 124
#     but the grandchildren keep running. compat_tree_kill reaps via taskkill and verifies.
#   - cp1252 children die on non-ASCII, so force UTF-8.
# Note the doubled slashes in taskkill flags: MSYS rewrites a single leading slash into a path.

COMPAT_POLL_SECS="${COMPAT_POLL_SECS:-5}"
COMPAT_KILL_GRACE_SECS="${COMPAT_KILL_GRACE_SECS:-2}"
COMPAT_RC_TIMEOUT=124

compat_force_utf8() {
  export PYTHONUTF8=1
  export PYTHONIOENCODING=utf-8
  export LC_ALL="${LC_ALL:-C.UTF-8}"
}

compat_lock_acquire() {
  # Usage: compat_lock_acquire <lockdir>  -> 0 acquired, 1 held by a live process.
  local lockdir="$1" other=""
  if mkdir "$lockdir" 2>/dev/null; then echo "$$" > "$lockdir/pid"; return 0; fi
  other="$(cat "$lockdir/pid" 2>/dev/null || true)"
  if [ -n "$other" ] && kill -0 "$other" 2>/dev/null; then return 1; fi
  rm -rf "$lockdir" 2>/dev/null || true
  mkdir "$lockdir" 2>/dev/null || return 1
  echo "$$" > "$lockdir/pid"
}

compat_lock_release() { [ -d "$1" ] && rm -rf "$1" 2>/dev/null; return 0; }

compat_tree_kill() {
  # Usage: compat_tree_kill <msys_pid>  -> 0 reaped and verified dead, 1 survivors.
  local pid="$1" winpid=""
  winpid="$(cat "/proc/$pid/winpid" 2>/dev/null || true)"
  [ -n "$winpid" ] && taskkill //T //F //PID "$winpid" >/dev/null 2>&1
  kill -9 "$pid" 2>/dev/null
  sleep "$COMPAT_KILL_GRACE_SECS"
  kill -0 "$pid" 2>/dev/null && return 1
  return 0
}

compat_run_timeout() {
  # Usage: compat_run_timeout <secs> <logfile> <cmd...>  -> the command's rc, or 124 on timeout.
  local secs="$1"; shift
  local logfile="$1"; shift
  local child waited=0 rc=0
  "$@" >"$logfile" 2>&1 &
  child=$!
  while kill -0 "$child" 2>/dev/null; do
    if [ "$waited" -ge "$secs" ]; then
      compat_tree_kill "$child" || echo "COMPAT: tree kill left survivors for pid $child" >&2
      wait "$child" 2>/dev/null
      return "$COMPAT_RC_TIMEOUT"
    fi
    sleep "$COMPAT_POLL_SECS"
    waited=$((waited + COMPAT_POLL_SECS))
  done
  wait "$child"; rc=$?
  return "$rc"
}
