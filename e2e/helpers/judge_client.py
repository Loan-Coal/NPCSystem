"""
Module: judge_client
Layer: e2e (test harness — not part of src/)
Purpose: Single factory for the LLM-as-judge client, enforcing the
         judge != generation-model separation invariant via judge_config.

Consolidates the previously duplicated ``_make_judge()`` / ``_ollama_reachable()``
helpers so both scenario suites build their judge the same way and inherit the
gemma4:31b default + collision guard (DEC-143).
"""

from __future__ import annotations

import httpx

# evals/ is on pytest's pythonpath via pyproject.
from judging import judge_config

_REACHABLE_TIMEOUT_S = 2.0
_DEFAULT_JUDGE_TIMEOUT_S = 180.0  # Covers loading the 20 GB default judge.

# Ollama's own default, pinned here so the engine fleet's OLLAMA_KEEP_ALIVE does not
# reach the judge. The judge model does not fit alongside the generation model on a 12 GB
# card -- measured 2026-09-07, qwen2.5:14b evicts qwen2.5:7b at a 5.47s reload -- so a long
# judge pin would starve interactive dialogue after every eval run. Holding
# today's behaviour also keeps eval timing baselines from shifting as a side effect.
_JUDGE_KEEP_ALIVE = "5m"


class OllamaJudgeClient:
    """Text generation for the judge, with thinking off.

    The engine's OllamaAdapter cannot switch thinking off, and a thinking judge spends its whole
    token limit before it writes a verdict (DEC-413).
    """

    def __init__(self, *, base_url: str, model: str, timeout_s: float) -> None:
        """Store the server, the model tag and the per-request timeout in seconds."""
        self._url = f"{base_url.rstrip('/')}/api/generate"
        self._model = model
        self._timeout_s = timeout_s

    async def generate(self, prompt: str, max_tokens: int, temperature: float) -> str:
        """Return the model's reply.

        Args:
            prompt: Full judge prompt.
            max_tokens: Most tokens to generate.
            temperature: Sampling temperature.
        Returns:
            The reply text.
        Raises:
            httpx.HTTPError: If Ollama is unreachable, times out or returns an error status.
        """
        body = {
            "model": self._model, "prompt": prompt, "stream": False, "think": False, "keep_alive": _JUDGE_KEEP_ALIVE,
            "options": {"num_predict": max_tokens, "temperature": temperature},
        }
        async with httpx.AsyncClient(timeout=self._timeout_s) as client:
            response = await client.post(self._url, json=body)
        response.raise_for_status()
        return str(response.json()["response"])


def make_judge(
    *, model: str | None = None, base_url: str | None = None, timeout_s: float = _DEFAULT_JUDGE_TIMEOUT_S
) -> OllamaJudgeClient:
    """Create the LLM judge with the separation invariant applied.

    Args:
        model: Explicit judge model; falls back to env JUDGE_MODEL then gemma4:31b.
        base_url: Ollama base URL; falls back to env JUDGE_OLLAMA_URL then default.
        timeout_s: Per-request timeout in seconds.
    Returns:
        A configured judge client.
    Raises:
        JudgeModelCollisionError: If the resolved judge equals an engine generation model.
    """
    resolved_model = judge_config.resolve_judge_model(requested=model)
    resolved_url = base_url or judge_config.resolve_judge_url()
    return OllamaJudgeClient(base_url=resolved_url, model=resolved_model, timeout_s=timeout_s)


def resolve_judge_model() -> str:
    """Return the resolved judge model name (applies the separation invariant)."""
    return judge_config.resolve_judge_model()


def ollama_reachable(model: str, base_url: str | None = None) -> bool:
    """Return True if Ollama is running AND the judge model is pulled.

    Args:
        model: Judge model name expected in the Ollama tag list.
        base_url: Ollama base URL; falls back to env JUDGE_OLLAMA_URL then default.
    Returns:
        True when the model (or its ``:latest`` alias) is available.
    """
    url = base_url or judge_config.resolve_judge_url()
    try:
        resp = httpx.get(f"{url}/api/tags", timeout=_REACHABLE_TIMEOUT_S)
        resp.raise_for_status()
        available = {m["name"] for m in resp.json().get("models", [])}
        return model in available or f"{model}:latest" in available
    except Exception:  # noqa: BLE001 — reachability probe, any failure means "not reachable"
        return False
