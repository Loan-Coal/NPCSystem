"""
Module: drive
Layer: tooling (llm_lab)
Purpose: Say each eval case's player line to the engine once, as a stranger, and pair it with the prompt it caused.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import httpx
import yaml
from pydantic import BaseModel, ConfigDict

from llm_lab.capture.capture_file import CapturedCall, CaptureError, check_clean
from llm_lab.capture.recorder import Recorder

# The modules in evals/ import each other by bare name, so that folder must be importable.
sys.path.append(str(Path(__file__).resolve().parents[2] / "evals"))

from preconditions import PreconditionError, ensure_player_node, npc_exists, player_for_case  # noqa: E402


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
    for case in cases:
        if not npc_exists(engine, "", case.npc_id):
            skipped.append(case.key)
            continue
        player_id = player_for_case(case.key)
        try:
            ensure_player_node(engine, "", player_id)
        except PreconditionError as error:
            raise CaptureError(f"{case.key}: {error}") from error
        recorder.take()
        response = engine.post("/v1/dialogue", json={
            "player_id": player_id, "npc_id": case.npc_id, "player_message": case.player_message,
        })
        if response.is_error:
            raise CaptureError(f"{case.key}: the engine answered {response.status_code}: {response.text[:300]}")
        bodies = recorder.take()
        if len(bodies) != 1:
            raise CaptureError(f"{case.key}: expected one LLM request, the engine sent {len(bodies)} LLM requests")
        level = response.json().get("data", {}).get("degradation_level")
        if level != "full":
            raise CaptureError(f"{case.key}: the engine answered at level {level!r}, not 'full'")
        call = CapturedCall(**case.model_dump(), player_id=player_id, prompt=bodies[0]["prompt"])
        check_clean(call)
        captured.append((call, bodies[0]))
    return captured, skipped
