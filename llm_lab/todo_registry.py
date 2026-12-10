"""
Layer: tooling (llm_lab)
Purpose: The append-only registry that gives every reply still to label a blind integer id for the to-do PDF.
    ``golden/todo_ids.json`` maps an id (string key) to ``"<batch>.<number>"``; ids are shuffled across batches
    when first assigned, so neither the id nor the order says where a reply came from, and they never change.
Does NOT: render the to-do or store labels; `llm_lab.labels_todo` and `llm_lab.golden_labels` do.
"""

from __future__ import annotations

import json
import os
import random
import re
from collections.abc import Collection, Mapping, Sequence
from pathlib import Path

from llm_lab.golden_snapshot import SnapshotItem

ID_SEED = 20261210
REGISTRY_NAME = "todo_ids.json"
_POINTER = re.compile(r"(\d+)\.(\d+)")

Position = tuple[int, int]  # (batch, number)
Registry = Mapping[int, Position]


class RegistryError(ValueError):
    """The to-do id registry is malformed, or a write would change an id it already holds."""


def registry_path(golden_dir: Path) -> Path:
    """Name the registry file of a golden directory."""
    return golden_dir / REGISTRY_NAME


def _parse(raw: object, name: str) -> dict[int, Position]:
    if not isinstance(raw, dict):
        raise RegistryError(f"{name} must hold one JSON object of id to \"batch.number\"")
    parsed: dict[int, Position] = {}
    for key, pointer in raw.items():
        match = _POINTER.fullmatch(pointer) if isinstance(pointer, str) else None
        if not re.fullmatch(r"[0-9]+", str(key)) or match is None:
            raise RegistryError(f"{name}: bad entry {key!r}: {pointer!r}")
        parsed[int(key)] = (int(match[1]), int(match[2]))
    return parsed


def read_registry(path: Path) -> dict[int, Position]:
    """Read the registry.

    Args:
        path: The registry file; it may not exist yet.
    Returns:
        Id to (batch, number); empty when the file is missing.
    Raises:
        RegistryError: If the file is not valid JSON or has a malformed entry.
    """
    if not path.exists():
        return {}
    try:
        return _parse(json.loads(path.read_text(encoding="utf-8")), path.name)
    except json.JSONDecodeError as error:
        raise RegistryError(f"{path.name} is not valid JSON: {error}") from error


def assign_ids(registry: Registry, items: Sequence[SnapshotItem], *, seed: int = ID_SEED) -> dict[int, Position]:
    """Give the items that have no id the next integers, in a seeded shuffle of (batch, number) order.

    Args:
        registry: The ids given so far; none of them is changed.
        items: Replies still to label.
        seed: Fixes the shuffle.
    Returns:
        A new registry holding every old entry plus one for each item that had none.
    """
    known = set(registry.values())
    pending = sorted({(item.batch, item.number) for item in items} - known)
    random.Random(seed).shuffle(pending)
    first = max(registry, default=0) + 1
    return {**registry, **{first + offset: position for offset, position in enumerate(pending)}}


def write_registry(path: Path, registry: Registry) -> None:
    """Replace the registry file with a registry that keeps every entry the file holds, atomically.

    Args:
        path: The registry file.
        registry: The complete new registry.
    Raises:
        RegistryError: If an id on disk is missing from ``registry`` or points elsewhere; nothing is written.
        OSError: If it cannot be written; a half-written file is never left under the final name.
    """
    for key, position in read_registry(path).items():
        if registry.get(key) != position:
            raise RegistryError(f"refusing to rewrite {path.name}: id {key} would change; ids are append-only")
    text = json.dumps({str(key): f"{b}.{n}" for key, (b, n) in sorted(registry.items())}, indent=1) + "\n"
    temp = path.with_name(f".{path.name}.tmp")
    try:
        temp.write_text(text, encoding="utf-8", newline="\n")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def registry_problems(path: Path, existing: Collection[Position]) -> list[str]:
    """Find registry entries that point at no frozen reply, or at a reply another id already names.

    Args:
        path: The registry file; a missing file has no problems.
        existing: Every (batch, number) held by a seven-question snapshot.
    Returns:
        One problem per bad entry; empty when the registry is sound.
    """
    try:
        registry = read_registry(path)
    except RegistryError as error:
        return [str(error)]
    problems: list[str] = []
    seen: dict[Position, int] = {}
    for key, position in sorted(registry.items()):
        if position not in existing:
            problems.append(f"{path.name}: id {key} points at {position[0]}.{position[1]}, which is not in any batch")
        elif position in seen:
            problems.append(f"{path.name}: ids {seen[position]} and {key} both point at {position[0]}.{position[1]}")
        seen.setdefault(position, key)
    return problems
