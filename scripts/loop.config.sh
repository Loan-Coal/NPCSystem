#!/usr/bin/env bash
# scripts/loop.config.sh — every project-specific knob the overnight loop needs.
#
# Sourced by scripts/expand_loop.sh BEFORE its own defaults, so anything set here wins,
# and command-line flags win over both. This file plus scripts/loop_gates.py are the two
# files to edit when the project's shape changes.

# ── layout ────────────────────────────────────────────────────────────────────────────
HARNESS_DIR="${HARNESS_DIR:-planning}"
ROADMAP_FILE="${ROADMAP_FILE:-$REPO_ROOT/$HARNESS_DIR/ROADMAP.md}"
LOOP_STATE_DIR="${LOOP_STATE_DIR:-$REPO_ROOT/$HARNESS_DIR/.loop-state}"
LOOP_LOG_DIR="${LOOP_LOG_DIR:-$REPO_ROOT/$HARNESS_DIR/.loop-logs}"
# Overnight-only records (gitignored via overnight_logs/; not committed).
HUMAN_VERIFICATION_FILE="${HUMAN_VERIFICATION_FILE:-$REPO_ROOT/overnight_logs/human_verification.md}"
SOFT_REVIEW_FILE="${SOFT_REVIEW_FILE:-$REPO_ROOT/overnight_logs/soft_review.md}"

# ── commands ──────────────────────────────────────────────────────────────────────────
PY_RUN="${PY_RUN:-python}"
# Required whenever a task touches demo_game/ (project rule).
GATE_DEMO_CMD="${GATE_DEMO_CMD:-make test-demo}"
# Roadmap grammar doctor.
GATE_ROADMAP_VERIFY_CMD="${GATE_ROADMAP_VERIFY_CMD:-make roadmap-verify}"

# ── git ───────────────────────────────────────────────────────────────────────────────
# 0 = fully local: commits land on the checked-out branch, nothing is pushed.
# Decided 2026-07-31: stay local until a full night has succeeded.
PUSH_ENABLED="${PUSH_ENABLED:-0}"
# The loop commits onto whatever branch is checked out (upstream kit behaviour, and the
# choice made for this repo). ALLOW_MAIN=0 makes it refuse to start on main anyway —
# a guard against forgetting to branch, overridable with --allow-main.
ALLOW_MAIN="${ALLOW_MAIN:-0}"
DEFAULT_BRANCH="${DEFAULT_BRANCH:-main}"

# ── pacing ────────────────────────────────────────────────────────────────────────────
# There is deliberately no timezone knob. Git Bash ships no tzdata, so `TZ=Europe/Paris`
# silently resolved to UTC — as did `TZ=Foo/Bar`, identically, which is how it went
# unnoticed while every log line and the morning guard ran 2h behind local. The loop now
# uses the bare system clock, which is correct, and epoch seconds across the shell/Python
# boundary, which carry no zone at all. Restoring named zones would need `pip install
# tzdata`; do not add the knob back without it.
#
# Resolved at startup to the NEXT occurrence of this time (09:00 start -> 08:00 tomorrow;
# 06:00 start -> 08:00 today). Only stops new work STARTING; never interrupts a running
# task. Set to "none" to disable entirely. See scripts/loop_clock.py.
MORNING_STOP_HOUR_LOCAL="${MORNING_STOP_HOUR_LOCAL:-none}"
# Per-task cap on one implementing claude session (90 min).
CLAUDE_TIMEOUT="${CLAUDE_TIMEOUT:-5400}"
# Cap on the cheap per-phase soft review (10 min).
REVIEW_SESSION_TIMEOUT="${REVIEW_SESSION_TIMEOUT:-600}"
# Cap on the preflight call that checks the claude login (ISSUE-396).
AUTH_PROBE_TIMEOUT_SECS="${AUTH_PROBE_TIMEOUT_SECS:-120}"
# While paused (expand_loop.sh --pause): how often to re-check the request, and how often
# to log a "still paused" heartbeat.
PAUSE_POLL_SECS="${PAUSE_POLL_SECS:-30}"
PAUSE_HEARTBEAT_SECS="${PAUSE_HEARTBEAT_SECS:-600}"
# Waits before each retry of a session that printed only "Execution error" or "Unable to connect
# to API": one retry per number, then the task is blocked (ISSUE-370, ISSUE-388).
TRANSIENT_RETRY_SLEEP_SECS="${TRANSIENT_RETRY_SLEEP_SECS:-60 300 900}"

# ── models ────────────────────────────────────────────────────────────────────────────
# Decided 2026-07-31: pin implementation sessions to Sonnet. Roadmap tasks carry
# explicit RED anchors and Validation lines, so they are well-specified enough that
# Sonnet lands them, and more tasks fit in a night's quota.
MODEL="${MODEL:-sonnet}"
REVIEW_MODEL="${REVIEW_MODEL:-claude-haiku-4-5-20251001}"
EFFORT="${EFFORT:-medium}"
# A lean session (DEC-379, DEC-380): no user plugins or hooks, no MCP servers, no Skill or Agent tool.
# LOOP_SETTINGS drops the user's ~/.claude/rules (--setting-sources does not), the CLI's git guide (the
# worker contract has its own) and its commit attribution (check_commit_msg.py refuses it). First call: 41.5k tokens with none of this, 11.8k with all of it.
LOOP_SETTINGS='{"claudeMdExcludes":["**/.claude/rules/**"],"includeGitInstructions":false,"attribution":{"commit":"","pr":""},"permissions":{"deny":["Bash(git push:*)"]}}'
CLAUDE_LEAN_ARGS=(--setting-sources project,local --strict-mcp-config
                  --tools "Bash,Read,Edit,Write,Glob,Grep" --effort "$EFFORT" --settings "$LOOP_SETTINGS")
# No auto-memory in loop sessions: it costs 3.6k tokens on every call (DEC-380).
export CLAUDE_CODE_DISABLE_AUTO_MEMORY=1

# ── parallel pool (DEC-372) ───────────────────────────────────────────────────────────
# Workers implementing tasks at once, each in its own worktree <repo>-w<k> with its own
# .venv; the integrator lands them one at a time from <repo>-int. 1 = the serial loop.
WORKERS="${WORKERS:-3}"
# pytest-xdist workers per worker's `make` runs: N workers x `auto` oversubscribes the box.
WORKER_PYTEST_WORKERS="${WORKER_PYTEST_WORKERS:-2}"
# The slow tier (make check + test-integration) runs after this many landings and at the end
# of the run, never just because an exclusive task is next (DEC-412).
T2_EVERY="${T2_EVERY:-8}"
# Caps on the two integrator gates; a hung test must not stall the night (rc 124 = red).
T1_TIMEOUT_SECS="${T1_TIMEOUT_SECS:-2700}"
T2_TIMEOUT_SECS="${T2_TIMEOUT_SECS:-5400}"
# How often the driver checks on workers, landings and the slow tier.
POOL_POLL_SECS="${POOL_POLL_SECS:-30}"
# A task whose landing conflicts or whose T1 gate is red is offered again this many times.
MAX_LAND_ATTEMPTS="${MAX_LAND_ATTEMPTS:-2}"
# Up to this many failed tests are rerun alone before a T1 red counts; more is no flake.
MAX_FLAKY_RERUN="${MAX_FLAKY_RERUN:-20}"
# Blocked tasks (halted, no token, scope breach, red after retries) before the night halts.
MAX_BLOCKED_TASKS="${MAX_BLOCKED_TASKS:-4}"
# Sibling worktrees the owner works in while the loop runs (space-separated folder names): the
# leak guard skips them, so a task that writes there by mistake goes unnoticed (DEC-388).
GUARD_IGNORE_NAMES="${GUARD_IGNORE_NAMES-NPCSystem-llm-lab}"
# Interpreter that creates a pool worktree's .venv: the loop worktree's own, which preflight has checked.
# A bare `python` depends on the shell; an Anaconda prompt gave 3.13, which pyproject.toml refuses.
if [ -z "${POOL_BOOTSTRAP_PYTHON:-}" ]; then
  POOL_BOOTSTRAP_PYTHON="$REPO_ROOT/.venv/Scripts/python.exe"
  [ -x "$POOL_BOOTSTRAP_PYTHON" ] || POOL_BOOTSTRAP_PYTHON="$REPO_ROOT/.venv/bin/python"
  [ -x "$POOL_BOOTSTRAP_PYTHON" ] || POOL_BOOTSTRAP_PYTHON="python"
fi

# ── tolerances ────────────────────────────────────────────────────────────────────────
SOFT_REVIEW_ENABLED="${SOFT_REVIEW_ENABLED:-1}"
# Set to 1 (or pass --ack) to skip the between-nights UNVERIFIED-tick refusal.
ACK_UNVERIFIED="${ACK_UNVERIFIED:-0}"

# ── services (--with-services; default OFF) ───────────────────────────────────────────
# When enabled, the dev Neo4j is brought up once at startup. The slow gate does not need it:
# T2 runs the integration tests on the eval stack's own Neo4j (DEC-387).
WITH_SERVICES="${WITH_SERVICES:-0}"
SERVICES_HEALTH_TIMEOUT="${SERVICES_HEALTH_TIMEOUT:-240}"

# ── usage limit (DEC-379) ─────────────────────────────────────────────────────────────
# The loop waits out a limit as often as needed; --stop-at bounds the run. A second limit this
# soon after a wait means the reset time was misread, so the run stops instead of spinning.
MIN_SECS_BETWEEN_USAGE_WAITS="${MIN_SECS_BETWEEN_USAGE_WAITS:-300}"
# Wait when the limit message names no reset time (5 h, one usage window).
USAGE_RESET_SLEEP_SECS="${USAGE_RESET_SLEEP_SECS:-18000}"

# ── shared GPU (loop_compat.sh GPU lock; ../AssetLab generation takes the same lock) ──
# How long the end-of-night live demo waits for a running generation job before skipping.
GPU_LOCK_WAIT_SECS="${GPU_LOCK_WAIT_SECS:-3600}"
