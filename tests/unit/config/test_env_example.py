"""
test_env_example.py - Bidirectional coverage gate for .env.example.

Does NOT: instantiate Settings or read from environment variables.

Dependencies injected: None.
"""
from __future__ import annotations

import re
from pathlib import Path

from npc_engine.config import Settings

_ENV_EXAMPLE_PATH = Path(__file__).resolve().parents[3] / ".env.example"


def _parse_env_example_keys() -> set[str]:
    """Return all non-commented key names from the root .env.example."""
    keys: set[str] = set()
    for line in _ENV_EXAMPLE_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = re.match(r"^([A-Z][A-Z0-9_]*)=", line)
        if match:
            keys.add(match.group(1))
    return keys


def _settings_field_names() -> set[str]:
    """Return all field names declared on Settings."""
    return set(Settings.model_fields)


def test_every_env_example_key_is_a_settings_field() -> None:
    """Every key in .env.example must correspond to a Settings field."""
    env_keys = _parse_env_example_keys()
    settings_fields = _settings_field_names()
    orphan_keys = env_keys - settings_fields
    assert not orphan_keys, (
        f".env.example has keys that are not Settings fields: {sorted(orphan_keys)}"
    )


def test_every_settings_field_is_in_env_example() -> None:
    """Every Settings field must have an entry in .env.example."""
    env_keys = _parse_env_example_keys()
    settings_fields = _settings_field_names()
    missing_keys = settings_fields - env_keys
    assert not missing_keys, (
        f"Settings fields missing from .env.example: {sorted(missing_keys)}"
    )
