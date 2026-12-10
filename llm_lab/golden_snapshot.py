"""
Module: golden_snapshot
Layer: tooling (llm_lab)
Purpose: Freeze the scenes of a label batch next to their labels, and flag any later edit to a labelled scene.
Does NOT: render or store labels; `llm_lab.label_batch` renders and `llm_lab.golden_labels` stores them.
Dependencies: hashlib, json, pathlib, pydantic, llm_lab.replay, llm_lab.review_items, llm_lab.training.examples
Used by: llm_lab.__main__, llm_lab.golden_commands, llm_lab.label_batch
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from llm_lab.replay import Reply, Scene
from llm_lab.review_items import context_facts
from llm_lab.training.examples import Example, turn_facts


class SnapshotError(ValueError):
    """A scene snapshot cannot be written or read."""


class SnapshotItem(BaseModel):
    """One labelled reply with everything needed to show and judge it without the ladders YAML."""

    model_config = ConfigDict(frozen=True)

    batch: int
    number: int
    key: str
    scene: str
    model: str
    npc_name: str
    player: str
    reply: str
    facts: dict[str, list[str]]
    context: dict[str, Any]
    request_sha: str
    scene_sha: str


def scene_sha(scene: Scene) -> str:
    """Fingerprint what a scene shows the NPC, apart from the engine's prompt text.

    Args:
        scene: An expanded scene.
    Returns:
        SHA-256 of the player line and the context; a prompt rewrite does not change it.
    """
    canonical = json.dumps(
        {"player": scene.player_message, "context": scene.context}, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_snapshot(
    batch: Mapping[int, str], replies: Mapping[str, Reply], examples: Mapping[str, Example],
    scenes: Mapping[str, Scene], *, number: int,
) -> list[SnapshotItem]:
    """Freeze every reply of a batch together with its scene.

    Args:
        batch: Example number to reply key.
        replies: Reply by reply key.
        examples: Ladder example by scene key.
        scenes: Expanded scene by scene key.
        number: The batch number.
    Returns:
        One item per reply, in numbered order.
    Raises:
        SnapshotError: If a reply or a scene of the batch is missing or has no text.
    """
    items = []
    for position, key in sorted(batch.items()):
        reply = replies.get(key)
        if reply is None or reply.text is None or reply.scene not in scenes or reply.scene not in examples:
            raise SnapshotError(f"#{position} {key}: reply or scene is missing")
        scene, context = scenes[reply.scene], scenes[reply.scene].context
        items.append(SnapshotItem(
            batch=number, number=position, key=key, scene=reply.scene, model=reply.model,
            npc_name=context["npc"]["profile"]["name"], player=examples[reply.scene].player, reply=reply.text,
            facts=context_facts(context) | turn_facts(examples[reply.scene]), context=context,
            request_sha=reply.request_sha, scene_sha=scene_sha(scene),
        ))
    return items


def write_snapshot(path: Path, items: Sequence[SnapshotItem]) -> None:
    """Write a snapshot; an existing one is never replaced.

    Args:
        path: The snapshot file.
        items: Items to store, one line each.
    Raises:
        SnapshotError: If the file already exists.
        OSError: If it cannot be written; a half-written file is never left under the final name.
    """
    if path.exists():
        raise SnapshotError(f"{path.name} already exists; a snapshot is never rewritten")
    temp = path.with_name(f".{path.name}.tmp")
    try:
        with temp.open("w", encoding="utf-8", newline="\n") as handle:
            handle.writelines(item.model_dump_json() + "\n" for item in items)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def read_snapshot(path: Path) -> list[SnapshotItem]:
    """Read a snapshot.

    Args:
        path: The snapshot file.
    Returns:
        Its items in file order.
    Raises:
        SnapshotError: If the file is missing or a line is invalid.
    """
    if not path.exists():
        raise SnapshotError(f"no snapshot at {path.name}")
    try:
        return [SnapshotItem.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip()]
    except ValidationError as error:
        raise SnapshotError(f"{path.name} is not a valid snapshot: {error}") from error


def check_snapshot(items: Sequence[SnapshotItem], scenes: Mapping[str, Scene]) -> list[str]:
    """Find labelled scenes that were edited or deleted since their replies were labelled.

    Args:
        items: Snapshot items.
        scenes: The live expanded scenes by scene key.
    Returns:
        One problem per item; empty when every scene is as it was.
    """
    problems = []
    for item in items:
        where = f"batch {item.batch} #{item.number}"
        live = scenes.get(item.scene)
        if live is None:
            problems.append(f"{item.scene} was deleted after replies to it were labelled ({where}); "
                            "restore it and add the change as a new variant id")
        elif scene_sha(live) != item.scene_sha:
            problems.append(f"{item.scene} was edited after replies to it were labelled ({where}); "
                            "restore it and add the change as a new variant id")
    return problems
