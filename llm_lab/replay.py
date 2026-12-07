"""
Module: replay
Layer: tooling (llm_lab)
Purpose: Send saved NPC contexts to a model as first-time chats, with the engine's own prompt and settings.
Dependencies: hashlib, json, sys, time, httpx, pydantic, npc_engine dialogue prompt and config modules
Used by: llm_lab.replay_command
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

# The shared virtualenv points at the main checkout; this puts the engine next to this file first.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import npc_engine.retrieval.dialogue_context  # noqa: E402, F401  (must load first: the engine has an import cycle)
from npc_engine.config import Settings  # type: ignore[attr-defined]  # noqa: E402  (mypy sees the config/ data folder)
from npc_engine.engines.dialogue.dialogue_models import (  # noqa: E402
    DialogueGeneration,
    DialogueRequest,
    generation_json_schema,
)
from npc_engine.engines.dialogue.prompt_builder import build_dialogue_prompt, build_system_prompt  # noqa: E402
from npc_engine.engines.llm.ollama_payload import build_ollama_options, build_ollama_payload  # noqa: E402
from npc_engine.engines.llm_runtime_config import get_config  # noqa: E402
from npc_engine.retrieval.context.context_utils import serialize_json  # noqa: E402

ReplayProblem = Literal["http_error", "cut_off", "invalid"]


class Scene(BaseModel):
    """One player line and everything the NPC knew when it was said."""

    model_config = ConfigDict(frozen=True)

    key: str
    npc_id: str
    player_id: str
    player_message: str
    context: dict[str, Any]


class Reply(BaseModel):
    """One model's answer to a scene; `text` is None exactly when `problem` is set."""

    model_config = ConfigDict(frozen=True)

    scene: str
    model: str
    digest: str
    request_sha: str
    text: str | None
    problem: ReplayProblem | None
    prompt_tokens: int
    seconds: float


def load_scenes(outputs: Path) -> list[Scene]:
    """Read each different NPC and player line once, as if the two had never spoken.

    Args:
        outputs: An eval run's outputs.jsonl.
    Returns:
        Scenes in file order, keyed by case id.
    """
    scenes: dict[tuple[str, str], Scene] = {}
    for line in outputs.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        identity = (row["npc_id"], row["player_message"])
        if identity in scenes:
            continue
        context = {entry["key"]: json.loads(entry["text"]) for entry in row["retrieved_context"]}
        relation = {**context["player_relation"], "interaction_count": 0}
        scenes[identity] = Scene(
            key=row["record_id"].split(":")[0], npc_id=row["npc_id"], player_id=row["player_id"],
            player_message=row["player_message"],
            context={**context, "player_relation": relation, "recent_session_turns": []},
        )
    return list(scenes.values())


def build_request(scene: Scene, model: str) -> dict[str, Any]:
    """Build the request the engine would send for a scene.

    Args:
        scene: The scene to play.
        model: Ollama tag; everything else comes from the engine's settings.
    Returns:
        An /api/generate body.
    """
    llm = get_config("dialogue").llm
    defaults = Settings.model_fields
    request = DialogueRequest(npc_id=scene.npc_id, player_id=scene.player_id, player_message=scene.player_message)
    return build_ollama_payload(
        model=model,
        prompt=build_dialogue_prompt(request, serialize_json(scene.context, compact=True)),
        system=build_system_prompt(),
        schema=generation_json_schema(),
        keep_alive="10m",
        options=build_ollama_options(
            max_tokens=llm.max_tokens, temperature=defaults["STRUCTURED_OUTPUT_TEMPERATURE"].default,
            num_ctx=defaults["OLLAMA_CONTEXT_LENGTH"].default, top_p=llm.top_p,
            stop_sequences=llm.stop_sequences, seed=llm.seed,
        ),
    )


def play(scene: Scene, model: str, digest: str, client: httpx.Client) -> Reply:
    """Ask the model once. A failure is recorded, never retried or replaced by a canned line.

    Args:
        scene: The scene to play.
        model: Ollama tag.
        digest: Content digest of the model.
        client: Client whose base URL is the Ollama server.
    Returns:
        The reply or its problem.
    """
    body = build_request(scene, model)
    started = time.perf_counter()
    payload: dict[str, Any] = {}
    text: str | None = None
    problem: ReplayProblem | None = None
    try:
        payload = client.post("/api/generate", json=body).raise_for_status().json()
        text = DialogueGeneration.model_validate_json(payload["response"]).npc_response
    except ValidationError:
        problem = "cut_off" if payload.get("done_reason") == "length" else "invalid"
    except (httpx.HTTPError, ValueError, KeyError):
        problem = "http_error"
    return Reply(
        scene=scene.key, model=model, digest=digest, request_sha=request_sha(body), text=text, problem=problem,
        prompt_tokens=payload.get("prompt_eval_count", 0), seconds=round(time.perf_counter() - started, 2),
    )


def request_sha(body: dict[str, Any]) -> str:
    """Fingerprint a request, so an edited prompt is never mixed with old replies.

    Args:
        body: An /api/generate body.
    Returns:
        Short hash.
    """
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:16]


def run_replay(scenes: Sequence[Scene], model: str, digest: str, client: httpx.Client, path: Path) -> list[Reply]:
    """Play every scene that has no saved answer, saving after each one.

    Args:
        scenes: Scenes to play.
        model: Ollama tag.
        digest: Content digest of the model.
        client: Client whose base URL is the Ollama server.
        path: JSONL file to continue.
    Returns:
        One reply per scene, in scene order.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    saved = [Reply.model_validate_json(line) for line in lines]
    # A cut-off or invalid reply is a result; only a failed connection is worth asking again.
    done = {(r.scene, r.digest, r.request_sha): r for r in saved if r.problem != "http_error"}
    replies = []
    for scene in scenes:
        reply = done.get((scene.key, digest, request_sha(build_request(scene, model))))
        if reply is None:
            reply = play(scene, model, digest, client)
            with path.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(reply.model_dump_json() + "\n")
        replies.append(reply)
    return replies
