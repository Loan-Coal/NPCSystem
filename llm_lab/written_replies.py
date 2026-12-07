"""
Module: written_replies
Layer: tooling (llm_lab)
Purpose: Turn written good and flawed replies into a blind review batch.
Dependencies: random, pathlib, pydantic, yaml, llm_lab.golden_labels, llm_lab.review_items
Used by: llm_lab.__main__
"""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict

from llm_lab.golden_labels import Problem
from llm_lab.review_items import ReviewItem

_AUTHOR = "claude-opus-5-5, as the author"


class WrittenPair(BaseModel):
    """A good reply and a subtly flawed one for the same scene."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    good: str
    flawed: str
    flaw: Problem
    note: str


def load_written(path: Path, scenes: Mapping[int, ReviewItem]) -> list[ReviewItem]:
    """Join the written replies with the scenes they were written for.

    Args:
        path: YAML file of scene number to pair.
        scenes: Scene number to an existing item that supplies the player line and facts.
    Returns:
        Two items per scene, the good one first. The intended verdict is held back like an earlier label.
    Raises:
        KeyError: If a reply was written for an unknown scene.
    """
    items = []
    for number, raw in yaml.safe_load(path.read_text(encoding="utf-8")).items():
        pair, scene = WrittenPair.model_validate(raw), scenes[number]
        for kind, reply, note in (("good", pair.good, ""), ("flawed", pair.flawed, f"{pair.flaw}: {pair.note}")):
            changes = {
                "key": f"{scene.key}/written_{kind}", "reply": reply, "prior_label": kind == "good",
                "prior_labeller": _AUTHOR, "prior_note": note, "panel_verdict": None, "votes": (),
            }
            items.append(scene.model_copy(update=changes))
    return items


def shuffle_written(items: Sequence[ReviewItem], *, seed: int) -> list[ReviewItem]:
    """Order the batch so that each half shows every scene once, with good and flawed mixed.

    Args:
        items: Output of `load_written`.
        seed: Fixes the order.
    Returns:
        The batch in presentation order.
    """
    rng = random.Random(seed)
    pairs = [rng.sample(items[start : start + 2], 2) for start in range(0, len(items), 2)]
    halves = [[pair[side] for pair in pairs] for side in (0, 1)]
    return [item for half in halves for item in rng.sample(half, len(half))]
