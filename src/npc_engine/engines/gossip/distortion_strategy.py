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
# Insertion order is deterministic; legacy index mapping is preserved by the import
# order at the bottom of this file (omission=0, exaggeration=1, role_swap=2, timeline_shift=3).
STRATEGY_REGISTRY: dict[str, DistortionStrategy] = {}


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
    """Live, insertion-ordered tuple of registered strategy keys (SEV-22).

    Reflects strategies registered after import so a new strategy file is reachable
    without editing this module. Order is deterministic (dict insertion order), so the
    seed-to-strategy mapping stays stable for the existing built-ins.

    Returns:
        Tuple of strategy key strings in registration order.
    """
    return tuple(STRATEGY_REGISTRY)


# Trigger self-registration of built-in strategies in stable legacy order:
#   index 0 → omission, index 1 → exaggeration, index 2 → role_swap, index 3 → timeline_shift
# These imports must follow register_strategy() so the partially-initialized module
# already exposes it when strategy modules do `from distortion_strategy import register_strategy`.
from npc_engine.engines.gossip.strategies import omission as _omission_m  # noqa: F401, E402
from npc_engine.engines.gossip.strategies import exaggeration as _exaggeration_m  # noqa: F401, E402
from npc_engine.engines.gossip.strategies import role_swap as _role_swap_m  # noqa: F401, E402
from npc_engine.engines.gossip.strategies import timeline_shift as _timeline_shift_m  # noqa: F401, E402
