"""
Layer: tooling (llm_lab)
Purpose: Check that every example's world and line group sit in the split `splits.yaml` assigns them.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml


def _owners(assignment: dict[str, list[str]]) -> dict[str, list[str]]:
    owners: dict[str, list[str]] = {}
    for split, names in assignment.items():
        for name in names:
            owners.setdefault(name, []).append(split)
    return owners


def check_split(paths: Sequence[Path], splits_path: Path, worlds_path: Path) -> list[str]:
    """Compare matrix files with the split assignment.

    Args:
        paths: Matrix YAML files (groups with variants).
        splits_path: `splits.yaml`: `worlds` and `line_groups`, each mapping a split name to a list of ids.
        worlds_path: `worlds.yaml`, to find the world of each example's NPC.
    Returns:
        One line per problem; empty when all is consistent.
    """
    splits = yaml.safe_load(splits_path.read_text(encoding="utf-8"))
    worlds = yaml.safe_load(worlds_path.read_text(encoding="utf-8"))
    world_owner, group_owner = _owners(splits["worlds"]), _owners(splits["line_groups"])
    npc_world = {npc: name for name, world in worlds.items() for npc in world["npcs"]}
    problems = [f"line group {g!r} is assigned to several splits: {s}" for g, s in group_owner.items() if len(s) > 1]
    problems += [f"world {w!r} is assigned to several splits: {s}" for w, s in world_owner.items() if len(s) > 1]
    problems += [f"world {w!r} is not in splits.yaml" for w in worlds if w not in world_owner]
    seen: dict[str, set[str]] = {}
    for path in paths:
        groups: list[dict[str, Any]] = yaml.safe_load(path.read_text(encoding="utf-8"))
        for group in groups:
            seen.setdefault(group["id"], set()).add(group["split"])
            problems += _group_problems(group, npc_world, world_owner, group_owner)
    problems += [f"line group {g!r} spans splits {sorted(s)}" for g, s in seen.items() if len(s) > 1]
    return list(dict.fromkeys(problems))


def _group_problems(
    group: dict[str, Any], npc_world: dict[str, str], world_owner: dict[str, list[str]], group_owner: dict[str, list[str]]
) -> list[str]:
    gid, split = group["id"], group["split"]
    problems = []
    if gid not in group_owner:
        problems.append(f"line group {gid!r} is not in splits.yaml")
    elif split not in group_owner[gid]:
        problems.append(f"line group {gid!r} is marked {split} but splits.yaml assigns it to {group_owner[gid]}")
    for variant in group["variants"]:
        world = npc_world.get(variant["npc"])
        owner = world_owner.get(world, [])
        if "never_train" in owner:
            problems.append(f"{gid}_{variant['id']} uses world {world!r}, which is never_train")
        elif world is not None and split not in owner:
            problems.append(f"{gid}_{variant['id']}: world {world!r} is in {owner or 'no split'} but line group {gid!r} is {split}")
    return problems
