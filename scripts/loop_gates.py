"""
Module: loop_gates
Layer: harness
Purpose: Gate sub-check definitions and gate-gaming frozen paths — THE ONE FILE TO EDIT
    when the project's gate changes.
Dependencies: stdlib only (sys, pathlib).
Used by: scripts/classify_gate_failure.py, gate_baseline.py, scan_fix_diff.py.

`make check` is a single pass/fail command, which is not enough for an unattended loop:
when it goes red the loop must decide whether the failure is *auto-fixable* (form) or
*HALT-class* (behaviour). To decide, it re-runs the gate's constituents individually.

Classification rule:
  HALT-class    — asserts *behaviour*. A red test means the code is wrong; a repair
                  session would be guessing at intent, and the easiest way to make a red
                  test green is to edit the test, which is fraud. Escalate to a human.
  AUTOFIX-class — asserts *form*. Lint, types, docstrings and structural rules have
                  mechanical, verifiable fixes, so one bounded repair attempt is safe.

HALT checks run first, so reaching the AUTOFIX phase proves every test is already green.

Why AUTOFIX entries shell out to ``make`` instead of naming ruff/mypy directly: the
roadmap explicitly plans to rewrite these targets (EVAL-P0.3 widens `lint` to `evals/`;
EVAL-P6.3 rewrites seven targets). Naming the underlying commands here would silently
drift out of step with the real gate the moment those tasks land.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def python_executable() -> str:
    """Path to the interpreter the gate should use (mirrors the Makefile's PYTHON)."""
    venv = REPO_ROOT / ".venv" / "Scripts" / "python.exe"
    if venv.exists():
        return str(venv)
    posix_venv = REPO_ROOT / ".venv" / "bin" / "python"
    if posix_venv.exists():
        return str(posix_venv)
    return sys.executable


# The full gate, exactly as a human runs it. Its verdict is authoritative; the specs
# below exist only to explain a red verdict, never to replace it.
FULL_GATE_CMD: tuple[str, ...] = ("make", "check")

# Behaviour checks. Run first; any failure is HALT-class and is never auto-repaired.
# Coverage is deliberately NOT duplicated here — `make check` already enforces the
# coverage floors (`coverage report --fail-under`, DEC-283), and re-running the suite
# with coverage would double the gate's only pytest run.
# A red `make check` with every constituent green is attributed to coverage by
# classify_gate_failure.py and treated as HALT-class.
HALT_CHECK_SPECS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("tests", (python_executable(), "-m", "pytest", "tests/", "-q", "--tb=no", "-rf")),
)

# Harness self-tests: the loop's own gate scripts and roadmap grammar (T0.3). A red phase
# gate whose failing tests ALL live under these paths is routed to skip-and-log instead of
# counting toward the night-ending MAX_CONSECUTIVE_RED_GATES — every HALT to date was the
# harness tripping over its own self-tests. Matched on the failing test's PATH, never on
# which task was running, so a deliberate test deletion cannot mis-route a product failure.
HARNESS_TEST_PATH_PREFIXES: tuple[str, ...] = ("tests/unit/scripts/", "tests/unit/harness/")

# Form checks. One bounded /fix-make-failure session is allowed per red gate.
AUTOFIX_CHECK_SPECS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("lint", ("make", "lint")),
    ("check-rules", ("make", "check-rules")),
    ("check-layers", ("make", "check-layers")),
    ("check-engine-census", ("make", "check-engine-census")),
    ("check-dip-threshold", ("make", "check-dip-threshold")),
    ("check-dead-surface", ("make", "check-dead-surface")),
    ("check-loc-ratchet", ("make", "check-loc-ratchet")),
    ("check-docstrings", ("make", "check-docstrings")),
    ("type", ("make", "type")),
    ("check-harness", ("make", "check-harness")),
    # T12.1: Rule-5 gate — a test must be able to fail; scans both test roots.
    ("check-test-quality", ("make", "check-test-quality")),
)

# Run only when a task touched demo_game/ (the project's own rule).
DEMO_GATE_CMD: tuple[str, ...] = ("make", "test-demo")
DEMO_PATH_PREFIX = "demo_game/"

# --- gate-gaming defences -----------------------------------------------------------
# Paths a repair session must never touch. Editing any of these can make a red gate green
# without fixing anything.
#
# `scripts/rules_baseline.txt` is the one unique to this repo and the most dangerous:
# `make check-rules-update` legitimately rewrites it, so a repair session that runs the
# update target launders every new violation into "expected" and the gate goes green
# having fixed precisely nothing. The upstream kit has no ratchet and so no equivalent.
#
# `evals/calibration/` and `evals/generations/` are frozen for a different reason: they are
# not gate surfaces, they are IRREPLACEABLE DATA. `evals/calibration/labels_v1.jsonl` holds
# 393 hand-labelled human verdicts; `evals/generations/` holds the transcripts those labels
# are joined against. Regenerating a transcript invalidates ~81% of the labels (measured:
# only 175 of 921 repetition-pairs are byte-identical), and a stray `label-import` without
# `--merge` overwrites every verdict with None. No unattended session may write either path
# under any circumstances — the Program 3 tasks that legitimately touch them are all flagged
# `(live` / `⏸️` so the loop skips them and a human runs them. Added 2026-08-09 (DEC-160).
FROZEN_PATH_PREFIXES: tuple[str, ...] = (
    "tests/",
    "demo_game/tests/",
    "e2e/",
    ".github/",
    "evals/calibration/",
    "evals/generations/",
    "scripts/rules_baseline.txt",
    "scripts/check_rules.py",
    "scripts/check_layers.py",
    "scripts/check_engine_census.py",
    "scripts/check_harness_honesty.py",
    "scripts/docstring_audit.py",
    "scripts/mypy_ratchet.py",
    "scripts/loop_gates.py",
    "scripts/classify_gate_failure.py",
    "scripts/gate_baseline.py",
    "scripts/loop_integrate.py",
    "scripts/graph_integration_tests.py",
    "scripts/loop_usage.py",
    "scripts/quiet_gate.py",
    "scripts/_roadmap_dag.py",
    "scripts/loop_pool.sh",
    "scripts/scan_fix_diff.py",
    "scripts/roadmap_cursor.py",
    "scripts/_roadmap_cursor_core.py",
    "scripts/expand_loop.sh",
    "scripts/loop_compat.sh",
    "scripts/loop.config.sh",
    "scripts/check_dip_threshold.py",
    "scripts/dip_waivers.txt",
    "scripts/check_dead_surface.py",
    "scripts/check_loc_ratchet.py",
    "scripts/loc_baseline.txt",
    "scripts/check_test_quality.py",
    "scripts/check_test_quality_baseline.txt",
    "scripts/check_test_quality_demo_baseline.txt",
    "scripts/evals_baseline.txt",
    "scripts/engine_logs_baseline.txt",
    "Makefile",
    "pyproject.toml",
    "mypy.ini",
    "conftest.py",
)

# Added lines matching these read as suppressing a check rather than satisfying it.
SUPPRESSION_PATTERNS: tuple[tuple[str, str], ...] = (
    ("noqa", r"#\s*noqa"),
    ("type-ignore", r"#\s*type:\s*ignore"),
    ("swallowed-except", r"except[^:]*:\s*(pass|\.\.\.)\s*$"),
    ("bare-except", r"except\s*:\s*$"),
    ("skip-marker", r"@pytest\.mark\.(skip|xfail)"),
    ("runtime-skip", r"pytest\.skip\("),
    ("coverage-threshold", r"--(cov-)?fail-under"),
    ("ratchet-update", r"--update-baseline|--update\b"),
    ("mypy-silence", r"disallow_untyped_defs\s*=\s*False|ignore_errors\s*=\s*True"),
    ("ruff-disable", r"per-file-ignores|extend-ignore"),
)

BASELINE_FILE = "planning/.loop-state/gate_baseline.json"
