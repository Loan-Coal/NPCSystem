"""
Module: distortion_strategy
Layer: engines
Purpose: DistortionStrategy Protocol, open STRATEGY_REGISTRY, and register_strategy().
         Built-in strategies self-register at import time (T31.1, DEC-332).
Does NOT: perform I/O, call LLMs, or access the graph.
Dependencies: engines/gossip/strategies/* (imported at bottom for self-registration)
Dependencies injected: None.
Used by: gossip_distort.py
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class DistortionStrategy(Protocol):
    """Callable that applies a single distortion type to a raw event summary.

    Implementors receive the raw summary string and return the distorted version.
    The Protocol is ``runtime_checkable`` so ``isinstance`` checks work in tests.
    """

    def __call__(self, summary: str) -> str:
        """Apply the distortion and return the modified summary.

        Args:
            summary: Raw event summary text.

        Returns:
            Distorted summary string.
        """
        ...


# Open registry populated by each strategy module at import time (T31.1, DEC-332).
STRATEGY_REGISTRY: dict[str, DistortionStrategy] = {}

# Legacy index of each built-in in the seed-to-strategy mapping. Pinned here, not by
# import order: importing a strategy module first makes it register last (circular import).
_BUILTIN_ORDER: tuple[str, ...] = ("omission", "exaggeration", "role_swap", "timeline_shift")


def register_strategy(key: str, strategy: DistortionStrategy) -> None:
    """Register a distortion strategy callable under *key*.

    Called at module level by each strategy module so the registry is populated
    on import without editing this file (OCP / DEC-332).

    Args:
        key: Stable string key identifying the distortion type (e.g. "omission").
        strategy: Callable satisfying DistortionStrategy that applies the distortion.
    """
    STRATEGY_REGISTRY[key] = strategy


def registry_keys() -> tuple[str, ...]:
    """Live tuple of registered strategy keys (SEV-22).

    Built-ins come first in _BUILTIN_ORDER whatever order they registered in, so the
    seed-to-strategy mapping is stable; other strategies follow in registration order,
    so a new strategy file is reachable once something imports it.

    Returns:
        Tuple of strategy key strings: built-ins in legacy order, then the rest.
    """
    builtins = tuple(key for key in _BUILTIN_ORDER if key in STRATEGY_REGISTRY)
    return builtins + tuple(key for key in STRATEGY_REGISTRY if key not in _BUILTIN_ORDER)


# Trigger self-registration of the built-in strategies (index order is _BUILTIN_ORDER).
# These imports must follow register_strategy() so the partially-initialized module
# already exposes it when strategy modules do `from distortion_strategy import register_strategy`.
from npc_engine.engines.gossip.strategies import omission as _omission_m  # noqa: F401, E402
from npc_engine.engines.gossip.strategies import exaggeration as _exaggeration_m  # noqa: F401, E402
from npc_engine.engines.gossip.strategies import role_swap as _role_swap_m  # noqa: F401, E402
from npc_engine.engines.gossip.strategies import timeline_shift as _timeline_shift_m  # noqa: F401, E402
