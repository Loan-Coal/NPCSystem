"""
test_llm_self_registration.py - TDD tests for T31.1 import-time self-registration.

Verifies that:
1. Each LLM backend adapter registers itself via register_backend() at module level.
2. Each distortion strategy module registers itself via register_strategy() at module level.

RED (before T31.1): adapter/strategy modules have no self-registration calls; builder
    functions live in factory.py.
GREEN (after T31.1): each adapter's builder is defined in its own module; factory.py is
    a pure dispatcher.

Design note: tests verify WHERE the builders come from (builder.__module__) rather than
manipulating sys.modules or reloading modules, which corrupts class identity and breaks
other tests' isinstance checks.
"""

from __future__ import annotations


# ---------------------------------------------------------------------------
# LLM backend self-registration — builder lives in its adapter module
# ---------------------------------------------------------------------------


def test_mock_builder_lives_in_mock_adapter() -> None:
    """The 'mock' backend builder must be defined in mock_adapter.py (self-registration).

    RED: today _build_mock is defined in factory.py → builder.__module__ is factory.
    GREEN: _build_mock is defined in mock_adapter.py → builder.__module__ is mock_adapter.
    """
    from npc_engine.engines.llm import factory

    builder = factory._REGISTRY.get("mock")
    assert builder is not None, "mock backend must be registered"
    assert builder.__module__ == "npc_engine.engines.llm.mock_adapter", (
        "mock builder must be defined in mock_adapter.py, not factory.py (T31.1)"
    )


def test_ollama_builder_lives_in_ollama_adapter() -> None:
    """The 'ollama' backend builder must be defined in ollama_adapter.py."""
    from npc_engine.engines.llm import factory

    builder = factory._REGISTRY.get("ollama")
    assert builder is not None, "ollama backend must be registered"
    assert builder.__module__ == "npc_engine.engines.llm.ollama_adapter", (
        "ollama builder must be defined in ollama_adapter.py, not factory.py (T31.1)"
    )


def test_openai_builder_lives_in_openai_adapter() -> None:
    """The 'openai' backend builder must be defined in openai_adapter.py."""
    from npc_engine.engines.llm import factory

    builder = factory._REGISTRY.get("openai")
    assert builder is not None, "openai backend must be registered"
    assert builder.__module__ == "npc_engine.engines.llm.openai_adapter", (
        "openai builder must be defined in openai_adapter.py, not factory.py (T31.1)"
    )


def test_mock_adapter_self_registers_on_import() -> None:
    """Adding a stub backend by importing it (without editing factory.py) makes it available.

    RED: today mock_adapter.py has no register_backend() call at module level —
         factory.py is the sole registrar, so the builder lives in factory.
    GREEN: mock_adapter.py calls register_backend('mock', ...) at module level;
         verified indirectly by test_mock_builder_lives_in_mock_adapter.
    """
    from npc_engine.engines.llm import factory

    assert "mock" in factory.registered_backends(), (
        "mock backend must be registered after importing the llm package"
    )
    # Combined with test_factory_has_no_backend_specific_builders, this proves
    # that mock_adapter.py registered itself (the only remaining registrar).


def test_ollama_adapter_self_registers_on_import() -> None:
    """ollama backend is registered after importing the llm package."""
    from npc_engine.engines.llm import factory

    assert "ollama" in factory.registered_backends()


def test_openai_adapter_self_registers_on_import() -> None:
    """openai backend is registered after importing the llm package."""
    from npc_engine.engines.llm import factory

    assert "openai" in factory.registered_backends()


def test_factory_has_no_backend_specific_builders() -> None:
    """factory.py must not define _build_mock, _build_ollama, or _build_openai.

    These builder functions move to their respective adapter modules in T31.1.
    A pure dispatcher has no backend knowledge.
    """
    import npc_engine.engines.llm.factory as factory_module

    for name in ("_build_mock", "_build_ollama", "_build_openai"):
        assert not hasattr(factory_module, name), (
            f"factory.py must not define {name!r}; move it to its adapter module (T31.1)"
        )


# ---------------------------------------------------------------------------
# Distortion strategy self-registration
# ---------------------------------------------------------------------------


def test_omission_strategy_self_registers_on_import() -> None:
    """omission strategy must be registered after importing the gossip package.

    RED: today omission.py has no register_strategy() call; registry is a hardcoded dict
         in distortion_strategy.py with no register_strategy() function.
    """
    from npc_engine.engines.gossip import distortion_strategy

    assert "omission" in distortion_strategy.STRATEGY_REGISTRY, (
        "omission strategy must be registered after importing the gossip package"
    )


def test_distortion_strategy_exposes_register_strategy() -> None:
    """distortion_strategy.py must expose a register_strategy() function (T31.1).

    RED: today, the registry is a hardcoded dict with no register_strategy() function.
    """
    from npc_engine.engines.gossip import distortion_strategy

    assert callable(getattr(distortion_strategy, "register_strategy", None)), (
        "distortion_strategy must define register_strategy(key, strategy)"
    )
