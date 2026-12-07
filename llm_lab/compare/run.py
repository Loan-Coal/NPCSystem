"""
Module: run
Layer: tooling (llm_lab)
Purpose: Play every scene several times with one model, reloading it before each run, and measure its memory.
Does NOT: take the GPU lock or judge replies.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from llm_lab.judge import connect_judge
from llm_lab.replay import Reply, Scene, append_row, build_request, finished_replies, play, run_replay

_REPLIES = "replies.jsonl"
_LOADS = "loads.jsonl"


class Load(BaseModel):
    """Memory a model uses after answering, as Ollama reports it. Right after loading it can read too low."""

    model_config = ConfigDict(frozen=True)

    model: str
    digest: str
    repetition: int
    context: int
    gpu_bytes: int
    total_bytes: int


def read_loads(folder: Path) -> list[Load]:
    """Read the saved memory measurements.

    Args:
        folder: Results folder.
    Returns:
        Measurements in the order they were made. A line torn by a crash is skipped.
    """
    path = folder / _LOADS
    loads = []
    for line in path.read_text(encoding="utf-8").splitlines() if path.exists() else []:
        try:
            loads.append(Load.model_validate_json(line))
        except ValidationError:
            continue
    return loads


def run_model(
    model: str, scenes: Sequence[Scene], runs: int, client: httpx.Client, folder: Path
) -> tuple[list[Reply], list[Load]]:
    """Play all scenes `runs` times. Finished runs are skipped, and a stopped run continues.

    The same seed gives different text after a reload, so each run reloads the model to show that spread.

    Args:
        model: Ollama tag.
        scenes: Scenes to play.
        runs: How many times to play them.
        client: Client whose base URL is the Ollama server.
        folder: Results folder.
    Returns:
        One reply per scene and run, and the latest memory measurement of each run without failed requests.
    Raises:
        LookupError: If the model is not installed, or does not stay loaded.
    """
    handle = connect_judge(model, client)
    path = folder / _REPLIES
    context = build_request(scenes[0], model)["options"]["num_ctx"]
    replies: list[Reply] = []
    started = False
    try:
        for repetition in range(runs):
            done = finished_replies(
                scenes, model, handle.digest, path, repetition=repetition, thinks=handle.thinks
            )
            if len(done) == len(scenes) and repetition in _measured(folder, handle.digest, context):
                replies += [done[scene.key] for scene in scenes]
                continue
            started = True
            handle.unload()
            if len(done) == len(scenes):  # A crash lost only the measurement: answer once, unsaved, to measure.
                play(scenes[0], model, handle.digest, client, thinks=handle.thinks)
            played = run_replay(
                scenes, model, handle.digest, client, path, repetition=repetition, thinks=handle.thinks
            )
            replies += played
            if all(reply.problem != "http_error" for reply in played):
                append_row(folder / _LOADS, _measure(model, handle.digest, repetition, context, client))
    finally:
        if started:
            handle.unload()
    measured = _measured(folder, handle.digest, context)
    return replies, [load for repetition, load in measured.items() if repetition < runs]


def _measured(folder: Path, digest: str, context: int) -> dict[int, Load]:
    """Return the latest measurement of each run of this exact model and context size."""
    return {load.repetition: load for load in read_loads(folder) if (load.digest, load.context) == (digest, context)}


def _measure(model: str, digest: str, repetition: int, context: int, client: httpx.Client) -> Load:
    """Read the memory of the model that has just answered."""
    running = client.get("/api/ps").raise_for_status().json()["models"]
    entry = next((item for item in running if item["name"] == model), None)
    if entry is None:
        raise LookupError(f"model {model!r} did not stay loaded, so its memory is unknown")
    return Load(
        model=model, digest=digest, repetition=repetition, context=context, gpu_bytes=entry["size_vram"],
        total_bytes=entry["size"],
    )
