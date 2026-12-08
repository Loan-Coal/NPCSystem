"""
Module: recorder
Layer: tooling (llm_lab)
Purpose: Stand in for Ollama: keep every request, and answer dialogue with one fixed reply that changes nothing.
Does NOT: call a model. A real reply would change the NPC's mood for later cases, and a slow one would make the
          engine ask again with less context.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import yaml

_DIALOGUE_CONFIG = Path(__file__).resolve().parents[2] / "src/npc_engine/engines/dialogue/llm_config.yaml"
_FIXED_REPLY = json.dumps({
    "npc_response": "Hm.",
    "relation_deltas": {"trust": 0, "fear": 0, "affection": 0},
    "mood_update": None,
    "action": {"type": "none"},
    "facial_expression": {"type": "neutral", "intensity": 0},
    "learned_facts": [],
})


class Recorder:
    """Keeps request bodies in the order they arrive."""

    def __init__(self) -> None:
        """Start empty."""
        self._lock = threading.Lock()
        self._bodies: list[dict[str, Any]] = []

    def answer(self, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        """Keep one /api/generate body and choose the answer.

        Args:
            body: The decoded request.
        Returns:
            HTTP status and response body; anything that is not dialogue gets a 503.
        """
        with self._lock:
            self._bodies.append(body)
        schema = body.get("format")
        if not isinstance(schema, dict) or "npc_response" not in schema.get("properties", {}):
            return 503, {"error": "the recorder only answers dialogue requests"}
        return 200, {"response": _FIXED_REPLY, "done": True, "done_reason": "stop"}

    def take(self) -> list[dict[str, Any]]:
        """Return the kept bodies and forget them.

        Returns:
            Bodies in arrival order.
        """
        with self._lock:
            taken, self._bodies = self._bodies, []
        return taken


@contextmanager
def serve(recorder: Recorder, port: int) -> Iterator[int]:
    """Serve the recorder on this machine only, for the length of the block.

    Args:
        recorder: Where requests are kept.
        port: Port to listen on; 0 picks a free one.
    Yields:
        The port in use.
    """

    model = yaml.safe_load(_DIALOGUE_CONFIG.read_text(encoding="utf-8"))["llm"]["model"]

    class Handler(BaseHTTPRequestHandler):
        """Speaks the two Ollama routes the engine uses."""

        def do_GET(self) -> None:  # noqa: N802  (name set by http.server)
            """Answer the engine's health check, which needs its model to be installed."""
            self._send(200, {"models": [{"name": model}]})

        def do_POST(self) -> None:  # noqa: N802  (name set by http.server)
            """Record a generation request."""
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            except ValueError:
                self._send(400, {"error": "the body is not JSON"})
                return
            if self.path != "/api/generate" or not isinstance(body, dict):
                self._send(404, {"error": f"the recorder does not serve {self.path}"})
                return
            self._send(*recorder.answer(body))

        def _send(self, status: int, payload: dict[str, Any]) -> None:
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002  (name set by http.server)
            """Stay quiet; the capture prints its own progress."""

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
