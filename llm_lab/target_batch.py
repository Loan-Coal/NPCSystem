"""
Layer: tooling (llm_lab)
Purpose: Freeze the Opus-written target replies of the boundary ladders as label batches, so the owner can judge
    them blind next to the small models' replies. A target's reply key is ``<scene>@opus-<10 hex of the SHA-256 of
    its text>``; a rewritten target gets a new key, so labels stay tied to the exact text that was judged.
Does NOT: judge or label anything; snapshots come from `llm_lab.golden_snapshot.build_snapshot`.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from llm_lab.golden_snapshot import SnapshotError, build_snapshot, read_snapshot, write_snapshot
from llm_lab.replay import Reply, Scene
from llm_lab.training.examples import Example

TARGET_MODEL = "opus"
# A target was never sent to a model, so it has no request to fingerprint.
WRITTEN_REQUEST_SHA = "written"
_DIGEST_LENGTH = 10
_FIRST_SEVEN_QUESTION_BATCH = 3


def target_key(example: Example) -> str:
    """Name the written target of a scene by the text it holds today.

    Args:
        example: A ladder example.
    Returns:
        ``<scene>@opus-<first 10 hex of the SHA-256 of the target text>``.
    """
    digest = hashlib.sha256(example.target.npc_response.encode("utf-8")).hexdigest()[:_DIGEST_LENGTH]
    return f"{example.id}@{TARGET_MODEL}-{digest}"


def target_reply(example: Example) -> Reply:
    """Wrap a written target as a reply, so it is frozen by the same code as a model's reply."""
    return Reply(
        scene=example.id, model=TARGET_MODEL, digest="", request_sha=WRITTEN_REQUEST_SHA,
        text=example.target.npc_response, problem=None, prompt_tokens=0, seconds=0.0,
    )


def _batch_numbers(golden_dir: Path) -> list[int]:
    return sorted(int(path.stem.removeprefix("batch_")) for path in golden_dir.glob("batch_[0-9][0-9].json"))


def _frozen_keys(golden_dir: Path, numbers: Sequence[int]) -> set[str]:
    keys: set[str] = set()
    for number in numbers:
        batch_file = json.loads((golden_dir / f"batch_{number:02}.json").read_text(encoding="utf-8"))
        keys |= set(batch_file.values())
        snapshot = golden_dir / f"batch_{number:02}_scenes.jsonl"
        if snapshot.exists():
            keys |= {item.key for item in read_snapshot(snapshot)}
    return keys


def target_batch(golden_dir: Path, examples: Mapping[str, Example], scenes: Mapping[str, Scene]) -> int:
    """Freeze every target that no batch holds yet as the next batch; write nothing when there is none.

    Args:
        golden_dir: Where batch files and snapshots live.
        examples: Ladder examples by scene key, in file order.
        scenes: Expanded scenes by scene key.
    Returns:
        Exit code: 0 on success or when there is nothing new, 1 when the batch cannot be built.
    """
    numbers = _batch_numbers(golden_dir)
    known = _frozen_keys(golden_dir, numbers)
    fresh = [example for example in examples.values() if target_key(example) not in known]
    if not fresh:
        sys.stdout.write("no new targets\n")
        return 0
    number = max([*numbers, _FIRST_SEVEN_QUESTION_BATCH - 1]) + 1
    numbered = {position: target_key(example) for position, example in enumerate(fresh, 1)}
    replies = {target_key(example): target_reply(example) for example in fresh}
    try:
        items = build_snapshot(numbered, replies, examples, scenes, number=number)
        _write_batch_file(golden_dir / f"batch_{number:02}.json", numbered)
        write_snapshot(golden_dir / f"batch_{number:02}_scenes.jsonl", items)
    except (SnapshotError, OSError) as error:
        sys.stderr.write(f"no batch built: {error}\n")
        return 1
    sys.stdout.write(f"batch {number}: {len(items)} targets\n")
    return 0


def _write_batch_file(path: Path, numbered: Mapping[int, str]) -> None:
    """Write a batch file in one step; an existing one is never replaced."""
    if path.exists():
        raise SnapshotError(f"{path.name} already exists; a batch is never rewritten")
    temp = path.with_name(f".{path.name}.tmp")
    try:
        temp.write_text(json.dumps(numbered, indent=1) + "\n", encoding="utf-8", newline="\n")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
