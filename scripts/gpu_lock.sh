#!/usr/bin/env bash
# scripts/gpu_lock.sh — the GPU lock shared by every repo on this machine. Sourced by scripts/gpu_run.sh.
#
# One GPU user at a time: NPCSystem's Ollama, AssetLab generation, NpcDemoUnity. A mkdir lock (mkdir is
# atomic) holding the holder's WINDOWS pid, so ../AssetLab (Python), ../NpcDemoUnity (PowerShell) and
# llm_lab/gpu_lock.py read the same lock: same path, same format (DEC-376).
GPU_LOCK_DIR="${GPU_LOCK_DIR:-${LOCALAPPDATA:-$HOME}/hackathons/gpu.lock}"

winpid() {
  # Windows pid for an MSYS pid, or empty.
  cat "/proc/$1/winpid" 2>/dev/null || true
}

winpid_alive() {
  # Doubled slashes: MSYS would rewrite /FI into a Windows path.
  [ -n "$1" ] && tasklist //FI "PID eq $1" //NH 2>/dev/null | grep -qw "$1"
}

gpu_lock_try() {
  # Usage: gpu_lock_try <owner> -> 0 held by this shell now, 1 held by a live process.
  # A lock dir younger than 30 s with no pid yet is being created: held, not stale.
  mkdir -p "$(dirname "$GPU_LOCK_DIR")" 2>/dev/null
  if ! mkdir "$GPU_LOCK_DIR" 2>/dev/null; then
    [ -s "$GPU_LOCK_DIR/pid" ] || [ $(( $(date +%s) - $(stat -c %Y "$GPU_LOCK_DIR" 2>/dev/null || echo 0) )) -ge 30 ] || return 1
    winpid_alive "$(cat "$GPU_LOCK_DIR/pid" 2>/dev/null)" && return 1
    rm -rf "$GPU_LOCK_DIR" 2>/dev/null; mkdir "$GPU_LOCK_DIR" 2>/dev/null || return 1
  fi
  winpid $$ > "$GPU_LOCK_DIR/pid"
  echo "$1" > "$GPU_LOCK_DIR/owner"
}

gpu_lock_wait() {
  # Usage: gpu_lock_wait <owner> <secs> -> 0 acquired within <secs>, 1 not.
  local deadline=$(( $(date +%s) + $2 ))
  until gpu_lock_try "$1"; do
    [ "$(date +%s)" -ge "$deadline" ] && return 1
    sleep 30
  done
}

gpu_lock_release() {
  [ "$(cat "$GPU_LOCK_DIR/pid" 2>/dev/null)" = "$(winpid $$)" ] && rm -rf "$GPU_LOCK_DIR" 2>/dev/null
  return 0
}

gpu_free() {
  # Unload every Ollama model (keep_alive 0) so the VRAM is really free, then release the lock.
  local m
  for m in $(curl -s -m 5 http://127.0.0.1:11434/api/ps 2>/dev/null | grep -o '"name":"[^"]*"' | cut -d'"' -f4); do
    curl -s -m 60 http://127.0.0.1:11434/api/generate -d "{\"model\":\"$m\",\"keep_alive\":0}" >/dev/null 2>&1
  done
  gpu_lock_release
}
