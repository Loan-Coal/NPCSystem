"""
Module: drive
Layer: tooling (llm_lab)
Purpose: Say each eval case's player line to the engine once, as a stranger, and pair it with the prompt it caused.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import yaml
from pydantic import BaseModel, ConfigDict

from llm_lab.capture.capture_file import PLAYER_PREFIX, CapturedCall, CaptureError, check_clean
from llm_lab.capture.recorder import Recorder

_CHARACTERS = "/v1/graph/nodes/Character"


class Case(BaseModel):
    """One player line for one NPC."""

    model_config = ConfigDict(frozen=True)

    key: str
    npc_id: str
    player_message: str


def load_cases(folder: Path) -> list[Case]:
    """Read the eval cases; the same line to the same NPC is kept once.

    Args:
        folder: Folder of case_*.yaml files.
    Returns:
        Cases in file-name order.
    Raises:
        CaptureError: If the folder has no cases.
    """
    cases: dict[tuple[str, str], Case] = {}
    for path in sorted(folder.glob("case_*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        case = Case(
            key=data["case_id"], npc_id=data["seed"]["npc_id"], player_message=data["input"]["player_message"]
        )
        cases.setdefault((case.npc_id, case.player_message), case)
    if not cases:
        raise CaptureError(f"no cases in {folder}")
    return list(cases.values())


def capture_cases(
    engine: httpx.Client, recorder: Recorder, cases: Sequence[Case]
) -> tuple[list[tuple[CapturedCall, dict[str, Any]]], list[str]]:
    """Ask every case once, stopping at the first sign that a prompt is not a clean first meeting.

    Args:
        engine: Client for the engine, with its address and key set.
        recorder: The recorder the engine uses as its LLM.
        cases: Cases to ask.
    Returns:
        Each call with the full body the engine sent, and the keys of cases whose NPC is not in the world.
    Raises:
        CaptureError: If the engine fails, or sends anything but one full request per case.
    """
    captured = []
    skipped = []
    for number, case in enumerate(cases, 1):
        if engine.get(f"{_CHARACTERS}/{case.npc_id}").status_code == httpx.codes.NOT_FOUND:
            skipped.append(case.key)
            continue
        # The id is part of the prompt, so it must not hint at what the case tests.
        player_id = f"{PLAYER_PREFIX}{number:03}"
        _post(engine, case.key, _CHARACTERS, {"properties": _player(player_id)})
        recorder.take()
        reply = _post(engine, case.key, "/v1/dialogue", {
            "player_id": player_id, "npc_id": case.npc_id, "player_message": case.player_message,
        })
        bodies = recorder.take()
        if len(bodies) != 1:
            raise CaptureError(f"{case.key}: expected one LLM request, the engine sent {len(bodies)} LLM requests")
        level = reply.get("data", {}).get("degradation_level")
        if level != "full":
            raise CaptureError(f"{case.key}: the engine answered at level {level!r}, not 'full'")
        call = CapturedCall(**case.model_dump(), player_id=player_id, prompt=bodies[0]["prompt"])
        check_clean(call)
        captured.append((call, bodies[0]))
    return captured, skipped


def _post(engine: httpx.Client, key: str, path: str, body: dict[str, Any]) -> dict[str, Any]:
    response = engine.post(path, json=body)
    if response.is_error:
        raise CaptureError(f"{key}: POST {path} answered {response.status_code}: {response.text[:300]}")
    return dict(response.json())


def _player(player_id: str) -> dict[str, Any]:
    """Return a stranger with the same traits the eval harness gives its player."""
    now = datetime.now(timezone.utc).isoformat()
    return {
        "id": player_id, "name": player_id, "archetype": "player", "biography": "The player character.",
        "is_player": True, "is_active": True, "gossipy": 50, "credulity": 50, "honesty": 50,
        "current_mood": "neutral", "voice_descriptor": None,
        "created_at": now, "updated_at": now, "last_graph_updated_at": now,
    }
