"""
config_validators.py — Pure validation functions for Settings field values.
Layer: config
Purpose: Pure validation functions for Settings field values.

Does NOT: read from environment, instantiate Settings, or perform I/O.

Dependencies injected: None.
"""

from __future__ import annotations

import re
from pathlib import Path

# Go's time.ParseDuration grammar, which is what Ollama uses to read keep_alive.
# Deliberately has no day unit: "30d" is a parse error in Go, not 30 days.
_GO_DURATION_PATTERN = re.compile(r"-?\d+(?:\.\d+)?(?:ns|us|ms|s|m|h)")


# The secret shipped in the example/dev .env. Allowed in dev so the local stack
# and test suite work out of the box, but it is public (committed), so it must be
# rejected outside dev (L1-04) the same way the weak Neo4j password is.
_KNOWN_DEV_API_KEY_SECRET = "local_dev_secret_change_this_2026"


def check_api_key_secret(value: str, env: str = "dev") -> str:
    """Reject weak, placeholder, or shipped-dev API secrets.

    Args:
        value: str — raw API_KEY_SECRET value from the environment.
        env: Current ENV value ("dev", "staging", or "prod").

    Returns:
        Stripped, validated secret string.

    Raises:
        ValueError: if the value is shorter than 16 chars, matches a known
            placeholder, or is the shipped dev secret while env is not "dev".
    """
    stripped = value.strip()
    blocked = {"change-me", "replace_with_strong_secret", ""}
    if len(stripped) < 16 or stripped in blocked:
        raise ValueError("API_KEY_SECRET must be a non-placeholder secret with length >= 16")
    if stripped == _KNOWN_DEV_API_KEY_SECRET and env != "dev":
        raise ValueError(
            "API_KEY_SECRET must not use the shipped dev secret in staging/prod. "
            "Set a strong, unique secret via the API_KEY_SECRET environment variable."
        )
    return stripped


def check_optional_api_key_secret(value: str | None, env: str = "dev") -> str | None:
    """Reject weak optional API keys when set; pass through None unchanged.

    Applied to API_KEY_GRAPH_WRITE and API_KEY_GRAPH_ADMIN, which are optional
    (None = not configured) but must not be weak when explicitly provided (ISSUE-301).

    Args:
        value: Raw optional API key value, or None when unset.
        env: Current ENV value ("dev", "staging", or "prod").

    Returns:
        None when value is None; stripped, validated key string otherwise.

    Raises:
        ValueError: Delegated from check_api_key_secret when the key is weak.
    """
    if value is None:
        return None
    return check_api_key_secret(value, env=env)


def check_idempotency_enforced(enabled: bool, env: str) -> bool:
    """Require IDEMPOTENCY_ENFORCE_HEADER outside dev (DEC-111); off = replay-able mutations.

    Args:
        enabled: Raw IDEMPOTENCY_ENFORCE_HEADER value.
        env: Current ENV value ("dev", "staging", or "prod").
    Returns:
        The flag unchanged when valid.
    Raises:
        ValueError: when enabled is False and env is not "dev".
    """
    if not enabled and env != "dev":
        raise ValueError(
            "IDEMPOTENCY_ENFORCE_HEADER must be true in staging/prod; mutating "
            "endpoints are replay-able otherwise. Set IDEMPOTENCY_ENFORCE_HEADER=true."
        )
    return enabled


def check_rate_limit_enabled(enabled: bool, env: str) -> bool:
    """Require RATE_LIMIT_ENABLED outside dev (D01-002); off = unthrottled API access.

    Args:
        enabled: Raw RATE_LIMIT_ENABLED value.
        env: Current ENV value ("dev", "staging", or "prod").
    Returns:
        The flag unchanged when valid.
    Raises:
        ValueError: when enabled is False and env is not "dev".
    """
    if not enabled and env != "dev":
        raise ValueError(
            "RATE_LIMIT_ENABLED must be true in staging/prod; the API is unthrottled "
            "otherwise. Set RATE_LIMIT_ENABLED=true."
        )
    return enabled


def check_api_v1_prefix(value: str) -> str:
    """Ensure the API prefix is a stable, non-root absolute path segment.

    Args:
        value: str — raw API_V1_PREFIX value from the environment.

    Returns:
        Stripped prefix with trailing slash removed.

    Raises:
        ValueError: if the prefix does not start with '/' or equals '/'.
    """
    prefix = value.strip()
    if not prefix.startswith("/"):
        raise ValueError("API_V1_PREFIX must start with '/'")
    if prefix == "/":
        raise ValueError("API_V1_PREFIX cannot be '/'")
    return prefix.rstrip("/")


def _resolve_config_path(value: str, project_root: Path, field_name: str) -> str:
    """Reject empty paths and resolve relative paths from the project root.

    Args:
        value: str — raw path value from the environment.
        project_root: Path — absolute path to the npc_engine package directory.
        field_name: str — setting name used in the error message.

    Returns:
        Resolved absolute path string.

    Raises:
        ValueError: if the path is empty after stripping whitespace.
    """
    path = value.strip()
    if not path:
        raise ValueError(f"{field_name} cannot be empty")
    candidate = Path(path)
    if candidate.is_absolute():
        return str(candidate)
    return str((project_root / candidate).resolve())


def check_game_schema_path(value: str, project_root: Path) -> str:
    """Reject empty schema paths and resolve relative paths from the project root.

    Args:
        value: str — raw GAME_SCHEMA_PATH value from the environment.
        project_root: Path — absolute path to the npc_engine package directory.

    Returns:
        Resolved absolute path string.

    Raises:
        ValueError: if the path is empty after stripping whitespace.
    """
    return _resolve_config_path(value, project_root, "GAME_SCHEMA_PATH")


def normalize_extension_sources(value: str) -> str:
    """Normalize comma-delimited extension source paths for deterministic parsing.

    Args:
        value: str — raw TYPE_REGISTRY_EXTENSION_SOURCES value from the environment.

    Returns:
        Comma-joined string of stripped, non-empty items; empty string if no valid items.
    """
    items = [item.strip() for item in value.split(",") if item.strip()]
    return ",".join(items)


def check_llm_config_path(value: str, project_root: Path) -> str:
    """Reject empty LLM config paths and resolve relative paths from the project root.

    Args:
        value: str — raw LLM_CONFIG_PATH value from the environment.
        project_root: Path — absolute path to the npc_engine package directory.

    Returns:
        Resolved absolute path string.

    Raises:
        ValueError: if the path is empty after stripping whitespace.
    """
    return _resolve_config_path(value, project_root, "LLM_CONFIG_PATH")


def check_idempotency_header_name(value: str) -> str:
    """Ensure the idempotency header setting is a non-empty string.

    Args:
        value: str — raw IDEMPOTENCY_HEADER_NAME value from the environment.

    Returns:
        Stripped header name string.

    Raises:
        ValueError: if the value is empty after stripping whitespace.
    """
    header_name = value.strip()
    if not header_name:
        raise ValueError("IDEMPOTENCY_HEADER_NAME cannot be empty")
    return header_name


def check_positive_idempotency_value(value: int) -> int:
    """Ensure idempotency timing values are positive integers.

    Args:
        value: int — raw timing value (pending timeout, retention hours, or cleanup interval).

    Returns:
        Validated positive integer.

    Raises:
        ValueError: if value is not greater than zero.
    """
    if value <= 0:
        raise ValueError("idempotency timing values must be greater than 0")
    return value


def check_embedding_reconcile_interval(value: int) -> int:
    """Ensure the embedding reconciler interval is a positive number of seconds.

    Args:
        value: int — raw EMBEDDING_RECONCILE_INTERVAL_SECONDS value from the environment.

    Returns:
        Validated interval in seconds.

    Raises:
        ValueError: if value is not greater than zero.
    """
    if value <= 0:
        raise ValueError("EMBEDDING_RECONCILE_INTERVAL_SECONDS must be greater than 0")
    return value


def check_currency_transfer_limit(value: int) -> int:
    """Ensure configurable currency limits are positive integers.

    Args:
        value: int — raw currency limit value (max per transaction or per session).

    Returns:
        Validated positive integer.

    Raises:
        ValueError: if value is not greater than zero.
    """
    if value <= 0:
        raise ValueError("currency limits must be greater than 0")
    return value


def check_package_data_path(value: str, project_root: Path) -> str:
    """Resolve a package-internal data file path against the package root.

    Args:
        value: str — raw path value, relative or absolute.
        project_root: Path — absolute path to the npc_engine package directory.

    Returns:
        Resolved absolute path string.

    Raises:
        ValueError: if the path is empty after stripping whitespace.
    """
    return _resolve_config_path(value, project_root, "data path")


def check_distortion_yaml_path(value: str, project_root: Path) -> str:
    """Resolve the distortion YAML path; reject empty values.

    Args:
        value: str — raw DISTORTION_YAML_PATH value from the environment.
        project_root: Path — absolute path to the npc_engine package directory.

    Returns:
        Resolved absolute path string.

    Raises:
        ValueError: if the path is empty after stripping whitespace.
    """
    path = value.strip()
    if not path:
        raise ValueError("DISTORTION_YAML_PATH cannot be empty")
    candidate = Path(path)
    if candidate.is_absolute():
        return str(candidate)
    return str((project_root / candidate).resolve())


def check_quest_template_dir(value: str, project_root: Path) -> str:
    """Resolve the quest template directory path; reject empty values.

    Args:
        value: str — raw QUEST_TEMPLATE_DIR value from the environment.
        project_root: Path — absolute path to the npc_engine package directory.

    Returns:
        Resolved absolute path string.

    Raises:
        ValueError: if the path is empty after stripping whitespace.
    """
    path = value.strip()
    if not path:
        raise ValueError("QUEST_TEMPLATE_DIR cannot be empty")
    candidate = Path(path)
    if candidate.is_absolute():
        return str(candidate)
    return str((project_root / candidate).resolve())


_NEO4J_WEAK_PASSWORD = "password"


def check_neo4j_password(value: str, env: str) -> str:
    """Reject the default weak NEO4J_PASSWORD when running outside dev.

    In dev the literal "password" is allowed so the shared suite and local
    Docker Compose setup work without config changes. In staging/prod the
    literal is rejected to prevent accidental DB compromise.

    Args:
        value: Raw NEO4J_PASSWORD value from the environment.
        env: Current ENV value ("dev", "staging", or "prod").

    Returns:
        The password string unchanged when valid.

    Raises:
        ValueError: when value equals the weak literal and env is not "dev".
    """
    if value == _NEO4J_WEAK_PASSWORD and env != "dev":
        raise ValueError(
            "NEO4J_PASSWORD must not use the default 'password' value in staging/prod. "
            "Set a strong, unique password via the NEO4J_PASSWORD environment variable."
        )
    return value


def check_ollama_keep_alive(value: str) -> str:
    """Reject keep_alive values Ollama's Go duration parser would not accept.

    Ollama parses this field with time.ParseDuration, so "30", "30 minutes" and
    "30d" are not durations -- Go has no day unit. Each of those is dropped or
    rejected by the backend, and the model silently reverts to the 5-minute
    default eviction this setting exists to prevent, with nothing in the logs to
    say so. A NEGATIVE duration ("-1m") pins the model in memory indefinitely.

    Args:
        value: Raw OLLAMA_KEEP_ALIVE value from the environment.

    Returns:
        The stripped, validated duration string.

    Raises:
        ValueError: if the value is not a Go duration with a ns/us/ms/s/m/h unit.
    """
    stripped = value.strip()
    if _GO_DURATION_PATTERN.fullmatch(stripped) is None:
        raise ValueError(
            "OLLAMA_KEEP_ALIVE must be a Go duration such as '30m', '90s', '1h' or "
            f"'-1m' (never unload); got {value!r}. Go has no day unit."
        )
    return stripped
