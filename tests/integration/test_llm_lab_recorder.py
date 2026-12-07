"""
Module: test_llm_lab_recorder
Layer: tests
Purpose: The engine's own Ollama adapter accepts the capture recorder as its backend. Local sockets only.
"""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pytest

import npc_engine.retrieval.dialogue_context  # noqa: F401  (must load first: the engine has an import cycle)
from npc_engine.engines.dialogue.dialogue_models import DialogueGeneration, generation_json_schema
from npc_engine.engines.llm.ollama_adapter import OllamaAdapter

from llm_lab.capture.recorder import Recorder, serve


@pytest.fixture(autouse=True)
def _settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_KEY_SECRET", "recorder-test-key-0123456789abcdef")


async def _ask(port: int) -> tuple[bool, dict[str, Any]]:
    adapter = OllamaAdapter(f"http://127.0.0.1:{port}", "qwen2.5:7b", timeout_seconds=5.0)
    try:
        healthy = await adapter.health_check()
        reply = await adapter.generate_structured(
            "PROMPT é", generation_json_schema(), 150, top_p=0.95, system="RULES", seed=7
        )
    finally:
        await adapter.close()
    return healthy, reply


def test_the_engine_adapter_gets_a_valid_reply_and_its_request_is_kept() -> None:
    recorder = Recorder()
    with serve(recorder, 0) as port:
        healthy, reply = asyncio.run(_ask(port))
    [body] = recorder.take()
    assert healthy
    assert DialogueGeneration.model_validate(reply).mood_update is None
    assert (body["prompt"], body["system"], body["options"]["seed"]) == ("PROMPT é", "RULES", 7)
    assert body["format"] == generation_json_schema()


def test_unknown_routes_and_broken_bodies_are_refused_and_not_kept() -> None:
    recorder = Recorder()
    with serve(recorder, 0) as port:
        url = f"http://127.0.0.1:{port}"
        assert httpx.post(f"{url}/api/chat", json={}).status_code == 404
        assert httpx.post(f"{url}/api/generate", content=b"{").status_code == 400
    assert recorder.take() == []
