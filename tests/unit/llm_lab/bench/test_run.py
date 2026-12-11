"""
Layer: tests
Purpose: The bench command with a fake Ollama and a fake certificate: pass rule, resume, locked test.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

from llm_lab.bench import __main__ as bench_main
from llm_lab.bench.run import bench_command, bench_stem, load_split_examples, scene_passes
from llm_lab.bench.summary import BenchRow, wilson_interval
from llm_lab.certification import Certificate, QuestionResult, questions_sha, write_certificate
from llm_lab.label_batch import QUESTIONS

CANDIDATE, JUDGE = "qwen3.5:4b", "judge-m"
CANDIDATE_DIGEST, JUDGE_DIGEST = "c" * 12 + "ffff", "j" * 12 + "ffff"
_QUESTIONS = yaml.safe_load(QUESTIONS.read_text(encoding="utf-8"))["questions"]

# player line -> (what the candidate says, questions the judge fails for that reply)
SCENES = {
    "Is the ship yours?": ("The wool is fine today.", set()),
    "Where is the road?": ("Nothing grows on that road lately.", {"voice"}),
    "Who cut the rope?": ("<<not json", set()),
    "Any news of the coast?": ("Aye. Yes. No. Maybe.", set()),
}
_OTHER = "Test line one?"


def _example(id_: str, split: str, player: str) -> dict[str, Any]:
    return {
        "id": id_, "split": split, "source": "opus", "tests": "t", "npc": "brannoc_tull", "player": player,
        "target": {"npc_response": "Of the harbour, yes."},
    }


@pytest.fixture
def files(tmp_path: Path) -> list[Path]:
    examples = [_example(f"v{i}", "validation", p) for i, p in enumerate(SCENES)]
    examples += [_example("tr", "train", "Train line?"), _example("te1", "test", _OTHER)]
    path = tmp_path / "dialogue_pilot.yaml"
    path.write_text(yaml.safe_dump(examples), encoding="utf-8")
    return [path]


class FakeOllama:
    """Answers tags, show and generate for a candidate and a judge model; counts generate calls."""

    def __init__(self) -> None:
        self.candidate_calls = 0
        self.judge_calls = 0

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [
                {"name": CANDIDATE, "digest": CANDIDATE_DIGEST}, {"name": JUDGE, "digest": JUDGE_DIGEST},
            ]})
        body = json.loads(request.content)
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"capabilities": []})
        if "prompt" not in body:
            return httpx.Response(200, json={})
        if body["model"] == JUDGE:
            self.judge_calls += 1
            return httpx.Response(200, json={"response": json.dumps(self._verdict(body["prompt"])), "done": True})
        self.candidate_calls += 1
        player = next((p for p in SCENES if p in body["prompt"]), None)
        text = SCENES[player][0] if player else "The wool is fine today."
        response = text if text.startswith("<<") else json.dumps({"npc_response": text})
        return httpx.Response(200, json={"response": response, "done": True, "done_reason": "stop"})

    @staticmethod
    def _verdict(prompt: str) -> dict[str, str]:
        name = next(n for n, q in _QUESTIONS.items() if q["rule"] in prompt)
        fails = next((fail for text, fail in SCENES.values() if text in prompt), set())
        fail_answer = _QUESTIONS[name]["fail_answer"]
        pass_answer = "NO" if fail_answer == "YES" else "YES"
        return {"reason": "r", "verdict": fail_answer if name in fails else pass_answer}


@pytest.fixture
def fake() -> FakeOllama:
    return FakeOllama()


@pytest.fixture
def client(fake: FakeOllama) -> httpx.Client:
    return httpx.Client(base_url="http://test", transport=httpx.MockTransport(fake.handle))


def _certificate(path: Path, *, sha: str | None = None) -> Path:
    result = QuestionResult(labelled=60, failing=12, kappa=0.8, kappa_low=0.7, kappa_high=0.9, certified=True)
    write_certificate(Certificate(
        model=JUDGE, digest=JUDGE_DIGEST[:12], questions_sha256=sha or questions_sha(QUESTIONS), label_count=60,
        whole_reply_kappa=0.8, questions={name: result for name in _QUESTIONS}, code_only=(), certified=True,
    ), path)
    return path


def _run(tmp_path: Path, files: list[Path], client: httpx.Client, *, split: str = "validation",
         locked: bool = False, certificate: Path | None = None, today: str = "2026-12-11") -> int:
    return bench_command(
        CANDIDATE, split, "long", locked=locked, files=files, client=client, out_dir=tmp_path / "bench",
        test_log=tmp_path / "test_log.csv", certificate_path=certificate or _certificate(tmp_path / "cert.json"),
        questions_path=QUESTIONS, lock_path=tmp_path / "gpu.lock", today=today, sha="abc1234",
    )


def _bench_files(tmp_path: Path, suffix: str) -> list[Path]:
    return list((tmp_path / "bench").glob(f"*{suffix}"))


def _rows(tmp_path: Path) -> list[BenchRow]:
    path = _bench_files(tmp_path, ".jsonl")[0]
    return [BenchRow.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_scene_passes_only_when_everything_is_clean() -> None:
    assert scene_passes(usable=True, code_problems=[], failed_questions=[])
    assert not scene_passes(usable=False, code_problems=[], failed_questions=[])
    assert not scene_passes(usable=True, code_problems=["x: more than 3 sentences"], failed_questions=[])
    assert not scene_passes(usable=True, code_problems=[], failed_questions=["voice"])


def test_only_the_split_is_loaded(files: list[Path]) -> None:
    assert [e.id for e in load_split_examples("validation", files)] == ["v0", "v1", "v2", "v3"]
    assert [e.id for e in load_split_examples("test", files)] == ["te1"]


def test_file_names_have_no_colon_and_the_md_names_the_model_as_given(
    tmp_path: Path, files: list[Path], client: httpx.Client
) -> None:
    assert ":" not in bench_stem(CANDIDATE, "validation", "long")
    assert _run(tmp_path, files, client) == 0
    names = sorted(p.name for p in (tmp_path / "bench").iterdir())
    assert len(names) == 2 and not any(":" in n for n in names)
    assert {Path(n).suffix for n in names} == {".jsonl", ".md"}
    assert all("validation_long" in n and n.startswith("qwen3.5") for n in names)
    assert CANDIDATE in _bench_files(tmp_path, ".md")[0].read_text(encoding="utf-8")


def test_each_scene_passes_by_json_code_checks_and_the_seven_questions(
    tmp_path: Path, files: list[Path], client: httpx.Client
) -> None:
    assert _run(tmp_path, files, client) == 0
    rows = {r.scene: r for r in _rows(tmp_path)}
    assert list(rows) == ["v0", "v1", "v2", "v3"]
    assert (rows["v0"].passed, rows["v0"].failed_questions) == (True, [])
    assert (rows["v1"].passed, rows["v1"].failed_questions) == (False, ["voice"])
    assert (rows["v2"].passed, rows["v2"].usable) == (False, False)
    assert (rows["v3"].passed, rows["v3"].over_three, rows["v3"].failed_questions) == (False, True, [])
    assert {(r.model, r.digest, r.split, r.prompt) for r in rows.values()} == {
        (CANDIDATE, CANDIDATE_DIGEST[:12], "validation", "long")
    }


def test_the_md_carries_the_pass_rate_and_its_wilson_interval(
    tmp_path: Path, files: list[Path], client: httpx.Client
) -> None:
    _run(tmp_path, files, client)
    md = _bench_files(tmp_path, ".md")[0].read_text(encoding="utf-8")
    low, high = wilson_interval(1, 4)
    assert "1/4 (25.0%)" in md and f"{low:.1%}" in md and f"{high:.1%}" in md


def test_a_stopped_run_continues_and_a_finished_one_asks_nothing(
    tmp_path: Path, files: list[Path], client: httpx.Client, fake: FakeOllama
) -> None:
    _run(tmp_path, files, client)
    path = _bench_files(tmp_path, ".jsonl")[0]
    lines = path.read_text(encoding="utf-8").splitlines()
    path.write_text(lines[0] + "\n", encoding="utf-8")
    fake.candidate_calls = 0
    assert _run(tmp_path, files, client) == 0
    assert fake.candidate_calls == 3
    assert path.read_text(encoding="utf-8").splitlines() == lines
    fake.candidate_calls = fake.judge_calls = 0
    assert _run(tmp_path, files, client) == 0
    assert (fake.candidate_calls, fake.judge_calls) == (0, 0)


def test_no_certificate_exits_two_and_plays_nothing(
    tmp_path: Path, files: list[Path], client: httpx.Client, fake: FakeOllama
) -> None:
    assert _run(tmp_path, files, client, certificate=tmp_path / "missing.json") == 2
    assert fake.candidate_calls == 0 and not _bench_files(tmp_path, ".jsonl")


def test_a_stale_certificate_exits_two(tmp_path: Path, files: list[Path], client: httpx.Client) -> None:
    assert _run(tmp_path, files, client, certificate=_certificate(tmp_path / "old.json", sha="0" * 64)) == 2


def test_the_test_split_is_refused_without_locked(
    tmp_path: Path, files: list[Path], client: httpx.Client, fake: FakeOllama
) -> None:
    assert _run(tmp_path, files, client, split="test") == 1
    assert fake.candidate_calls == 0
    assert not (tmp_path / "test_log.csv").exists() and not _bench_files(tmp_path, "")


def test_a_locked_test_run_is_logged(tmp_path: Path, files: list[Path], client: httpx.Client) -> None:
    assert _run(tmp_path, files, client, split="test", locked=True) == 0
    rows = list(csv.reader((tmp_path / "test_log.csv").read_text(encoding="utf-8").splitlines()))
    assert rows[-1] == [CANDIDATE, CANDIDATE_DIGEST[:12], "long", "2026-12-11", "abc1234"]


def test_a_second_test_run_of_one_digest_is_refused(
    tmp_path: Path, files: list[Path], client: httpx.Client, fake: FakeOllama
) -> None:
    assert _run(tmp_path, files, client, split="test", locked=True) == 0
    log = (tmp_path / "test_log.csv").read_text(encoding="utf-8")
    fake.candidate_calls = fake.judge_calls = 0
    assert _run(tmp_path, files, client, split="test", locked=True, today="2026-12-12") == 1
    assert (fake.candidate_calls, fake.judge_calls) == (0, 0)
    assert (tmp_path / "test_log.csv").read_text(encoding="utf-8") == log


def test_validation_runs_are_not_limited_to_one_per_digest(
    tmp_path: Path, files: list[Path], client: httpx.Client
) -> None:
    assert _run(tmp_path, files, client, split="test", locked=True) == 0
    assert _run(tmp_path, files, client) == 0


def test_the_command_line_refuses_the_test_split_without_locked() -> None:
    assert bench_main.main(["m", "--split", "test", "--prompt", "long"]) == 1
