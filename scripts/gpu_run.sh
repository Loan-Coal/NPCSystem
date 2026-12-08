#!/usr/bin/env bash
# scripts/gpu_run.sh — run one command while holding the shared GPU lock (DEC-376).
#
# The GPU fits one model at a time, so everything that uses it takes the same lock: this repo's
# Ollama, AssetLab generation and NpcDemoUnity. The overnight loop takes it by itself; use this
# for GPU work started by hand. Do not use it inside a loop task: the loop already holds the
# lock there, so this would wait for it and then give up.
#
# However the command ends (success, failure, Ctrl-C), every Ollama model is unloaded and the
# lock is released.
#
# Usage: bash scripts/gpu_run.sh [--owner NAME] [--wait SECS] -- CMD...
#   --owner  who holds the lock, shown to anyone waiting   (default npcsystem-gpu-run)
#   --wait   how long to wait for the lock                 (default GPU_LOCK_WAIT_SECS, or 3600)
#
# Exit code: CMD's own; 75 when the lock was not free in time (CMD did not run); 2 bad usage.

# shellcheck source=scripts/loop_compat.sh
source "$(dirname "${BASH_SOURCE[0]}")/loop_compat.sh"

RC_LOCK_BUSY=75

usage() {
  echo "usage: bash scripts/gpu_run.sh [--owner NAME] [--wait SECS] -- CMD..." >&2
  exit 2
}

owner="npcsystem-gpu-run"
wait_secs="${GPU_LOCK_WAIT_SECS:-3600}"
while [ $# -gt 0 ]; do
  case "$1" in
    --owner) [ $# -ge 2 ] || usage; owner="$2"; shift 2 ;;
    --wait)  [ $# -ge 2 ] || usage; wait_secs="$2"; shift 2 ;;
    --)      shift; break ;;
    *)       usage ;;
  esac
done
[ $# -gt 0 ] || usage
[[ "$wait_secs" =~ ^[0-9]+$ ]] || usage

if ! compat_gpu_lock_wait "$owner" "$wait_secs"; then
  echo "gpu_run: GPU still busy after ${wait_secs}s, held by: $(cat "$GPU_LOCK_DIR/owner" 2>/dev/null || echo unknown)" >&2
  exit "$RC_LOCK_BUSY"
fi
# Only after the lock is ours: compat_gpu_free unloads models, whoever is using them.
trap compat_gpu_free EXIT
trap 'exit 130' INT HUP
trap 'exit 143' TERM

"$@"
exit $?
