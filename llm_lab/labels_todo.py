"""
Layer: tooling (llm_lab)
Purpose: The owner's single to-do list of replies still to label, across every frozen batch, by blind integer id
    (from `llm_lab.todo_registry`), and the split of labels dictated against it back into per-batch rows.
Does NOT: store labels or check them against a batch; `llm_lab.golden_labels` does, batch by batch.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from llm_lab.golden_labels import LabelError
from llm_lab.golden_snapshot import SnapshotItem
from llm_lab.todo_registry import Position, Registry

_INTEGER = re.compile(r"[0-9]+")


def ids_by_position(registry: Registry) -> dict[Position, int]:
    """Invert the registry: (batch, number) to its id."""
    return {position: key for key, position in registry.items()}


def item_id(item: SnapshotItem, ids: Mapping[Position, int]) -> str:
    """Name one frozen reply the way the to-do PDF shows it.

    Args:
        item: A snapshot item.
        ids: Id by (batch, number), from the registry.
    Returns:
        Its integer id; it never changes, so a label given from an older copy of the PDF still lands right.
    Raises:
        LabelError: If the reply has no id yet.
    """
    key = ids.get((item.batch, item.number))
    if key is None:
        raise LabelError(f"batch {item.batch} #{item.number} has no to-do id")
    return str(key)


def todo_items(snapshots: Iterable[Sequence[SnapshotItem]], labelled: set[str]) -> list[SnapshotItem]:
    """Return every frozen reply that has no label yet, by batch then number.

    Args:
        snapshots: The items of each frozen batch.
        labelled: Reply keys that already have a stored label.
    Returns:
        The replies still to label.
    """
    remaining = [item for items in snapshots for item in items if item.key not in labelled]
    return sorted(remaining, key=lambda item: (item.batch, item.number))


def todo_boxes(items: Sequence[SnapshotItem], registry: Registry) -> list[tuple[str, SnapshotItem]]:
    """Pair each reply with its id, in id order, which is the order of the PDF.

    Args:
        items: Replies still to label.
        registry: The id registry; every item must be in it.
    Returns:
        ``(id, item)`` pairs sorted by integer id.
    Raises:
        LabelError: If an item has no id.
    """
    ids = ids_by_position(registry)
    return sorted(((item_id(item, ids), item) for item in items), key=lambda box: int(box[0]))


def split_todo_rows(rows: Sequence[Mapping[str, Any]], registry: Registry) -> dict[int, list[dict[str, Any]]]:
    """Turn rows dictated against the to-do PDF into the per-batch rows `check_labels` takes.

    Args:
        rows: Parsed rows, each with ``item`` (an id, as an integer or a numeric string) and the verdict fields.
        registry: The id registry.
    Returns:
        Batch to its rows, each row with ``number`` in place of ``item``.
    Raises:
        LabelError: If a row has no integer ``item``, or an id the registry does not hold (named in the message).
    """
    batches: dict[int, list[dict[str, Any]]] = {}
    for raw in rows:
        value = raw.get("item")
        if isinstance(value, bool) or not _INTEGER.fullmatch(str(value)):
            raise LabelError(f"row {dict(raw)}: 'item' must be a to-do id, a whole number such as 12")
        known = int(str(value))
        if known not in registry:
            raise LabelError(f"row {dict(raw)}: 'item' {known} is not a known to-do id")
        batch, number = registry[known]
        rest = {key: item for key, item in raw.items() if key != "item"}
        batches.setdefault(batch, []).append({"number": number, **rest})
    return batches
