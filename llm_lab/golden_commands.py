"""
Module: golden_commands
Layer: tooling (llm_lab)
Purpose: The commands that guard labelled scenes: freeze a batch's scenes, and check them against the ladders.
Dependencies: sys, pathlib, llm_lab.golden_labels, llm_lab.golden_snapshot, llm_lab.replay
Used by: llm_lab.__main__
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path

from llm_lab.golden_labels import read_labels
from llm_lab.golden_snapshot import (
    SnapshotError, SnapshotItem, build_snapshot, check_snapshot, read_snapshot, write_snapshot,
)
from llm_lab.replay import Reply, Scene, engine_request, request_sha
from llm_lab.label_batch import reply_key
from llm_lab.todo_registry import registry_path, registry_problems
from llm_lab.training.examples import Example

FIRST_SEVEN_QUESTION_BATCH = 3


def snapshot_path(golden_dir: Path, batch: int) -> Path:
    """Name a batch's snapshot file."""
    return golden_dir / f"batch_{batch:02}_scenes.jsonl"


def _mapping_problems(items: Sequence[SnapshotItem], expected: Mapping[int, str], batch: int) -> list[str]:
    """Name every number the snapshot lacks, adds or keys differently from the batch file."""
    frozen = {item.number: item.key for item in items}
    problems = [f"batch {batch} #{number} {key} is in the batch file but not in the snapshot"
                for number, key in sorted(expected.items()) if number not in frozen]
    problems += [f"batch {batch} #{number} {key} is in the snapshot but not in the batch file"
                 for number, key in sorted(frozen.items()) if number not in expected]
    problems += [f"batch {batch} #{number} is {expected[number]} in the batch file but {key} in the snapshot"
                 for number, key in sorted(frozen.items()) if number in expected and expected[number] != key]
    if len(frozen) != len(items):
        problems.append(f"batch {batch} snapshot repeats a number")
    return problems


def batch_problems(path: Path, scenes: Mapping[str, Scene], batch: int, expected: Mapping[int, str]) -> list[str]:
    """Check one batch's snapshot against its batch file and the live scenes; a missing snapshot is a problem."""
    try:
        items = read_snapshot(path)
    except SnapshotError as error:
        return [f"batch {batch} has no usable snapshot ({error}); run `python -m llm_lab freeze-batch {batch}`"]
    return _mapping_problems(items, expected, batch) + check_snapshot(items, scenes)


def golden_problems(golden_dir: Path, label_file: Path, scenes: Mapping[str, Scene]) -> list[str]:
    """Find every unfrozen, edited, truncated or deleted labelled batch, and every label no snapshot covers."""
    problems: list[str] = []
    frozen: set[str] = set()
    positions: set[tuple[int, int]] = set()
    for path in sorted(golden_dir.glob("batch_*.json")):
        batch = int(path.stem.removeprefix("batch_"))
        if batch < FIRST_SEVEN_QUESTION_BATCH:
            continue
        numbered = {int(number): key for number, key in json.loads(path.read_text(encoding="utf-8")).items()}
        problems += batch_problems(snapshot_path(golden_dir, batch), scenes, batch, numbered)
        items = _read_or_empty(snapshot_path(golden_dir, batch))
        frozen |= {item.key for item in items}
        positions |= {(item.batch, item.number) for item in items}
    problems += [f"{path.name} has no batch file" for path in sorted(golden_dir.glob("batch_*_scenes.jsonl"))
                 if not (golden_dir / f"{path.name.removesuffix('_scenes.jsonl')}.json").exists()]
    problems += [f"label {label.key} has no scene snapshot" for label in read_labels(label_file)
                 if label.key not in frozen]
    return problems + registry_problems(registry_path(golden_dir), positions)


def _read_or_empty(path: Path) -> list[SnapshotItem]:
    try:
        return read_snapshot(path)
    except SnapshotError:
        return []


def check_golden(golden_dir: Path, label_file: Path, scenes: Mapping[str, Scene]) -> int:
    """Print the problems of every snapshot, or one OK line; the exit code is 1 on any problem."""
    problems = golden_problems(golden_dir, label_file, scenes)
    if problems:
        sys.stderr.write("\n".join(problems) + "\n")
        return 1
    snapshots = list(golden_dir.glob("batch_*_scenes.jsonl"))
    scene_count = sum(len(_read_or_empty(path)) for path in snapshots)
    sys.stdout.write(f"OK: {len(snapshots)} snapshots, {scene_count} labelled scenes unchanged, "
                     f"{len(read_labels(label_file))} labels covered\n")
    return 0


def _unmatched(items: list[SnapshotItem], scenes: Mapping[str, Scene]) -> list[str]:
    """Name the items whose rebuilt request differs from the one the model was sent."""
    bad = []
    for item in items:
        shas = {request_sha(engine_request(scenes[item.scene], item.model, thinks=thinks)) for thinks in (False, True)}
        if item.request_sha not in shas:
            bad.append(f"#{item.number} {item.key}: request differs from what the model saw")
    return bad


def _ambiguous(batch: Mapping[int, str], replies: Sequence[Reply]) -> list[str]:
    """Return the batched keys that have more than one distinct reply text saved (failed rows do not count)."""
    texts: dict[str, set[str]] = defaultdict(set)
    for reply in replies:
        if reply.text is not None:
            texts[reply_key(reply)].add(reply.text)
    return [key for key in batch.values() if len(texts[key]) > 1]


def freeze_batch(
    number: int, batch: Mapping[int, str], path: Path, replies: Sequence[Reply],
    examples: Mapping[str, Example], scenes: Mapping[str, Scene],
) -> int:
    """Snapshot an existing batch from today's ladders, after proving they still match what the models saw."""
    if path.exists():
        sys.stderr.write(f"batch {number} already has a snapshot ({path.name}); it is never rewritten\n")
        return 1
    many = _ambiguous(batch, replies)
    if many:
        sys.stderr.write("nothing written; saved replies differ, so the one the human read is unknown:\n"
                         + "\n".join(f"{key}: more than one different reply" for key in many) + "\n")
        return 1
    try:
        items = build_snapshot(batch, {reply_key(reply): reply for reply in replies}, examples, scenes, number=number)
        bad = _unmatched(items, scenes)
        if not bad:
            write_snapshot(path, items)
    except SnapshotError as error:
        sys.stderr.write(f"nothing written: {error}\n")
        return 1
    if bad:
        sys.stderr.write("nothing written; the ladders changed since these replies:\n" + "\n".join(bad) + "\n")
        return 1
    sys.stdout.write(f"batch {number} frozen: {len(items)} scenes in {path.name}\n")
    return 0
