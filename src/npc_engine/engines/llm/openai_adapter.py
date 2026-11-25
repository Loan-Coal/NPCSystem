"""
openai_adapter.py - HTTP adapter for OpenAI-compatible /chat/completions backends.
Layer: engines
Purpose: SHIP-02 / DEC-126 bring-your-own-API-key path. Talks the OpenAI chat-completions
         wire format against a configurable base_url so one adapter serves OpenAI, OpenRouter,
         Groq, Together, DeepSeek, and local OpenAI-compatible servers (LM Studio, llama.cpp).
         Registers itself with the LLM backend factory at import time (T31.1, DEC-332).

Does NOT: choose backend implementations (the factory does) or store the API key.

Dependencies injected: base_url, api_key, model_name, timeout_seconds.

Fallback contract: on timeout raises LLMTimeoutError; on transport/parse failure raises
LLMRequestError. Callers (DialogueLLMClient) map these to canned fallback responses.
"""
from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import httpx

from npc_engine.config import get_settings
from npc_engine.engines.llm.factory import _resolve_timeout, register_backend as _register_backend
from npc_engine.engines.llm.protocols import LLMClientProtocol
from npc_engine.utils.errors import LLMRequestError, LLMTimeoutError

if TYPE_CHECKING:
    from npc_engine.config import Settings
    from npc_engine.engines.llm_config_models import EngineModelConfig

_CHAT_COMPLETIONS_PATH = "/chat/completions"
_MODELS_PATH = "/models"
_HEALTH_TIMEOUT_SECONDS = 5.0
_JSON_OBJECT_RESPONSE_FORMAT = {"type": "json_object"}


class OpenAICompatibleAdapter(LLMClientProtocol):
    """Adapter for OpenAI-compatible /chat/completions endpoints (bearer-key auth)."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model_name: str,
        timeout_seconds: float,
    ) -> None:
        """Initialise the adapter with endpoint, key, and model configuration.

        Args:
            base_url: API root including version segment (e.g. ".../v1"); trailing slash stripped.
            api_key: Bearer token sent in the Authorization header.
            model_name: Model identifier passed in every request body.
            timeout_seconds: Per-request timeout in seconds.
        """
        self._base_url = base_url.rstrip("/")
        self._model_name = model_name
        self._timeout_seconds = timeout_seconds
        self._client = httpx.AsyncClient(
            timeout=timeout_seconds,
            headers={"Authorization": f"Bearer {api_key}"},
        )

    async def close(self) -> None:
        """Release the shared HTTP client. Call at application shutdown."""
        await self._client.aclose()

    async def health_check(self) -> bool:
        """Return True if the backend lists models successfully. Non-raising.

        Returns:
            True if GET {base_url}/models responds with HTTP 200, False otherwise.
        """
        try:
            response = await self._client.get(
                f"{self._base_url}{_MODELS_PATH}", timeout=_HEALTH_TIMEOUT_SECONDS
            )
            return response.status_code == 200
        except Exception:
            return False

    def _messages(self, prompt: str, system: str | None) -> list[dict[str, str]]:
        """Build the chat messages array, prepending a system message when given."""
        messages: list[dict[str, str]] = []
        if system is not None:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        return messages

    def _base_body(
        self,
        prompt: str,
        max_tokens: int,
        temperature: float,
        top_p: float | None,
        stop_sequences: list[str] | None,
        system: str | None,
        *,
        seed: int | None = None,
    ) -> dict[str, Any]:
        """Assemble the shared request body, omitting None-valued optional fields.

        ``seed`` is keyword-only so the three existing positional call sites stay valid
        byte-for-byte and a new argument can never land in the ``system`` slot.
        """
        body: dict[str, Any] = {
            "model": self._model_name,
            "messages": self._messages(prompt, system),
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        if top_p is not None:
            body["top_p"] = top_p
        if stop_sequences is not None:
            body["stop"] = stop_sequences
        if seed is not None:
            body["seed"] = seed
        return body

    async def _post_json(self, body: dict[str, Any]) -> dict[str, Any]:
        """POST a chat-completions request and return the validated JSON dict.

        Raises:
            LLMTimeoutError: If the request times out.
            LLMRequestError: On HTTP error, invalid JSON, non-dict shape, or backend error field.
        """
        try:
            response = await self._client.post(
                f"{self._base_url}{_CHAT_COMPLETIONS_PATH}", json=body
            )
            response.raise_for_status()
        except httpx.TimeoutException as error:
            raise LLMTimeoutError(model=self.model_name(), timeout_s=self._timeout_seconds) from error
        except httpx.HTTPStatusError as error:
            raise LLMRequestError(
                model=self.model_name(), detail=f"http_error:{error.response.status_code}"
            ) from error
        except httpx.HTTPError as error:
            raise LLMRequestError(model=self.model_name(), detail="http_error") from error
        try:
            data = response.json()
        except ValueError as error:
            raise LLMRequestError(model=self.model_name(), detail="invalid_json") from error
        if not isinstance(data, dict):
            raise LLMRequestError(model=self.model_name(), detail="invalid_json_shape")
        if "error" in data:
            raise LLMRequestError(model=self.model_name(), detail=f"backend_error:{data['error']}")
        return data

    def _first_content(self, data: dict[str, Any]) -> str:
        """Extract choices[0].message.content from a chat-completions reply.

        Raises:
            LLMRequestError: If the choices/message structure is missing or malformed.
        """
        choices = data.get("choices")
        if not isinstance(choices, list) or len(choices) == 0:
            raise LLMRequestError(model=self.model_name(), detail="no_choices")
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        if not isinstance(message, dict):
            raise LLMRequestError(model=self.model_name(), detail="invalid_choice_shape")
        return str(message.get("content", ""))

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
        """Send a plain-text chat-completion request.

        Returns:
            The assistant message content of the first choice.

        Raises:
            LLMTimeoutError: If the request times out.
            LLMRequestError: On HTTP error, invalid response, or backend error field.
        """
        body = self._base_body(prompt, max_tokens, temperature, top_p, stop_sequences, system, seed=seed)
        data = await self._post_json(body)
        return self._first_content(data)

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
        """Send a JSON-mode chat-completion request and parse the content as JSON.

        Uses response_format={"type": "json_object"} (broadly supported across
        OpenAI-compatible providers); strict json_schema response_format is deferred.

        Returns:
            The parsed JSON object from the first choice's message content.

        Raises:
            LLMTimeoutError: If the request times out.
            LLMRequestError: On HTTP error, non-JSON content, or non-object JSON.
        """
        body = self._base_body(
            prompt, max_tokens, get_settings().STRUCTURED_OUTPUT_TEMPERATURE,
            top_p, stop_sequences, system, seed=seed,
        )
        body["response_format"] = _JSON_OBJECT_RESPONSE_FORMAT
        data = await self._post_json(body)
        content = self._first_content(data)
        try:
            parsed = json.loads(content)
        except ValueError as error:
            raise LLMRequestError(model=self.model_name(), detail="invalid_json") from error
        if not isinstance(parsed, dict):
            raise LLMRequestError(model=self.model_name(), detail="invalid_json_shape")
        return dict(parsed)

    def model_name(self) -> str:
        """Return the configured model identifier.

        Returns:
            Model name string as provided at construction time.
        """
        return self._model_name


def _build_openai(engine_config: EngineModelConfig, settings: Settings) -> LLMClientProtocol:
    """Construct an OpenAICompatibleAdapter from per-engine config and application settings.

    Args:
        engine_config: Validated per-engine LLM configuration.
        settings: Application settings providing OPENAI_API_URL and OPENAI_API_KEY.

    Returns:
        Configured OpenAICompatibleAdapter instance.

    Raises:
        ValueError: If OPENAI_API_URL is empty or OPENAI_API_KEY is missing.
    """
    if settings.OPENAI_API_URL.strip() == "":
        raise ValueError("OPENAI_API_URL is required for openai backend")
    if settings.OPENAI_API_KEY is None or settings.OPENAI_API_KEY.strip() == "":
        raise ValueError("OPENAI_API_KEY is required for openai backend")
    return OpenAICompatibleAdapter(
        base_url=settings.OPENAI_API_URL,
        api_key=settings.OPENAI_API_KEY,
        model_name=engine_config.llm.model,
        timeout_seconds=_resolve_timeout(engine_config, settings),
    )


_register_backend("openai", _build_openai)


