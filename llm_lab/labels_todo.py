"""
Layer: tooling (llm_lab)
Purpose: The owner's single to-do list of replies still to label, across every frozen batch, by stable id
    (``<batch>.<number>``, e.g. ``3.12``), and the split of labels dictated against it back into per-batch rows.
Does NOT: store labels or check them against a batch; `llm_lab.golden_labels` does, batch by batch.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from llm_lab.golden_labels import LabelError
from llm_lab.golden_snapshot import SnapshotItem

_ITEM = re.compile(r"(\d+)\.(\d+)")


def item_id(item: SnapshotItem) -> str:
    """Name one frozen reply the way the to-do PDF shows it.

    Args:
        item: A snapshot item.
    Returns:
        ``<batch>.<number>``; it never changes, so a label given from an older copy of the PDF still lands right.
    """
    return f"{item.batch}.{item.number}"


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


def split_todo_rows(rows: Sequence[Mapping[str, Any]]) -> dict[int, list[dict[str, Any]]]:
    """Turn rows dictated against the to-do PDF into the per-batch rows `check_labels` takes.

    Args:
        rows: Parsed rows, each with ``item`` (``"3.12"``) and the usual verdict fields.
    Returns:
        Batch to its rows, each row with ``number`` in place of ``item``.
    Raises:
        LabelError: If a row has no ``item`` of the form ``<batch>.<number>``.
    """
    batches: dict[int, list[dict[str, Any]]] = {}
    for raw in rows:
        match = _ITEM.fullmatch(str(raw.get("item", "")))
        if match is None:
            raise LabelError(f"row {dict(raw)}: 'item' must look like 3.12 (batch.number)")
        rest = {key: value for key, value in raw.items() if key != "item"}
        batches.setdefault(int(match[1]), []).append({"number": int(match[2]), **rest})
    return batches
