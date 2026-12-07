"""
test_llm_adapters.py - Unit tests for LLM adapter error normalization.

Does NOT: call live LLM services.

Dependencies injected: Monkeypatched HTTP client.
"""

import pytest

from npc_engine.engines.llm.ollama_adapter import OllamaAdapter
from npc_engine.utils.errors import LLMOutputError, LLMRequestError


class _FakeResponse:
    """Minimal fake HTTP response."""

    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self):
        return self._payload


class _FakeOllamaClient:
    """Minimal fake async client for Ollama adapter tests."""

    def __init__(self, timeout: float):
        self._timeout = timeout

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def post(self, url: str, json: dict):
        return _FakeResponse(payload={"response": "not-json"})


class _FakeOllamaClientNonDict:
    """Returns a non-dict payload for Ollama generate tests."""

    def __init__(self, timeout: float):
        self._timeout = timeout

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def post(self, url: str, json: dict):
        return _FakeResponse(payload=["unexpected"])


class _FakeOllamaClientBackendError:
    """Returns an Ollama error payload to validate adapter normalization."""

    def __init__(self, timeout: float):
        self._timeout = timeout

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def post(self, url: str, json: dict):
        return _FakeResponse(payload={"error": "model not found"})


@pytest.mark.asyncio
async def test_ollama_generate_structured_rejects_invalid_json(monkeypatch) -> None:
    monkeypatch.setattr("npc_engine.engines.llm.ollama_adapter.httpx.AsyncClient", _FakeOllamaClient)
    adapter = OllamaAdapter(base_url="http://fake", model_name="mixtral:8x7b", timeout_seconds=1.0)

    with pytest.raises(LLMOutputError):
        await adapter.generate_structured(prompt="p", schema={}, max_tokens=10)


@pytest.mark.asyncio
async def test_ollama_generate_rejects_non_dict_json_payload(monkeypatch) -> None:
    monkeypatch.setattr("npc_engine.engines.llm.ollama_adapter.httpx.AsyncClient", _FakeOllamaClientNonDict)
    adapter = OllamaAdapter(base_url="http://fake", model_name="mixtral:8x7b", timeout_seconds=1.0)

    with pytest.raises(LLMRequestError):
        await adapter.generate(prompt="p", max_tokens=10, temperature=0.1)


@pytest.mark.asyncio
async def test_ollama_generate_rejects_backend_error_payload(monkeypatch) -> None:
    monkeypatch.setattr("npc_engine.engines.llm.ollama_adapter.httpx.AsyncClient", _FakeOllamaClientBackendError)
    adapter = OllamaAdapter(base_url="http://fake", model_name="mixtral:8x7b", timeout_seconds=1.0)

    with pytest.raises(LLMRequestError):
        await adapter.generate(prompt="p", max_tokens=10, temperature=0.1)


# ---------------------------------------------------------------------------
# top_p and stop_sequences forwarding
# ---------------------------------------------------------------------------

class _CapturingOllamaClient:
    """Records the last payload for Ollama generate tests."""

    def __init__(self, timeout: float):
        self.last_payload: dict = {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def post(self, url: str, json: dict):
        self.last_payload = json
        return _FakeResponse(payload={"response": '{"ok": true}'})


_capturing_ollama_instance: _CapturingOllamaClient | None = None


def _capturing_ollama_factory(timeout: float) -> _CapturingOllamaClient:
    global _capturing_ollama_instance
    _capturing_ollama_instance = _CapturingOllamaClient(timeout)
    return _capturing_ollama_instance


@pytest.mark.asyncio
async def test_ollama_generate_structured_forwards_top_p_and_stop(monkeypatch) -> None:
    monkeypatch.setattr("npc_engine.engines.llm.ollama_adapter.httpx.AsyncClient", _capturing_ollama_factory)
    adapter = OllamaAdapter(base_url="http://fake", model_name="mixtral:8x7b", timeout_seconds=1.0)
    await adapter.generate_structured(prompt="p", schema={}, max_tokens=10, top_p=0.8, stop_sequences=["STOP"])

    assert _capturing_ollama_instance is not None
    options = _capturing_ollama_instance.last_payload["options"]
    assert options["top_p"] == 0.8
    assert options["stop"] == ["STOP"]


@pytest.mark.asyncio
async def test_ollama_generate_structured_omits_top_p_when_none(monkeypatch) -> None:
    monkeypatch.setattr("npc_engine.engines.llm.ollama_adapter.httpx.AsyncClient", _capturing_ollama_factory)
    adapter = OllamaAdapter(base_url="http://fake", model_name="mixtral:8x7b", timeout_seconds=1.0)
    await adapter.generate_structured(prompt="p", schema={}, max_tokens=10)

    assert _capturing_ollama_instance is not None
    options = _capturing_ollama_instance.last_payload["options"]
    assert "top_p" not in options
    assert "stop" not in options


# ---------------------------------------------------------------------------
# health_check — model presence gate (T43.4)
# ---------------------------------------------------------------------------


class _FakeTagsResponse:
    """Minimal HTTP response for health_check tests."""

    def __init__(self, status_code: int, body: object) -> None:
        self.status_code = status_code
        self._body = body

    def json(self) -> object:
        return self._body


class _FakeTagsClient200NoModel:
    """Returns 200 from /api/tags but with an empty models list."""

    def __init__(self, timeout: float) -> None:
        pass

    async def get(self, url: str, **_: object) -> _FakeTagsResponse:
        return _FakeTagsResponse(200, {"models": []})

    async def aclose(self) -> None:
        pass


class _FakeTagsClient200WithModel:
    """Returns 200 from /api/tags with the requested model present."""

    def __init__(self, timeout: float) -> None:
        pass

    async def get(self, url: str, **_: object) -> _FakeTagsResponse:
        return _FakeTagsResponse(200, {"models": [{"name": "qwen2.5:7b"}]})

    async def aclose(self) -> None:
        pass


class _FakeTagsClient200BadBody:
    """Returns 200 from /api/tags but with a non-dict body."""

    def __init__(self, timeout: float) -> None:
        pass

    async def get(self, url: str, **_: object) -> _FakeTagsResponse:
        return _FakeTagsResponse(200, "not-a-dict")

    async def aclose(self) -> None:
        pass


@pytest.mark.asyncio
async def test_health_check_false_when_model_missing(monkeypatch) -> None:
    """health_check is False when /api/tags answers 200 but model not in list."""
    monkeypatch.setattr("npc_engine.engines.llm.ollama_adapter.httpx.AsyncClient", _FakeTagsClient200NoModel)
    adapter = OllamaAdapter(base_url="http://fake", model_name="qwen2.5:7b", timeout_seconds=1.0)
    result = await adapter.health_check()
    assert result is False


@pytest.mark.asyncio
async def test_health_check_true_when_model_installed(monkeypatch) -> None:
    """health_check is True when /api/tags answers 200 and model name is present."""
    monkeypatch.setattr("npc_engine.engines.llm.ollama_adapter.httpx.AsyncClient", _FakeTagsClient200WithModel)
    adapter = OllamaAdapter(base_url="http://fake", model_name="qwen2.5:7b", timeout_seconds=1.0)
    result = await adapter.health_check()
    assert result is True


@pytest.mark.asyncio
async def test_health_check_appends_latest_when_no_tag(monkeypatch) -> None:
    """health_check appends :latest when model_name has no colon."""
    monkeypatch.setattr("npc_engine.engines.llm.ollama_adapter.httpx.AsyncClient", _FakeTagsClient200WithModel)
    adapter = OllamaAdapter(base_url="http://fake", model_name="qwen2.5", timeout_seconds=1.0)
    result = await adapter.health_check()
    assert result is False  # "qwen2.5:latest" not in list that has "qwen2.5:7b"


@pytest.mark.asyncio
async def test_health_check_false_on_bad_body(monkeypatch) -> None:
    """health_check is False when /api/tags returns a non-dict body."""
    monkeypatch.setattr("npc_engine.engines.llm.ollama_adapter.httpx.AsyncClient", _FakeTagsClient200BadBody)
    adapter = OllamaAdapter(base_url="http://fake", model_name="qwen2.5:7b", timeout_seconds=1.0)
    result = await adapter.health_check()
    assert result is False
