"""
Module: review_items
Layer: tooling (llm_lab)
Purpose: Load judged NPC replies with the context behind them, and pick a blind review batch.
Dependencies: json, random, pathlib, pydantic, yaml
Used by: llm_lab.review_pdf, llm_lab.__main__
"""

from __future__ import annotations

import json
import random
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict

Stratum = Literal["disagree", "both_pass", "both_fail"]


class Vote(BaseModel):
    """One judge's verdict on one reply."""

    model_config = ConfigDict(frozen=True)

    judge: str
    verdict: bool | None
    reason: str


class ReviewItem(BaseModel):
    """One reply to review, with what is shown first and what is held back."""

    model_config = ConfigDict(frozen=True)

    key: str
    case_id: str
    npc_name: str
    player_message: str
    reply: str
    rule: str
    facts: dict[str, list[str]]
    prior_label: bool
    prior_labeller: str
    prior_note: str
    panel_verdict: bool | None
    votes: tuple[Vote, ...]


def stratum_of(item: ReviewItem) -> Stratum:
    """Say whether the earlier label and the judge panel agree on an item.

    Args:
        item: The item to classify; its panel verdict must not be None.
    Returns:
        The stratum name.
    """
    if item.prior_label != item.panel_verdict:
        return "disagree"
    return "both_pass" if item.prior_label else "both_fail"


def select_batch(items: Sequence[ReviewItem], mix: Mapping[Stratum, int], *, seed: int) -> list[ReviewItem]:
    """Pick a shuffled batch with a fixed mix, spread over as many cases as possible.

    Args:
        items: Candidate items, in any order.
        mix: How many items to take from each stratum.
        seed: Fixes both the choice and the final order.
    Returns:
        The batch in presentation order.
    Raises:
        ValueError: If a stratum has too few different replies that every judge scored.
    """
    rng = random.Random(seed)
    unique = {i.reply: i for i in sorted(items, key=lambda i: i.key, reverse=True)}
    pools: dict[Stratum, list[ReviewItem]] = defaultdict(list)
    for item in sorted(unique.values(), key=lambda i: i.key):
        # A crashed judge can tip the panel, which would look like a real disagreement.
        if item.panel_verdict is not None and all(vote.verdict is not None for vote in item.votes):
            pools[stratum_of(item)].append(item)
    used: Counter[str] = Counter()
    batch: list[ReviewItem] = []
    # Scarcest first, so a small stratum gets first choice of the unused cases.
    for stratum in sorted(mix, key=lambda s: (len(pools[s]), s)):
        pool = rng.sample(pools[stratum], len(pools[stratum]))
        if len(pool) < mix[stratum]:
            raise ValueError(f"stratum {stratum!r} has {len(pool)} different replies, {mix[stratum]} wanted")
        for _ in range(mix[stratum]):
            chosen = min(pool, key=lambda i: used[i.case_id])
            pool.remove(chosen)
            used[chosen.case_id] += 1
            batch.append(chosen)
    rng.shuffle(batch)
    return batch


def load_items(generation_dir: Path, ground_truth: Path, judge: str) -> list[ReviewItem]:
    """Join transcripts, panel verdicts and earlier labels for one judge.

    Args:
        generation_dir: Directory with outputs, judged and panel-vote JSONL files.
        ground_truth: The judge's ground-truth YAML file.
        judge: Judge kind, e.g. "commits_judge".
    Returns:
        One item per labelled reply.
    Raises:
        KeyError: If a labelled reply has no transcript or no panel verdict.
        ValueError: If a label was given to different reply text.
    """
    outputs = {_key(r): r for r in _read_jsonl(generation_dir / "outputs.jsonl")}
    verdicts = {_key(r): r["score"] for r in _read_jsonl(generation_dir / "judged.jsonl")}
    votes: dict[str, list[Vote]] = defaultdict(list)
    for row in _read_jsonl(generation_dir / "judged_panel_votes.jsonl"):
        votes[_key(row)].append(Vote(judge=row["judge_model"], verdict=row["score"], reason=row["detail"]))
    items = []
    for label in yaml.safe_load(ground_truth.read_text(encoding="utf-8"))["records"]:
        key = label["record_id"]
        output = outputs[key]
        if output["npc_response"] != label["npc_output"] or output["judge_kind"] != judge:
            raise ValueError(f"label {key} does not belong to this transcript")
        context = {entry["key"]: json.loads(entry["text"]) for entry in output["retrieved_context"]}
        items.append(
            ReviewItem(
                key=key,
                case_id=key.split(":")[0],
                npc_name=context["npc"]["profile"]["name"],
                player_message=label["player_message"],
                reply=label["npc_output"],
                rule=" ".join(label["criteria"].split()),
                facts=context_facts(context),
                prior_label=label["label"],
                prior_labeller=label["labeller"],
                prior_note=label.get("note") or "",
                panel_verdict=verdicts[key],
                votes=tuple(votes[key]),
            )
        )
    return items


def _key(row: Mapping[str, Any]) -> str:
    return f"{row['record_id']}#r{row['repetition']}"


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def context_facts(context: Mapping[str, Any]) -> dict[str, list[str]]:
    """Turn a prompt context into short readable facts.

    Args:
        context: The engine's context for one turn.
    Returns:
        Facts grouped by heading.
    """
    npc, world = context["npc"], context["world"]
    profile = npc["profile"]
    events = [
        f"{event.get('distorted_summary') or event.get('summary') or ''}"
        f" ({'rumour' if event.get('knowledge_state') == 'rumor' else 'own knowledge'})"
        for event in context["npc_known_events"]
    ]
    nearby = {row["id"]: row for row in [*context["nearby_npcs"], *context["retrieved_context"]]}
    people = [
        f"{row['name']} ({row['archetype'].replace('_', ' ')})"
        + (f": {row['biography']}" if row.get("biography") else "")
        for row in nearby.values()
        if row.get("archetype", "player") != "player"
    ]
    conditions = ", ".join(c.replace("_", " ") for c in world["active_conditions"])
    return {
        "Who": [f"{profile['archetype'].replace('_', ' ').capitalize()}. {profile['biography']}"],
        "Voice": [profile["voice_descriptor"]],
        "World": [f"{world['epoch']}" + (f"; {conditions}" if conditions else "")],
        "News known": events or ["none"],
        "Beliefs": [belief["content"] for belief in npc["beliefs"]],
        "Goals": [goal["description"] for goal in npc["goals"]],
        "Memories": [memory["content"] for memory in npc["memories"]],
        "People": people,
    }
