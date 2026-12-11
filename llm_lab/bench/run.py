"""
Layer: tooling (llm_lab)
Purpose: Play a split with one model, score every scene, and keep the locked test log.
"""

from __future__ import annotations

import csv
import re
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import httpx
import yaml
from pydantic import ValidationError

from llm_lab.bench.summary import BenchRow, render_summary
from llm_lab.certification import Certificate, JudgeNotCertified, certified_judge
from llm_lab.gpu_lock import GpuBusyError, gpu_lock
from llm_lab.judge import JudgeInput, OllamaJudge, connect_judge
from llm_lab.replay import Reply, Scene, append_row, play
from llm_lab.review_items import context_facts
from llm_lab.training.checks import find_problems
from llm_lab.training.examples import Example, load_examples, load_worlds, to_scene, turn_facts
from llm_lab.training.matrix import load_matrix

_WORLDS = Path(__file__).resolve().parent.parent / "training" / "worlds.yaml"
_LOG_HEADER = ["model", "digest", "prompt", "date", "sha"]


def scene_passes(*, usable: bool, code_problems: Sequence[str], failed_questions: Sequence[str]) -> bool:
    """Say whether a scene passes: usable JSON, no code problem, no failed question."""
    return usable and not code_problems and not failed_questions


def bench_stem(model: str, split: str, prompt: str) -> str:
    """Return the file name stem, without ':' in it."""
    return f"{re.sub(r'[^A-Za-z0-9._-]', '-', model)}_{split}_{prompt}"


def load_split_examples(split: str, files: Sequence[Path]) -> list[Example]:
    """Load every example of a split; a file name containing "pilot" is a plain list, the rest are matrices."""
    examples = [e for path in files for e in (load_examples if "pilot" in path.name else load_matrix)(path)]
    return [example for example in examples if example.split == split]


def bench_command(
    model: str, split: str, prompt: str, *, locked: bool, files: Sequence[Path], client: httpx.Client,
    out_dir: Path, test_log: Path, certificate_path: Path, questions_path: Path, lock_path: Path,
    today: str, sha: str,
) -> int:
    """Score a model on a split; 0 done, 1 refused or stopped, 2 no usable certificate."""
    if split == "test" and not locked:
        sys.stderr.write("refused: the test split is scored once per finished model; add --locked.\n")
        return 1
    if not certificate_path.exists():
        sys.stderr.write(f"stopped: no certificate at {certificate_path}; run `python -m llm_lab certify MODEL`.\n")
        return 2
    try:
        judge = connect_judge(
            Certificate.model_validate_json(certificate_path.read_text(encoding="utf-8")).model, client
        )
        certified_judge(digest=judge.digest, questions_path=questions_path, path=certificate_path)
    except JudgeNotCertified as error:
        sys.stderr.write(f"stopped: {error}\n")
        return 2
    except (LookupError, httpx.HTTPError) as error:
        sys.stderr.write(f"stopped: {error}\n")
        return 1
    try:
        candidate = connect_judge(model, client)
        if split == "test" and _already_tested(test_log, candidate.digest):
            sys.stderr.write(f"refused: {model} ({candidate.digest}) already has a row in {test_log}.\n")
            return 1
        examples = load_split_examples(split, files)
        path = out_dir / f"{bench_stem(model, split, prompt)}.jsonl"
        rows = _score(examples, candidate, judge, client, path, questions_path, lock_path, split, prompt)
        size = _model_bytes(client, model)
    except (GpuBusyError, LookupError, httpx.HTTPError) as error:
        sys.stderr.write(f"stopped: {error}. Finished scenes are kept; run again to continue.\n")
        return 1
    path.with_suffix(".md").write_text(
        render_summary(model, split, prompt, rows, model_bytes=size), encoding="utf-8", newline="\n"
    )
    if split == "test":
        _log_test(test_log, [model, candidate.digest, prompt, today, sha])
    return 0


def _score(
    examples: Sequence[Example], candidate: OllamaJudge, judge: OllamaJudge, client: httpx.Client, path: Path,
    questions_path: Path, lock_path: Path, split: str, prompt: str,
) -> list[BenchRow]:
    """Play and judge the scenes with no row yet; return every row of this digest in example order."""
    done = {row.scene: row for row in _read_rows(path) if row.digest == candidate.digest}
    todo = [example for example in examples if example.id not in done]
    worlds = load_worlds(_WORLDS)
    scenes = {example.id: to_scene(example, worlds) for example in examples}
    questions = yaml.safe_load(questions_path.read_text(encoding="utf-8"))["questions"]
    with gpu_lock(lock_path):
        try:
            replies = {e.id: _ask(scenes[e.id], candidate, client) for e in todo}
        finally:
            candidate.unload()
        try:
            for example in todo:
                row = _row(example, scenes[example.id], replies[example.id], judge, questions, split, prompt)
                append_row(path, row)
                done[example.id] = row
        finally:
            judge.unload()
    return [done[example.id] for example in examples]


def _ask(scene: Scene, candidate: OllamaJudge, client: httpx.Client) -> Reply:
    reply = play(scene, candidate.model, candidate.digest, client, thinks=candidate.thinks)
    if reply.problem == "http_error":
        raise httpx.HTTPError(f"{candidate.model} did not answer {scene.key}")
    return reply


def _row(
    example: Example, scene: Scene, reply: Reply, judge: OllamaJudge, questions: Mapping[str, Any], split: str,
    prompt: str,
) -> BenchRow:
    problems: list[str] = []
    failed: list[str] = []
    if reply.text is not None:
        checked = example.model_copy(update={"target": example.target.model_copy(update={"npc_response": reply.text})})
        problems = find_problems([checked], {example.id: scene})
        facts = context_facts(scene.context) | turn_facts(example)
        for name, question in questions.items():
            item = JudgeInput(
                key=f"{example.id}:{name}", rule=question["rule"], player_message=example.player, reply=reply.text,
                facts=facts, fail_answer=question["fail_answer"],
            )
            if judge.ask(item, "facts").passed is not True:
                failed.append(name)
    usable = reply.text is not None
    return BenchRow(
        scene=example.id, model=reply.model, digest=reply.digest, split=split, prompt=prompt,  # type: ignore[arg-type]
        reply=reply.text, usable=usable, over_three=any("sentences" in p for p in problems), code_problems=problems,
        failed_questions=failed, passed=scene_passes(usable=usable, code_problems=problems, failed_questions=failed),
        seconds=reply.seconds,
    )


def _read_rows(path: Path) -> list[BenchRow]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines() if path.exists() else []:
        try:
            rows.append(BenchRow.model_validate_json(line))
        except ValidationError:
            continue
    return rows


def _already_tested(log: Path, digest: str) -> bool:
    if not log.exists():
        return False
    return any(row[1:2] == [digest] for row in csv.reader(log.read_text(encoding="utf-8").splitlines()))


def _log_test(log: Path, row: list[str]) -> None:
    new = not log.exists()
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        if new:
            writer.writerow(_LOG_HEADER)
        writer.writerow(row)


def _model_bytes(client: httpx.Client, model: str) -> int | None:
    tags = client.get("/api/tags").raise_for_status().json()["models"]
    return next((tag.get("size") for tag in tags if tag["name"] == model), None)
