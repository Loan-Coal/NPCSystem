"""
factory.py - Creates LLM adapter instances from per-engine config.
Layer: engines
Purpose: Pure dispatcher registry for LLM backend constructors keyed by name.
Does NOT: define any backend-specific build logic or import adapter modules directly.
Dependencies injected: Settings, EngineModelConfig.
Used by: api.dependencies, engines.llm_config_models (backend validation).

Extension point (OCP): add a new local/remote LLM backend by writing an adapter
module that calls register_backend("name", ctor) at import time, then importing
it from engines/llm/__init__.py so registration runs on package import. Config
validation (llm_config_models) accepts any registered backend, so no Literal needs
editing. The factory has no knowledge of specific backends. A backend that needs
new credentials adds a Settings field, reads it in its registration code, and adds
an .env.example line in the same change, or check-dead-surface fails (D02-008).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable

from npc_engine.config import Settings
from npc_engine.engines.llm.admission_control import GatedLLMAdapter, get_default_gate
from npc_engine.engines.llm.protocols import LLMClientProtocol

if TYPE_CHECKING:
    from npc_engine.engines.llm_config_models import EngineModelConfig


_REGISTRY: dict[str, Callable[..., LLMClientProtocol]] = {}


def register_backend(name: str, constructor: Callable[..., LLMClientProtocol]) -> None:
    """Register a backend constructor under the given name."""
    _REGISTRY[name] = constructor


def registered_backends() -> frozenset[str]:
    """Return the set of currently-registered backend names.

    Single source of truth for which backends are valid: config validation checks
    against this rather than a hardcoded Literal, so a registered backend is always
    accepted and an unregistered one fails at config load (not at first generate).
    """
    return frozenset(_REGISTRY)


def _resolve_timeout(engine_config: EngineModelConfig, settings: Settings) -> float:
    """Return per-engine transport timeout in seconds.

    Used by adapter builder functions to resolve the HTTP transport ceiling.
    Uses ``engine_config.timeouts_ms.full`` when the engine declares one,
    falling back to the process-wide ``settings.LLM_TIMEOUT_SECONDS``.
    """
    if engine_config.timeouts_ms is not None:
        return engine_config.timeouts_ms.full / 1000.0
    return settings.LLM_TIMEOUT_SECONDS


def create_llm_client_for_engine(
    engine_config: EngineModelConfig,
    settings: Settings,
) -> LLMClientProtocol:
    """Return a backend adapter configured from a per-engine LLM config.

    The backend type is taken from ``engine_config.llm.backend``; connection
    parameters (URLs, per-engine timeout) are taken from ``engine_config`` and
    ``settings``.  Per-engine ``timeouts_ms.full`` is used as the HTTP transport
    ceiling; ``settings.LLM_TIMEOUT_SECONDS`` is the fallback when absent.

    Args:
        engine_config: Validated per-engine LLM configuration.
        settings: Application settings providing backend URLs and timeout fallback.

    Returns:
        Concrete LLMClientProtocol for the engine's declared backend.

    Raises:
        ValueError: If the backend declared in engine_config is unsupported or
            a required URL setting is missing.
    """
    backend = engine_config.llm.backend
    constructor = _REGISTRY.get(backend)
    if constructor is None:
        raise ValueError(f"Unsupported LLM backend: {backend!r}")
    inner = constructor(engine_config=engine_config, settings=settings)
    gate = get_default_gate(max_concurrent=settings.LLM_ADMISSION_MAX_CONCURRENT)
    return GatedLLMAdapter(inner=inner, gate=gate, engine_name=engine_config.engine)
