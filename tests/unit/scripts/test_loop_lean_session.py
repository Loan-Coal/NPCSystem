"""
Module: test_loop_lean_session
Layer: test (unit)
Purpose: Pin what a worker session is given (DEC-379): its contract, the phase intro and its own
    task on stdin, only the tools it needs, short gate output, and a usage row afterwards.
Does NOT: launch the real claude, run make, or touch the real roadmap.
Dependencies: scripts/expand_loop.sh (sourced), quiet_gate.py, loop_usage.py, Git Bash.
Used by: pytest (make test / make test-loop)
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_REPO_ROOT / "scripts"))

from loop_usage import summarise  # noqa: E402
from loop_usage import main as usage_main  # noqa: E402
from quiet_gate import failure_excerpts  # noqa: E402

_GIT_BASH = Path("C:/Program Files/Git/bin/bash.exe")
_needs_bash = pytest.mark.skipif(not _GIT_BASH.exists(), reason="Git Bash required to source the loop script")

ROADMAP = (
    "<!-- LOOP:QUEUE start -->\n# SPRINT 1 — Sprint title\n\nSPRINT-GOAL text\n\n### Phase P\n\nPHASE-INTRO text\n\n"
    "- [ ] **P.1** first\nFiles: `a.py`.\nDeps: none\nSPEC-ONE\n\n- [ ] **P.2** second\nFiles: `b.py`.\nDeps: none\n"
    "SPEC-TWO\n<!-- LOOP:QUEUE end -->\n"
)

# A `claude` that records its arguments, its auto-memory switch and its stdin, then completes.
_FAKE_CLAUDE = (
    '#!/usr/bin/env bash\nprintf "%s\\n" "$@" > "$SEQ_DIR/args"\n'
    'echo "${CLAUDE_CODE_DISABLE_AUTO_MEMORY:-unset}" > "$SEQ_DIR/memory"\n'
    'cat > "$SEQ_DIR/stdin"\necho "AUTO_STATUS: TASK_COMPLETE"\n'
)


def _run_task(tmp_path: Path, note: str = "", task: str = "P.1") -> str:
    for sub in ("logs", "state", "bin"):
        (tmp_path / sub).mkdir()
    (tmp_path / "ROADMAP.md").write_text(ROADMAP, encoding="utf-8", newline="\n")
    (tmp_path / "bin" / "claude").write_text(_FAKE_CLAUDE, encoding="utf-8", newline="\n")
    script = r"""
source scripts/expand_loop.sh
PATH="$(cygpath -u "$SEQ_DIR")/bin:$PATH"; COMPAT_POLL_SECS=1
post_session_checks() { return 0; }
record_usage() { :; }
flag_for_human() { echo "FLAG: $1"; }
log() { :; }
RETRY_NOTE="$NOTE"
run_one_task P "$TASK"; echo "rc=$?"
"""
    env = {
        **os.environ, "SEQ_DIR": tmp_path.as_posix(), "NOTE": note, "TASK": task,
        "ROADMAP_FILE": (tmp_path / "ROADMAP.md").as_posix(),
        "LOOP_LOG_DIR": (tmp_path / "logs").as_posix(), "LOOP_STATE_DIR": (tmp_path / "state").as_posix(),
        "PY_RUN": Path(sys.executable).as_posix(),
    }
    done = subprocess.run([str(_GIT_BASH), "-c", script], cwd=_REPO_ROOT, env=env, capture_output=True,
                          text=True, encoding="utf-8", timeout=120, check=False)
    return done.stdout + done.stderr


@_needs_bash
def test_a_worker_gets_the_contract_and_only_its_own_task_on_stdin(tmp_path: Path) -> None:
    out = _run_task(tmp_path, note="RETRY-NOTE why it failed")
    assert "rc=0" in out, out
    prompt = (tmp_path / "stdin").read_text(encoding="utf-8")
    for wanted in ("AUTO_STATUS: TASK_COMPLETE", "SPRINT-GOAL", "PHASE-INTRO", "SPEC-ONE", "RETRY-NOTE why it failed"):
        assert wanted in prompt, wanted
    assert "SPEC-TWO" not in prompt, "another task's text is wasted context"
    assert not prompt.startswith("---"), "the command frontmatter is not part of the prompt"


@_needs_bash
def test_a_worker_session_loads_no_user_settings_mcp_or_extra_tools(tmp_path: Path) -> None:
    _run_task(tmp_path)
    args = (tmp_path / "args").read_text(encoding="utf-8").splitlines()
    assert args[args.index("--setting-sources") + 1] == "project,local"
    assert args[args.index("--tools") + 1] == "Bash,Read,Edit,Write,Glob,Grep"
    assert args[args.index("--model") + 1] == "sonnet" and args[args.index("--effort") + 1] == "medium"
    assert (tmp_path / "memory").read_text(encoding="utf-8").strip() == "1", "auto-memory costs 3.6k tokens a call"
    settings = json.loads(args[args.index("--settings") + 1])
    assert "**/.claude/rules/**" in settings["claudeMdExcludes"], "--setting-sources does not drop the user's rules"
    assert settings["includeGitInstructions"] is False
    assert settings["attribution"] == {"commit": "", "pr": ""}
    assert "Bash(git push:*)" in settings["permissions"]["deny"]
    assert "--strict-mcp-config" in args
    assert args[args.index("--disallowedTools") + 1] == "Bash(git stash:*)"


@_needs_bash
def test_a_task_missing_from_the_roadmap_costs_no_session(tmp_path: Path) -> None:
    out = _run_task(tmp_path, task="P.9")
    assert "rc=5" in out and "FLAG:" in out, out
    assert not (tmp_path / "args").exists()


def test_gate_excerpts_hold_only_the_failed_targets() -> None:
    log = "\n".join([*[f"noise {i}" for i in range(50)], "All checks passed!", *[f"detail {i}" for i in range(30)],
                     "a.py:3: E501 too long", "make: *** [Makefile:40: lint] Error 1", "type: ok"])
    excerpts = failure_excerpts(log, tail=5)
    assert list(excerpts) == ["lint"]
    assert excerpts["lint"] == ["detail 26", "detail 27", "detail 28", "detail 29", "a.py:3: E501 too long"]


def test_two_failures_do_not_share_lines() -> None:
    log = "bad one\nmake: *** [Makefile:1: lint] Error 1\nbad two\nmake[1]: *** [Makefile:2: type] Error 2\n"
    assert failure_excerpts(log, tail=10) == {"lint": ["bad one"], "type": ["bad two"]}


def _transcript(path: Path) -> None:
    def row(ident: str, fresh: int, cached: int, out: int) -> str:
        usage = {"input_tokens": 1, "cache_creation_input_tokens": fresh, "cache_read_input_tokens": cached, "output_tokens": out}
        return json.dumps({"type": "assistant", "message": {"id": ident, "usage": usage}})
    # One API call is written once per content block: m1 appears twice and must count once.
    path.parent.mkdir(parents=True)
    path.write_text("\n".join([json.dumps({"type": "user"}), row("m1", 100, 0, 5), row("m1", 100, 0, 9),
                               row("m2", 50, 100, 7), "{broken"]), encoding="utf-8")


def test_usage_counts_each_call_once(tmp_path: Path) -> None:
    path = tmp_path / "proj" / "s1.jsonl"
    _transcript(path)
    got = summarise(path)
    assert (got.calls, got.start_context, got.peak_context) == (2, 101, 151)
    assert (got.fresh_tokens, got.cached_tokens, got.output_tokens) == (152, 100, 16)


def test_usage_row_is_appended_and_a_missing_transcript_is_not_an_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _transcript(tmp_path / "projects" / "proj" / "s1.jsonl")
    csv_path = tmp_path / "usage.csv"
    common = ["--projects", str(tmp_path / "projects"), "--csv", str(csv_path), "--task", "P.1"]
    assert usage_main(["--session", "s1", *common]) == 0
    assert usage_main(["--session", "absent", *common]) == 0
    rows = csv_path.read_text(encoding="utf-8").splitlines()
    assert len(rows) == 2 and "P.1,s1,2,101,151,152,100,16" in rows[1]
    assert "no transcript" in capsys.readouterr().out
