"""
Module: test_judge_agreement_run
Layer: test (unit)
Purpose: Pin the owner-run T31.4 judge-agreement batch (make judge-agreement-run): preflight
         refusals, judge order, resume after Ctrl-C, evidence content and provenance,
         complete-only evidence, skip-if-committed, and a commit that names only the
         evidence path. Stub judge, stub Ollama, stub git — no network, no real git.
Dependencies: pytest, yaml, judge_agreement_run, check_judge_agreement, matchers
Used by: pytest (make check)
"""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path
from typing import Callable

import pytest
import yaml

import judge_agreement_run as run_mod
from matchers import JudgeResult

_DIGEST = "sha256:deadbeef"
_TAGS = {"models": [{"name": "mixtral:8x7b", "digest": _DIGEST}]}


class _FakeTagsResponse:
    """Stub of the httpx response to GET /api/tags."""

    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        """A successful response never raises."""

    def json(self) -> dict:
        return self._payload


def _http_ok(url: str, **_kwargs: object) -> _FakeTagsResponse:
    assert url.endswith("/api/tags")
    return _FakeTagsResponse(_TAGS)


class _FakeGit:
    """Records git argv lists; answers rev-parse, ls-files and status."""

    def __init__(self, committed: set[str] | None = None) -> None:
        self.calls: list[list[str]] = []
        self._committed = committed or set()

    def __call__(self, argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        self.calls.append(argv)
        out, rc = "", 0
        if argv[1] == "rev-parse":
            out = "abc123\n"
        elif argv[1] == "ls-files":
            rc = 0 if argv[-1] in self._committed else 1
        return subprocess.CompletedProcess(argv, rc, stdout=out, stderr="")

    def mutating(self) -> list[list[str]]:
        return [c for c in self.calls if c[1] in ("add", "commit")]


def _repo(tmp_path: Path, n: int = 3) -> Path:
    gt = tmp_path / "evals" / "ground_truth"
    gt.mkdir(parents=True)
    for judge in run_mod.JUDGE_ORDER:
        records = [
            {"record_id": f"{judge}:{i}", "npc_output": f"out_{i}", "criteria": "c",
             "label": i % 2 == 0}
            for i in range(n)
        ]
        (gt / f"{judge}.yaml").write_text(yaml.dump({"records": records}), encoding="utf-8")
    return tmp_path


def _perfect(_judge: str) -> Callable[[str, str], JudgeResult]:
    return lambda _c, out: JudgeResult(score=int(out.split("_")[1]) % 2 == 0)


@pytest.fixture()
def git(monkeypatch: pytest.MonkeyPatch) -> _FakeGit:
    fake = _FakeGit()
    monkeypatch.setattr(run_mod.subprocess, "run", fake)
    monkeypatch.setenv(run_mod.LOCK_HELD_ENV, "1")
    return fake


def _run(repo: Path, **kwargs: object) -> int:
    defaults: dict = {"judge_fn_for": _perfect, "http_get": _http_ok, "model": "mixtral:8x7b",
                      "print_fn": lambda _s: None}
    return run_mod.run_all(repo, **{**defaults, **kwargs})


def test_runs_judges_in_owner_order_and_commits_only_each_evidence_file(
    tmp_path: Path, git: _FakeGit
) -> None:
    """tone, commits, affirms; each commit names exactly one evidence path."""
    repo = _repo(tmp_path)
    assert _run(repo) == 0
    expected = [f"planning/evidence/T31.4_agreement_{j}.txt" for j in run_mod.JUDGE_ORDER]
    assert [c[-1] for c in git.mutating() if c[1] == "commit"] == expected
    for call in git.mutating():
        assert call[-2:] == ["--", call[-1]] and call[-1] in expected
        assert "-A" not in call and "." not in call
    commit_msgs = [c[c.index("-m") + 1] for c in git.mutating() if c[1] == "commit"]
    assert commit_msgs[0] == "chore(evidence): T31.4 agreement for tone_judge"


def test_evidence_holds_stats_and_provenance(tmp_path: Path, git: _FakeGit) -> None:
    """Agreement, kappa, n_scored, infra failures, HEAD, model, digest, file hashes; no /health."""
    repo = _repo(tmp_path)
    _run(repo)
    text = (repo / "planning/evidence/T31.4_agreement_tone_judge.txt").read_text(encoding="utf-8")
    gt_sha = hashlib.sha256((repo / "evals/ground_truth/tone_judge.yaml").read_bytes()).hexdigest()
    prompt_sha = hashlib.sha256(run_mod.JUDGE_PROMPT_PATH.read_bytes()).hexdigest()
    for line in ("agreement: 1.000", "kappa: 1.000", "n_scored: 3", "n_total: 3",
                 "infra_failures: 0", "git_head: abc123", "judge_model: mixtral:8x7b",
                 f"ollama_digest: {_DIGEST}", f"ground_truth_sha256: {gt_sha}",
                 f"judge_prompt_sha256: {prompt_sha}"):
        assert line in text
    assert "health" not in text


def test_single_class_kappa_is_written_as_undefined(tmp_path: Path, git: _FakeGit) -> None:
    """An undefined kappa reaches the evidence file as 'undefined', not 0.000."""
    repo = _repo(tmp_path, n=1)
    _run(repo)
    evidence_lines = (repo / "planning/evidence/T31.4_agreement_tone_judge.txt").read_text(encoding="utf-8").splitlines()
    assert any("kappa: undefined" in ln for ln in evidence_lines)


def test_ctrl_c_keeps_checkpoint_writes_no_evidence_and_resume_continues(
    tmp_path: Path, git: _FakeGit
) -> None:
    """Interrupt at the 3rd tone record; the re-run judges only that record onward."""
    repo = _repo(tmp_path, n=4)
    seen: list[str] = []

    def interrupting(_judge: str) -> Callable[[str, str], JudgeResult]:
        def _score(_c: str, out: str) -> JudgeResult:
            if out == "out_2" and not seen:
                raise KeyboardInterrupt
            return _perfect(_judge)(_c, out)
        return _score

    assert _run(repo, judge_fn_for=interrupting) == 130
    assert not (repo / "planning/evidence/T31.4_agreement_tone_judge.txt").exists()
    assert git.mutating() == []

    def recording(judge: str) -> Callable[[str, str], JudgeResult]:
        def _score(c: str, out: str) -> JudgeResult:
            seen.append(f"{judge}:{out}")
            return _perfect(judge)(c, out)
        return _score

    assert _run(repo, judge_fn_for=recording) == 0
    assert [s for s in seen if s.startswith("tone_judge")] == ["tone_judge:out_2",
                                                                "tone_judge:out_3"]


def test_committed_evidence_skips_that_judge(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A judge whose evidence is tracked and clean is not re-run or re-committed."""
    tone = "planning/evidence/T31.4_agreement_tone_judge.txt"
    fake = _FakeGit(committed={tone})
    monkeypatch.setattr(run_mod.subprocess, "run", fake)
    monkeypatch.setenv(run_mod.LOCK_HELD_ENV, "1")
    judged: list[str] = []

    def recording(judge: str) -> Callable[[str, str], JudgeResult]:
        judged.append(judge)
        return _perfect(judge)

    assert _run(_repo(tmp_path), judge_fn_for=recording) == 0
    assert judged == ["commits_judge", "affirms_judge"]
    assert all(c[-1] != tone for c in fake.mutating())


def test_infra_abort_exits_nonzero_without_evidence(tmp_path: Path, git: _FakeGit) -> None:
    """Ollama dying mid-run stops the batch; no partial evidence file appears."""
    repo = _repo(tmp_path, n=5)
    dead = lambda _j: (lambda _c, _o: JudgeResult(score=None, error="infra_failure"))  # noqa: E731
    assert _run(repo, judge_fn_for=dead) == 1
    assert not (repo / "planning/evidence").exists() or not any(
        (repo / "planning/evidence").iterdir()
    )


@pytest.mark.parametrize(
    ("http_get", "model", "message"),
    [
        (lambda *_a, **_k: (_ for _ in ()).throw(OSError("refused")), "mixtral:8x7b",
         "not reachable"),
        (lambda *_a, **_k: _FakeTagsResponse({"models": []}), "mixtral:8x7b", "not pulled"),
        (_http_ok, "claude-opus-4-5", "Opus"),
    ],
)
def test_preflight_refuses_before_any_judging(
    tmp_path: Path, git: _FakeGit, http_get: Callable, model: str, message: str
) -> None:
    """Unreachable Ollama, a missing model, or an Opus judge stops the run up front."""
    out: list[str] = []
    judged: list[str] = []
    rc = _run(_repo(tmp_path), http_get=http_get, model=model, print_fn=out.append,
              judge_fn_for=lambda j: judged.append(j) or _perfect(j))
    assert rc == 2
    assert judged == []
    assert any(message.lower() in line.lower() for line in out)


def test_refuses_when_not_started_under_the_loop_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Run directly (not via scripts/judge_agreement_run.sh) it refuses: no lock is held."""
    monkeypatch.delenv(run_mod.LOCK_HELD_ENV, raising=False)
    out: list[str] = []
    assert _run(_repo(tmp_path), print_fn=out.append) == 2
    assert any("make judge-agreement-run" in line for line in out)


def test_preflight_prints_eta_from_remaining_records(tmp_path: Path, git: _FakeGit) -> None:
    """ETA is 1.5 min per record still to judge across the pending judges."""
    out: list[str] = []
    _run(_repo(tmp_path, n=4), print_fn=out.append)
    assert any("12 records" in line and "18 min" in line for line in out)
