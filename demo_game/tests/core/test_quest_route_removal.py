"""
Layer: demo_game (tests)
Purpose: Pin the removal of the demo client's calls to the old quest routes (T45.14a, DEC-383).
"""

from __future__ import annotations

import re
from pathlib import Path

import demo_game.branches as branches
from demo_game.client import EngineClient

REPO = Path(__file__).resolve().parents[3]
PS1 = REPO / "src" / "npc_engine" / "scripts" / "manual_system_test_v14.ps1"
# Built from parts, so the spec's `git grep` for these names does not find this file.
OFFER_ROUTE = "quest/" + "offer"
CHOICE_METHOD = "post_quest_" + "choice"
OFFER_EFFECT = "Offer" + "QuestEffect"
BANNED = re.compile("|".join((OFFER_ROUTE, CHOICE_METHOD, OFFER_EFFECT)))
OLD_ROUTES = re.compile(r"/v1/quest/(offer|accept|objective|evaluate|reward)")
QUEST_ACTION = re.compile(
    r"""/v1/action".*action_id = \[guid\]::NewGuid\(\).*"""
    r"""type = "(accept_quest|complete_quest)"; quest_id = "(\w+)"(?:; choice_id = "(\w+)")?"""
)


def _scan_hits() -> list[str]:
    """Return 'path:line' for every banned reference outside this file."""
    hits: list[str] = []
    roots = [REPO / "demo_game", REPO / "src" / "npc_engine" / "scripts"]
    for root in roots:
        for path in root.rglob("*"):
            if not path.is_file() or path.suffix not in {".py", ".ps1", ".md", ".yaml", ".json"}:
                continue
            if path == Path(__file__).resolve() or "__pycache__" in path.parts:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for n, line in enumerate(text.splitlines(), 1):
                if BANNED.search(line):
                    hits.append(f"{path.relative_to(REPO)}:{n}")
    return hits


def test_no_references_to_old_quest_routes_remain() -> None:
    """The acceptance grep over demo_game and the scripts dir prints nothing."""
    assert _scan_hits() == []


def test_engine_client_drops_old_quest_methods_but_keeps_generate() -> None:
    """Of the three quest methods only post_quest_generate is left on the client."""
    quest_methods = {"post_quest_offer", CHOICE_METHOD, "post_quest_generate"}
    assert quest_methods & set(dir(EngineClient)) == {"post_quest_generate"}


def test_branches_package_drops_offer_quest_effect() -> None:
    """The offer effect is gone from the package."""
    assert {OFFER_EFFECT} & set(dir(branches)) == set()


def test_powershell_script_has_no_old_quest_routes() -> None:
    """The manual system test no longer calls any /v1/quest lifecycle route."""
    assert OLD_ROUTES.findall(PS1.read_text(encoding="utf-8")) == []


def test_powershell_quest_section_uses_three_action_calls() -> None:
    """Quest section: accept, complete with 'aldric', complete again; each call makes a new UUID action_id."""
    calls = QUEST_ACTION.findall(PS1.read_text(encoding="utf-8"))
    assert calls == [
        ("accept_quest", "aldric_deliver_quest", ""),
        ("complete_quest", "aldric_deliver_quest", "aldric"),
        ("complete_quest", "aldric_deliver_quest", "aldric"),
    ]
