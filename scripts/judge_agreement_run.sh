#!/usr/bin/env bash
# scripts/judge_agreement_run.sh — the owner-run T31.4 judge-agreement batch (DEC-336).
#
# Usage (from the loop worktree):  make judge-agreement-run
#
# Takes the overnight loop's own lock (planning/.loop-state/loop.lock) with the loop's own
# compat_lock_acquire, so this refuses to start while a loop runs and the loop refuses to
# start while this runs. The pid in the lock is this shell's MSYS pid — the form the loop's
# `kill -0` liveness check understands (a Python os.getpid() would read as stale to it).
# The lock is released on every exit, Ctrl-C included. All logic is in
# evals/judge_agreement_run.py; this file only holds the lock around it.
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT" || exit 2
# shellcheck source=scripts/loop_compat.sh
source scripts/loop_compat.sh

LOCK_DIR="${JUDGE_RUN_LOCK_DIR:-$REPO_ROOT/planning/.loop-state/loop.lock}"
if [ -z "${PYTHON:-}" ]; then
  PYTHON=python
  for candidate in .venv/Scripts/python.exe .venv/bin/python; do
    [ -x "$candidate" ] && PYTHON="$candidate" && break
  done
fi
EXIT_LOCKED=3

mkdir -p "$(dirname "$LOCK_DIR")"
if ! compat_lock_acquire "$LOCK_DIR"; then
  echo "FATAL: the overnight loop holds $LOCK_DIR (pid $(cat "$LOCK_DIR/pid" 2>/dev/null || echo unknown))." >&2
  echo "       Stop the loop first. If no loop runs, see OVERNIGHT_LOOP.md 'Stale lock recovery'." >&2
  exit "$EXIT_LOCKED"
fi
trap 'compat_lock_release "$LOCK_DIR"' EXIT
trap 'exit 130' INT TERM

compat_force_utf8
export JUDGE_RUN_LOCK_HELD=1
# mixtral:8x7b runs mostly on CPU here (~1.5 min/record); the 30 s default would time out.
export JUDGE_TIMEOUT_SECONDS="${JUDGE_TIMEOUT_SECONDS:-600}"
PYTHONPATH=evals "$PYTHON" evals/judge_agreement_run.py "$@"
