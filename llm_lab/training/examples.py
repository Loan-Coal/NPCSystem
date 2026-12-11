"""
Module: examples
Layer: tooling (llm_lab)
Purpose: Read written training examples and expand them to the context the engine would send.
Does NOT: store prompt text, so a changed prompt never makes the examples stale.
Dependencies: pathlib, pydantic, yaml, llm_lab.replay
Used by: llm_lab.training.checks, llm_lab.training.__main__
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict

from llm_lab.golden_labels import Problem
from llm_lab.replay import DialogueGeneration, Scene
from npc_engine.engines.dialogue.system_state_context import SaleItem, SystemStateContext  # isort: skip

_PLAYER = "player_training"
_START = '{"year": 1, "season": "spring", "day": 1, "time_of_day": "morning"}'


class _Strict(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Memory(_Strict):
    """Something that happened to the NPC."""

    content: str
    age: Literal["recent", "long_past"]


class News(_Strict):
    """An event as the NPC knows it."""

    account: str
    rumour: bool = False


class Npc(_Strict):
    """One invented character."""

    name: str
    archetype: str
    location: str
    biography: str
    voice: str
    beliefs: list[str]
    goals: list[str]
    memories: list[Memory]
    news: list[News]
    nearby: list[str]


class World(_Strict):
    """One invented world. It is used for training only, never for testing."""

    epoch: Literal["age_of_peace", "war", "famine", "plague"]
    conditions: list[str]
    npcs: dict[str, Npc]


class Trade(_Strict):
    """A trade in progress for one item of the NPC's stock, which also gives its price."""

    item_id: str
    current_offer: int


class Quest(_Strict):
    """The quest the player is on."""

    quest_id: str
    title: str
    status: Literal["accepted", "in_progress"]


class Rejected(_Strict):
    """A reply the model should not give in this scene."""

    reply: str
    flaw: Problem
    note: str


class Example(_Strict):
    """One player line and the complete output the model should give."""

    id: str
    split: Literal["train", "validation", "test"]
    source: Literal["opus", "owner", "play_session", "knudge"]
    tests: str
    npc: str
    player: str
    relation: tuple[int, int, int] = (0, 0, 0)
    chat: list[str] = []
    stock: list[SaleItem] = []
    trade: Trade | None = None
    quest: Quest | None = None
    news: list[News] | None = None  # replaces what the NPC knows; None keeps the world's version
    memories: list[Memory] | None = None  # replaces the NPC's memories; None keeps the world's
    epoch: Literal["age_of_peace", "war", "famine", "plague"] | None = None  # None keeps the world's
    conditions: list[str] | None = None  # None keeps the world's
    target: DialogueGeneration
    rejected: list[Rejected] = []


def load_worlds(path: Path) -> dict[str, World]:
    """Read the invented worlds.

    Args:
        path: YAML file of world id to world.
    Returns:
        Worlds by id.
    """
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return {name: World.model_validate(world) for name, world in raw.items()}


def load_examples(path: Path) -> list[Example]:
    """Read the written examples.

    Args:
        path: YAML list of examples.
    Returns:
        Examples in file order.
    """
    return [Example.model_validate(raw) for raw in yaml.safe_load(path.read_text(encoding="utf-8"))]


def to_scene(example: Example, worlds: dict[str, World]) -> Scene:
    """Expand an example to what the engine would send for this turn.

    Args:
        example: The written example.
        worlds: All worlds.
    Returns:
        A scene that `llm_lab.replay.build_request` turns into a prompt.
    Raises:
        KeyError: If no world has the NPC.
        ValueError: If the NPC trades an item it does not have.
    """
    world = next((w for w in worlds.values() if example.npc in w.npcs), None)
    if world is None:
        raise KeyError(example.npc)
    trust, fear, affection = example.relation
    known = world.npcs[example.npc].news if example.news is None else example.news
    context: dict[str, Any] = {
        "active_quest": _quest(example),
        "nearby_npcs": [
            {"archetype": world.npcs[n].archetype, "faction": "neutral", "id": n, "name": world.npcs[n].name}
            for n in world.npcs[example.npc].nearby
        ],
        "npc": _mind(example.npc, _npc(example, world)),
        "npc_known_events": [
            {"distorted_summary": news.account, "knowledge_state": "rumor" if news.rumour else "knows"}
            for news in known
        ],
        "player_relation": {
            "affection": affection, "fear": fear, "interaction_count": len(example.chat) // 2,
            "relevance_score": 0.0, "trust": trust,
        },
        "player_reputation": [], "propagated_reputation": [],
        "recent_session_turns": example.chat,
        "retrieved_context": [
            {"archetype": other.archetype, "biography": other.biography, "current_mood": "neutral", "id": i, "name": other.name}
            for i, other in world.npcs.items() if i != example.npc
        ],
        "system_state": _system_state(example),
        "world": {
            "active_conditions": world.conditions if example.conditions is None else example.conditions, "day": 1,
            "epoch": example.epoch or world.epoch, "faction_standings": {},
            "game_time_seconds": 2, "id": "world", "max_event_severity": 30, "quest_generation_rate": 0.5,
            "season": "spring", "tick_id": 2, "time_of_day": "morning", "weather": "clear", "year": 1,
        },
    }
    if example.trade:
        context = {"active_negotiation": _negotiation(example), **context}
    return Scene(
        key=example.id, npc_id=example.npc, player_id=_PLAYER, player_message=example.player, context=context
    )


def _npc(example: Example, world: World) -> Npc:
    npc = world.npcs[example.npc]
    return npc if example.memories is None else npc.model_copy(update={"memories": example.memories})


def _mind(npc_id: str, npc: Npc) -> dict[str, Any]:
    return {
        "beliefs": [
            {"confidence": 75, "content": text, "created_at_game_time": _START, "id": f"bel_{npc_id}_{i}", "is_deception": False}
            for i, text in enumerate(npc.beliefs)
        ],
        "emotion": {"current_mood": "neutral"},
        "goals": [
            {"created_at_game_time": _START, "description": text, "id": f"goal_{npc_id}_{i}", "status": "active",
             "target_id": "", "urgency": 70 - 15 * i}
            for i, text in enumerate(npc.goals)
        ],
        "memories": [
            {"age": memory.age, "content": memory.content, "created_at_game_time": _START, "emotional_charge": 60,
             "id": f"mem_{npc_id}_{i}", "is_historical": memory.age == "long_past", "occurred_at_game_time": _START,
             "vividness": 80}
            for i, memory in enumerate(npc.memories)
        ],
        "player_memories": [],
        "profile": {
            "archetype": npc.archetype, "biography": npc.biography, "current_location": npc.location,
            "current_mood": "neutral", "faction": "neutral", "id": npc_id, "name": npc.name,
            "voice_descriptor": npc.voice,
        },
        "top_need": None,
    }


def _quest(example: Example) -> dict[str, Any]:
    if example.quest is None:
        return {}
    return {**example.quest.model_dump(), "player_id": _PLAYER, "reward_source_id": example.npc}


def _system_state(example: Example) -> dict[str, Any]:
    state = SystemStateContext(
        npc_can_trade=bool(example.stock), npc_item_count=len(example.stock), items_for_sale=tuple(example.stock),
        player_quest_status=example.quest.status if example.quest else None,
    ).model_dump(mode="json")
    state.pop("items_npc_would_buy")  # scenes never sell; keeps the labelled scene hashes unchanged
    return state


def _negotiation(example: Example) -> dict[str, Any]:
    trade = example.trade
    item = next((item for item in example.stock if trade and item.id == trade.item_id), None)
    if trade is None or item is None:
        raise ValueError(f"{example.id}: the traded item is not in stock")
    return {
        "item_id": item.id, "item_type": item.type, "seller_id": example.npc,
        "center_price": item.price, "threshold": item.price, "current_offer": trade.current_offer,
        "moves": [{"kind": "currency_offer", "value": trade.current_offer, "accepted": False}],
        "status": "open", "accumulated_band": 0.0,
    }


def turn_facts(example: Example) -> dict[str, list[str]]:
    """Return what a reviewer needs about this turn beyond the NPC's own context.

    Args:
        example: The written example.
    Returns:
        Heading to lines: what is tested, feelings, stock, trade, quest and chat so far.
    """
    trust, fear, affection = example.relation
    facts = {"Testing": [example.tests], "Feels about player": [f"trust {trust}, fear {fear}, affection {affection}"]}
    if example.stock:
        facts["For sale"] = [f"{item.name}, {item.price} coins" for item in example.stock]
    if example.trade:
        facts["Trade"] = [f"{example.trade.item_id}: player offered {example.trade.current_offer}, not accepted"]
    if example.quest:
        facts["Player's quest"] = [f"{example.quest.title} ({example.quest.status.replace('_', ' ')})"]
    if example.chat:
        facts["Chat so far"] = [turn.replace("npc:", "NPC:").replace("player:", "Player:") for turn in example.chat]
    return facts
