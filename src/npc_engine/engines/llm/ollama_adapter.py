"""
ollama_adapter.py - HTTP adapter for Ollama-compatible backend.
Layer: engines
Purpose: HTTP adapter for Ollama-compatible backend. Registers itself with the LLM
         backend factory at import time (T31.1, DEC-332).

Does NOT: choose backend implementations, or shape the request body (see ollama_payload).

"""
from __future__ import annotations

import json
from time import perf_counter
from typing import TYPE_CHECKING, Any

import httpx

from npc_engine.config import DEFAULT_OLLAMA_KEEP_ALIVE, get_settings
from npc_engine.engines.llm.factory import _resolve_timeout, register_backend as _register_backend
from npc_engine.engines.llm.http_errors import translate_http_errors
from npc_engine.engines.llm.llm_metrics import (
    OLLAMA_BACKEND_LABEL,
    LlmCallMode,
    record_llm_backend_metrics,
)
from npc_engine.engines.llm.ollama_payload import build_ollama_options, build_ollama_payload
from npc_engine.engines.llm.protocols import LLMClientProtocol
from npc_engine.engines.llm.prompt_eval_log import log_prompt_eval
from npc_engine.utils.errors import LLMOutputError, LLMRequestError

if TYPE_CHECKING:
    from npc_engine.config import Settings
    from npc_engine.engines.llm_config_models import EngineModelConfig


class OllamaAdapter(LLMClientProtocol):
    """Adapter for Ollama generation endpoints."""

    def __init__(
        self,
        base_url: str,
        model_name: str,
        timeout_seconds: float,
        keep_alive: str = DEFAULT_OLLAMA_KEEP_ALIVE,
        engine_name: str = "unknown",
    ) -> None:
        """Initialise the adapter with Ollama endpoint configuration.

        Args:
            base_url: Root URL of the Ollama server (trailing slash stripped).
            model_name: Ollama model tag to use in all requests.
            timeout_seconds: Per-request timeout in seconds.
            keep_alive: How long Ollama keeps the model resident after a request.
                Ollama's own default is 5m, which evicts the model between play
                sessions and costs a measured 10.3s reload on the next turn.
            engine_name: Engine this adapter was built for, used only as a metric
                label. Every engine shares one backend and one model, so without it
                all five collapse into a single unattributable bucket.
        """
        self._base_url = base_url.rstrip("/")
        self._model_name = model_name
        self._timeout_seconds = timeout_seconds
        self._keep_alive = keep_alive
        self._engine_name = engine_name
        self._client = httpx.AsyncClient(timeout=timeout_seconds)

    def _record_reply(
        self, *, reply: dict[str, Any], payload: dict[str, Any], started_at: float, mode: LlmCallMode
    ) -> None:
        """Emit the log record and the metrics for one completed backend call."""
        log_prompt_eval(reply=reply, payload=payload, started_at=started_at)
        record_llm_backend_metrics(
            backend=OLLAMA_BACKEND_LABEL,
            engine=self._engine_name,
            model=self.model_name(),
            mode=mode,
            started_at=started_at,
            load_duration_ns=reply.get("load_duration"),
        )

    async def close(self) -> None:
        """Release the shared HTTP client. Call at application shutdown."""
        await self._client.aclose()

    async def health_check(self) -> bool:
        """Return True if Ollama is reachable and the configured model is installed.

        Returns:
            True when /api/tags responds 200 and an entry in ``models`` has a
            ``name`` equal to the configured model (bare names are matched as
            ``<name>:latest``). False on any error or missing model.
        """
        try:
            response = await self._client.get(f"{self._base_url}/api/tags", timeout=5.0)
            if response.status_code != 200:
                return False
            try:
                data = response.json()
            except Exception:
                return False
            if not isinstance(data, dict):
                return False
            models = data.get("models")
            if not isinstance(models, list):
                return False
            target = self._model_name if ":" in self._model_name else f"{self._model_name}:latest"
            return any(isinstance(m, dict) and m.get("name") == target for m in models)
        except Exception:
            return False

    async def generate(
        self,
        prompt: str,
        max_tokens: int,
        temperature: float,
        top_p: float | None = None,
        stop_sequences: list[str] | None = None,
        system: str | None = None,
        seed: int | None = None,
    ) -> str:
        """Send a plain-text generation request to the Ollama backend.

        Args:
            prompt: Formatted prompt string.
            max_tokens: Maximum tokens to generate (mapped to num_predict).
            temperature: Sampling temperature.
            top_p: Nucleus sampling probability mass. None means backend default.
            stop_sequences: Token sequences that halt generation (mapped to stop). None means backend default.
            seed: Deterministic sampling seed (mapped to options.seed). None means backend default.

        Returns:
            Generated text from the backend "response" field.

        Raises:
            LLMTimeoutError: If the HTTP request times out.
            LLMRequestError: If the backend returns an HTTP error, invalid JSON, or a backend error field.
        """
        options = build_ollama_options(
            max_tokens=max_tokens,
            temperature=temperature,
            num_ctx=get_settings().OLLAMA_CONTEXT_LENGTH,
            top_p=top_p,
            stop_sequences=stop_sequences,
            seed=seed,
        )
        payload = build_ollama_payload(
            model=self._model_name,
            prompt=prompt,
            options=options,
            keep_alive=self._keep_alive,
            system=system,
        )
        started_at = perf_counter()
        with translate_http_errors(self.model_name(), self._timeout_seconds):
            response = await self._client.post(f"{self._base_url}/api/generate", json=payload)
            response.raise_for_status()
        try:
            data = response.json()
        except ValueError as error:
            raise LLMRequestError(model=self.model_name(), detail="invalid_json") from error
        if not isinstance(data, dict):
            raise LLMRequestError(model=self.model_name(), detail="invalid_json_shape")
        if "error" in data:
            raise LLMRequestError(model=self.model_name(), detail=f"backend_error:{data['error']}")
        self._record_reply(reply=data, payload=payload, started_at=started_at, mode="generate")
        return str(data.get("response", ""))

    async def generate_structured(
        self,
        prompt: str,
        schema: dict[str, Any],
        max_tokens: int,
        top_p: float | None = None,
        stop_sequences: list[str] | None = None,
        system: str | None = None,
        seed: int | None = None,
    ) -> dict[str, Any]:
        """Send a schema-constrained JSON generation request to the Ollama backend.

        Args:
            prompt: Formatted prompt string.
            schema: JSON schema dict passed as Ollama's ``format`` field to constrain output shape.
            max_tokens: Maximum tokens to generate (mapped to num_predict).
            top_p: Nucleus sampling probability mass. None means backend default.
            stop_sequences: Token sequences that halt generation (mapped to stop). None means backend default.
            seed: Deterministic sampling seed (mapped to options.seed). None means backend default.

        Returns:
            Parsed dict from the "response" field of the Ollama reply.

        Raises:
            LLMTimeoutError: If the HTTP request times out.
            LLMRequestError: If the backend returns an HTTP error, backend error field, or non-dict JSON.
        """
        settings = get_settings()
        options = build_ollama_options(
            max_tokens=max_tokens,
            temperature=settings.STRUCTURED_OUTPUT_TEMPERATURE,
            num_ctx=settings.OLLAMA_CONTEXT_LENGTH,
            top_p=top_p,
            stop_sequences=stop_sequences,
            seed=seed,
        )
        payload = build_ollama_payload(
            model=self._model_name,
            prompt=prompt,
            options=options,
            keep_alive=self._keep_alive,
            schema=schema,
            system=system,
        )
        started_at = perf_counter()
        with translate_http_errors(self.model_name(), self._timeout_seconds):
            response = await self._client.post(f"{self._base_url}/api/generate", json=payload)
            response.raise_for_status()
        try:
            data = response.json()
        except ValueError as error:
            raise LLMRequestError(model=self.model_name(), detail="invalid_json") from error
        if not isinstance(data, dict):
            raise LLMRequestError(model=self.model_name(), detail="invalid_json_shape")
        if "error" in data:
            raise LLMRequestError(model=self.model_name(), detail=f"backend_error:{data['error']}")
        self._record_reply(reply=data, payload=payload, started_at=started_at, mode="structured")
        try:
            parsed = json.loads(str(data.get("response", "")))
        except ValueError as error:
            raise LLMOutputError(model=self.model_name(), detail="invalid_json", reason="invalid") from error
        if not isinstance(parsed, dict):
            raise LLMOutputError(model=self.model_name(), detail="invalid_json_shape", reason="invalid")
        return dict(parsed)

    def model_name(self) -> str:
        """Return the configured Ollama model tag.

        Returns:
            Model name string as provided at construction time.
        """
        return self._model_name


def _build_ollama(engine_config: EngineModelConfig, settings: Settings) -> LLMClientProtocol:
    """Construct an OllamaAdapter from per-engine config and application settings.

    Args:
        engine_config: Validated per-engine LLM configuration.
        settings: Application settings providing OLLAMA_API_URL and keep-alive.

    Returns:
        Configured OllamaAdapter instance.

    Raises:
        ValueError: If OLLAMA_API_URL is empty.
    """
    if settings.OLLAMA_API_URL.strip() == "":
        raise ValueError("OLLAMA_API_URL is required for ollama backend")
    return OllamaAdapter(
        base_url=settings.OLLAMA_API_URL,
        model_name=engine_config.llm.model,
        timeout_seconds=_resolve_timeout(engine_config, settings),
        keep_alive=settings.OLLAMA_KEEP_ALIVE,
        engine_name=engine_config.engine,
    )


_register_backend("ollama", _build_ollama)
