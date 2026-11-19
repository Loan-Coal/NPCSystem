"""
test_ocp_residuals.py — Unit tests for REM-W4 OCP residuals (ISSUE-104).

Verifies that the remaining OCP-residual fixes are in place:
2. covert_event_factory defines SchemeStepKind enum.
3. engines/tts/factory has a registry (registered_tts_backends + build_tts_client).
"""

from __future__ import annotations

from enum import Enum
from types import SimpleNamespace


# ---------------------------------------------------------------------------
# 3. SchemeStepKind enum
# ---------------------------------------------------------------------------


def test_scheme_step_kind_is_enum() -> None:
    """SchemeStepKind is an Enum with an ADVANCE member that is a string value."""
    from npc_engine.engines.scheming.covert_event_factory import SchemeStepKind

    assert issubclass(SchemeStepKind, Enum)
    assert isinstance(SchemeStepKind.ADVANCE.value, str)


def test_scheme_step_kind_advance_equals_constant() -> None:
    """SchemeStepKind.ADVANCE equals 'scheme_advance' and the existing constant."""
    from npc_engine.engines.scheming.covert_event_factory import (
        COVERT_SCHEME_EVENT_TYPE,
        SchemeStepKind,
    )

    assert SchemeStepKind.ADVANCE == "scheme_advance"
    assert SchemeStepKind.ADVANCE == COVERT_SCHEME_EVENT_TYPE


# ---------------------------------------------------------------------------
# 4. TTS backend registry
# ---------------------------------------------------------------------------


def test_registered_tts_backends_returns_builtins() -> None:
    """registered_tts_backends() exposes at least piper and mock."""
    from npc_engine.engines.tts.factory import registered_tts_backends

    backends = registered_tts_backends()
    assert "piper" in backends
    assert "mock" in backends


def test_register_tts_backend_extends_registry() -> None:
    """register_tts_backend adds a new entry without mutating existing ones."""
    from npc_engine.engines.tts.factory import (
        _TTS_REGISTRY,
        register_tts_backend,
        registered_tts_backends,
    )
    from npc_engine.engines.tts.mock_adapter import MockTTSAdapter

    register_tts_backend("_test_tts_stub", lambda s: MockTTSAdapter())
    try:
        assert "_test_tts_stub" in registered_tts_backends()
        assert "piper" in registered_tts_backends()
    finally:
        _TTS_REGISTRY.pop("_test_tts_stub", None)


def test_build_tts_client_returns_none_when_disabled() -> None:
    """build_tts_client returns None when TTS_ENABLED is False."""
    from npc_engine.engines.tts.factory import build_tts_client

    settings = SimpleNamespace(TTS_ENABLED=False, TTS_BACKEND="piper")
    result = build_tts_client(settings)
    assert result is None


def test_build_tts_client_returns_mock_when_enabled() -> None:
    """build_tts_client returns a MockTTSAdapter for TTS_BACKEND='mock'."""
    from npc_engine.engines.tts.factory import build_tts_client
    from npc_engine.engines.tts.mock_adapter import MockTTSAdapter

    settings = SimpleNamespace(TTS_ENABLED=True, TTS_BACKEND="mock")
    result = build_tts_client(settings)
    assert isinstance(result, MockTTSAdapter)


def test_build_tts_client_raises_for_unknown_backend() -> None:
    """build_tts_client raises ValueError for an unregistered backend name."""
    from npc_engine.engines.tts.factory import build_tts_client

    settings = SimpleNamespace(TTS_ENABLED=True, TTS_BACKEND="nonexistent_backend_xyz")
    try:
        build_tts_client(settings)
        raise AssertionError("Expected ValueError")
    except ValueError as exc:
        assert "nonexistent_backend_xyz" in str(exc)
