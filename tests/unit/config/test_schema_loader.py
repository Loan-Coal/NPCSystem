"""
test_schema_loader.py - Unit tests for schema file loading and validation.

Does NOT: test API route behavior.

Dependencies injected: tmp_path and monkeypatch fixtures.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from npc_engine.schema.context_config_models import LLMConfig
from npc_engine.schema.llm_schema_loader import load_llm_config
from npc_engine.schema.schema_loader import load_game_schema
from npc_engine.utils.errors import (
    LLMConfigMisconfiguredError,
    LLMConfigValidationError,
    SchemaMisconfiguredError,
)


def _write_schema(path: Path) -> None:
    path.write_text(
        """
schema_version: "1.0"
core_types:
  character:
    extension_fields:
      bravery:
        type: int
        range: [0, 100]
        default: 50
        description: "Bravery score"
        semantics: [gossip_weight]
        indexed: false
enum_extensions:
  event_type: [ritual]
""".strip(),
        encoding="utf-8",
    )


def test_load_game_schema_valid_file(tmp_path: Path) -> None:
    """Schema loader should parse a valid schema file."""

    schema_path = tmp_path / "game_schema.yaml"
    _write_schema(path=schema_path)

    schema = load_game_schema(schema_path=str(schema_path))

    assert schema.schema_version == "1.0"
    assert "character" in schema.core_types
    assert schema.enum_extensions.event_type == ["ritual"]


def test_load_game_schema_raises_when_missing(tmp_path: Path) -> None:
    """Schema loader should fail fast if the schema file is missing."""

    missing_path = tmp_path / "missing_schema.yaml"

    with pytest.raises(SchemaMisconfiguredError):
        load_game_schema(schema_path=str(missing_path))


def test_load_game_schema_raises_typed_error_on_read_failure(monkeypatch, tmp_path: Path) -> None:
    """Schema loader should wrap file read failures as misconfiguration errors."""

    schema_path = tmp_path / "game_schema.yaml"
    _write_schema(path=schema_path)

    def _raise_os_error(*args, **kwargs):
        raise OSError("read failed")

    monkeypatch.setattr(Path, "read_text", _raise_os_error)

    with pytest.raises(SchemaMisconfiguredError):
        load_game_schema(schema_path=str(schema_path))


def test_load_game_schema_raises_validation_error_for_list_root(tmp_path: Path) -> None:
    """A schema YAML whose root is a list should raise SchemaValidationError."""

    from npc_engine.utils.errors import SchemaValidationError

    schema_path = tmp_path / "bad.yaml"
    schema_path.write_text("- item1\n- item2\n", encoding="utf-8")

    with pytest.raises(SchemaValidationError):
        load_game_schema(schema_path=str(schema_path))


def test_load_game_schema_raises_validation_error_for_wrong_version(tmp_path: Path) -> None:
    """A schema with an unsupported schema_version should raise SchemaValidationError."""

    from npc_engine.utils.errors import SchemaValidationError

    schema_path = tmp_path / "bad_version.yaml"
    schema_path.write_text('schema_version: "99.0"\n', encoding="utf-8")

    with pytest.raises(SchemaValidationError):
        load_game_schema(schema_path=str(schema_path))


def test_load_game_schema_raises_validation_error_for_invalid_field_type(tmp_path: Path) -> None:
    """A schema with an unrecognised extension field type should raise SchemaValidationError."""

    from npc_engine.utils.errors import SchemaValidationError

    schema_path = tmp_path / "bad_field.yaml"
    schema_path.write_text(
        """
schema_version: "1.0"
core_types:
  character:
    extension_fields:
      bad_field:
        type: uuid
""".strip(),
        encoding="utf-8",
    )

    with pytest.raises(SchemaValidationError):
        load_game_schema(schema_path=str(schema_path))


# ---------------------------------------------------------------------------
# load_llm_config — the v1.4+ llm_config loader (llm_schema_loader.py)
# ---------------------------------------------------------------------------

_SHIPPED_LLM_CONFIG = Path(__file__).resolve().parents[3] / "src" / "npc_engine" / "config" / "llm_config.yaml"


def test_load_llm_config_parses_the_shipped_config() -> None:
    """The repo's own llm_config.yaml must load into a typed LLMConfig."""

    config = load_llm_config(config_path=str(_SHIPPED_LLM_CONFIG))

    assert isinstance(config, LLMConfig)
    assert config.prompt_schema_version.startswith("v")
    assert config.session_turns_budget_tokens > 0


def test_load_llm_config_raises_when_missing(tmp_path: Path) -> None:
    """A missing llm_config file is a misconfiguration, not a validation error."""

    with pytest.raises(LLMConfigMisconfiguredError):
        load_llm_config(config_path=str(tmp_path / "missing_llm_config.yaml"))


def test_load_llm_config_wraps_read_failure_as_misconfiguration(monkeypatch, tmp_path: Path) -> None:
    """An OSError while reading the file must surface as LLMConfigMisconfiguredError."""

    config_path = tmp_path / "llm_config.yaml"
    config_path.write_text("prompt_schema_version: v1\n", encoding="utf-8")

    def _raise_os_error(*args, **kwargs):
        raise OSError("read failed")

    monkeypatch.setattr(Path, "read_text", _raise_os_error)

    with pytest.raises(LLMConfigMisconfiguredError, match="read failed"):
        load_llm_config(config_path=str(config_path))


@pytest.mark.parametrize(
    "content",
    ["- item1\n- item2\n", "key: [unclosed\n"],
    ids=["list_root", "malformed_yaml"],
)
def test_load_llm_config_rejects_non_mapping_yaml(tmp_path: Path, content: str) -> None:
    """A list root or unparseable YAML must raise LLMConfigValidationError."""

    config_path = tmp_path / "llm_config.yaml"
    config_path.write_text(content, encoding="utf-8")

    with pytest.raises(LLMConfigValidationError):
        load_llm_config(config_path=str(config_path))


def test_load_llm_config_rejects_schema_invalid_mapping(tmp_path: Path) -> None:
    """A mapping that fails LLMConfig validation must raise LLMConfigValidationError."""

    config_path = tmp_path / "llm_config.yaml"
    config_path.write_text("prompt_schema_version: v1\nsession_turns_budget_tokens: 0\n", encoding="utf-8")

    with pytest.raises(LLMConfigValidationError, match="session_turns_budget_tokens"):
        load_llm_config(config_path=str(config_path))
