"""
test_rate_limit_setting.py - Settings-level guard: RATE_LIMIT_ENABLED must be true outside dev (D01-002).

Does NOT: start a server, touch Neo4j, or read the real environment.

Dependencies injected: None.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from npc_engine.config import Settings


def _base_prod_settings() -> dict:
    # Explicitly override .env dev defaults so only the tested field can fail.
    return {
        "ENV": "prod",
        "API_KEY_SECRET": "npc_prod_secret_2026_very_strong",
        "NEO4J_URI": "bolt://localhost:7687",
        "NEO4J_USER": "neo4j",
        "NEO4J_PASSWORD": "strong_prod_password",
        "LOG_LEVEL": "INFO",
        "LOG_LLM_PROMPTS": False,
        "IDEMPOTENCY_ENFORCE_HEADER": True,
    }


def test_settings_rate_limit_disabled_raises_in_prod() -> None:
    """Settings must refuse to construct when RATE_LIMIT_ENABLED=False and ENV=prod."""

    with pytest.raises(ValidationError, match="RATE_LIMIT_ENABLED"):
        Settings(**{**_base_prod_settings(), "RATE_LIMIT_ENABLED": False})


def test_settings_rate_limit_disabled_allowed_in_dev() -> None:
    """RATE_LIMIT_ENABLED=False is permitted in dev for local convenience."""

    settings = Settings(
        ENV="dev",
        API_KEY_SECRET="npc_dev_secret_2026_alpha",
        NEO4J_URI="bolt://localhost:7687",
        NEO4J_USER="neo4j",
        NEO4J_PASSWORD="password",
        RATE_LIMIT_ENABLED=False,
    )
    assert settings.RATE_LIMIT_ENABLED is False
