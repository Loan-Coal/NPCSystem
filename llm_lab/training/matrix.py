"""
Layer: tooling (llm_lab)
Purpose: Expand one player line into several NPCs and contexts, each with a good reply and bad ones.
Does NOT: combine features automatically; every combination is written, because its right reply differs.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from llm_lab.training.examples import Example


def load_matrix(path: Path) -> list[Example]:
    """Read the groups and join each variant with its group's player line.

    Args:
        path: YAML list of groups with id, player and variants.
    Returns:
        One example per variant, in file order; its id is the group id and the variant id.
    Raises:
        ValueError: If a bad reply is both written and borrowed, or borrowed from an unknown variant.
    """
    return [example for group in yaml.safe_load(path.read_text(encoding="utf-8")) for example in _expand(group)]


def _expand(group: dict[str, Any]) -> list[Example]:
    good = {variant["id"]: variant["target"]["npc_response"] for variant in group["variants"]}
    return [
        Example.model_validate(
            variant
            | {
                "id": f"{group['id']}_{variant['id']}",
                "player": group["player"],
                **{key: group[key] for key in ("split", "source") if key in group},
                "rejected": [_rejected(raw, good) for raw in variant["rejected"]],
            }
        )
        for variant in group["variants"]
    ]


def _rejected(raw: dict[str, Any], good: dict[str, str]) -> dict[str, Any]:
    """Return a bad reply, copying the text when it is another variant's good one."""
    if ("like" in raw) == ("reply" in raw):
        raise ValueError(f"a bad reply needs either 'reply' or 'like': {raw}")
    if "reply" in raw:
        return raw
    if raw["like"] not in good:
        raise ValueError(f"no variant {raw['like']!r} in this group")
    return {"reply": good[raw["like"]], "flaw": raw["flaw"], "note": raw["note"]}
