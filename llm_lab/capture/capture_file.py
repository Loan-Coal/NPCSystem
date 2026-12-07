"""
Module: capture_file
Layer: tooling (llm_lab)
Purpose: The saved form of a capture, and the checks that keep one case from leaking into another.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

_CASE_PLAYER = re.compile(r"player_[0-9a-f]{10}\b")  # Ids made by evals/preconditions.py:player_for_case.
_CONTEXT_LINE = "CONTEXT="


class CaptureError(RuntimeError):
    """The capture cannot be trusted, so nothing is saved."""


class CapturedCall(BaseModel):
    """One player line and the prompt the engine built for it."""

    model_config = ConfigDict(frozen=True)

    key: str
    npc_id: str
    player_id: str
    player_message: str
    prompt: str

    def context(self) -> dict[str, Any]:
        """Return what the NPC knew, as the engine wrote it in the prompt.

        Returns:
            The decoded context.
        Raises:
            CaptureError: If the prompt has no context line.
        """
        for line in self.prompt.splitlines():
            if line.startswith(_CONTEXT_LINE):
                return dict(json.loads(line.removeprefix(_CONTEXT_LINE)))
        raise CaptureError(f"{self.key}: the prompt has no {_CONTEXT_LINE} line")


class Capture(BaseModel):
    """All prompts from one engine version; what every request shares is stored once."""

    model_config = ConfigDict(frozen=True)

    engine_sha: str
    captured_at: str
    request: dict[str, Any]
    calls: tuple[CapturedCall, ...]
    skipped: tuple[str, ...]

    def request_for(self, call: CapturedCall) -> dict[str, Any]:
        """Rebuild the exact body the engine sent.

        Args:
            call: One of this capture's calls.
        Returns:
            An /api/generate body.
        """
        return {**self.request, "prompt": call.prompt}


def check_clean(call: CapturedCall) -> None:
    """Refuse a prompt that carries anything from another case.

    Args:
        call: The call to check.
    Raises:
        CaptureError: If the prompt holds earlier chat or names another case's player.
    """
    if call.context().get("recent_session_turns"):
        raise CaptureError(f"{call.key}: the prompt contains earlier chat")
    others = set(_CASE_PLAYER.findall(call.prompt)) - {call.player_id}
    if others:
        raise CaptureError(f"{call.key}: the prompt names the players of other cases: {', '.join(sorted(others))}")


def build_capture(
    captured: Sequence[tuple[CapturedCall, dict[str, Any]]], *, engine_sha: str, captured_at: str,
    skipped: Sequence[str],
) -> Capture:
    """Combine calls that differ only in their prompt.

    Args:
        captured: Each call with the full body the engine sent.
        engine_sha: Commit the engine was built from.
        captured_at: ISO timestamp.
        skipped: Cases whose NPC was not in the world.
    Returns:
        The capture.
    Raises:
        CaptureError: If there are no calls, no call has search results, or a setting changed between them.
    """
    if not captured:
        raise CaptureError("no prompts were captured")
    if not any(call.context().get("retrieved_context") for call, _ in captured):
        # The engine starts and answers normally without its index, so only the prompts show it.
        raise CaptureError("no prompt has any search results: the engine's search index is empty")
    shared = _without_prompt(captured[0][1])
    for call, body in captured:
        current = _without_prompt(body)
        changed = sorted(name for name in shared.keys() | current.keys() if shared.get(name) != current.get(name))
        if changed:
            raise CaptureError(f"{call.key}: the engine changed {', '.join(changed)} during the capture")
    return Capture(
        engine_sha=engine_sha, captured_at=captured_at, request=shared, calls=tuple(call for call, _ in captured),
        skipped=tuple(skipped),
    )


def write_capture(path: Path, capture: Capture) -> None:
    """Save a capture; an interrupted write leaves any earlier file intact.

    Args:
        path: Target JSON file.
        capture: The capture.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".partial")
    partial.write_text(capture.model_dump_json(indent=1) + "\n", encoding="utf-8", newline="\n")
    partial.replace(path)


def read_capture(path: Path) -> Capture:
    """Load a saved capture.

    Args:
        path: A file written by write_capture.
    Returns:
        The capture.
    """
    return Capture.model_validate_json(path.read_text(encoding="utf-8"))


def _without_prompt(body: dict[str, Any]) -> dict[str, Any]:
    return {name: value for name, value in body.items() if name != "prompt"}
