"""
test_prefix_loader.py — Unit tests for the distortion prefix YAML loader.

Does NOT: perform graph I/O, call LLMs, or write files.
Dependencies injected: None.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

import npc_engine.engines.gossip.strategies.prefix_loader as _prefix_loader_mod
from npc_engine.engines.gossip.strategies.prefix_loader import get_distortion_prefix


def test_get_distortion_prefix_exaggeration() -> None:
    prefix = get_distortion_prefix("exaggeration")
    assert "catastrophic" in prefix.lower()


def test_get_distortion_prefix_role_swap() -> None:
    prefix = get_distortion_prefix("role_swap")
    assert isinstance(prefix, str)
    assert len(prefix) > 0


def test_get_distortion_prefix_timeline_shift() -> None:
    prefix = get_distortion_prefix("timeline_shift")
    assert isinstance(prefix, str)
    assert len(prefix) > 0


def test_get_distortion_prefix_unknown_raises() -> None:
    with pytest.raises(KeyError):
        get_distortion_prefix("nonexistent")


def test_get_distortion_prefix_returns_string() -> None:
    for key in ("exaggeration", "role_swap", "timeline_shift"):
        result = get_distortion_prefix(key)
        assert isinstance(result, str), f"expected str for key={key!r}, got {type(result)}"


def test_prefix_loader_honours_configured_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """get_distortion_prefix reads from Settings.DISTORTION_YAML_PATH, not a hardcoded path."""
    custom_yaml = tmp_path / "distortion.yaml"
    custom_yaml.write_text("extra_key: extra_prefix\n", encoding="utf-8")

    mock_settings = MagicMock()
    mock_settings.DISTORTION_YAML_PATH = str(custom_yaml)
    monkeypatch.setattr(_prefix_loader_mod, "get_settings", lambda: mock_settings)
    monkeypatch.setattr(_prefix_loader_mod, "_PREFIX_CACHE", None)

    result = _prefix_loader_mod.get_distortion_prefix("extra_key")
    assert result == "extra_prefix"
