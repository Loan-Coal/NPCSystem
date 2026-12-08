"""
Layer: test (unit)
Purpose: Pin that the e2e judge client asks for a verdict without thinking, and reports HTTP errors.
Does NOT: call Ollama.
"""

from __future__ import annotations

import json

import httpx
import pytest

from e2e.helpers import judge_client


def _serve(monkeypatch: pytest.MonkeyPatch, status: int) -> list[dict]:
    sent: list[dict] = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(status, json={"response": "YES - fine"})

    real = httpx.AsyncClient
    monkeypatch.setattr(
        judge_client.httpx, "AsyncClient", lambda timeout: real(timeout=timeout, transport=httpx.MockTransport(answer))
    )
    return sent


async def test_the_judge_answers_without_thinking(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = _serve(monkeypatch, 200)
    reply = await judge_client.make_judge(model="some-judge:1b").generate("Good?", max_tokens=80, temperature=0.0)
    assert reply == "YES - fine"
    assert sent[0]["think"] is False
    assert sent[0]["model"] == "some-judge:1b"
    assert sent[0]["options"] == {"num_predict": 80, "temperature": 0.0}


async def test_an_http_error_is_raised(monkeypatch: pytest.MonkeyPatch) -> None:
    _serve(monkeypatch, 500)
    with pytest.raises(httpx.HTTPStatusError):
        await judge_client.make_judge(model="some-judge:1b").generate("Good?", max_tokens=80, temperature=0.0)
