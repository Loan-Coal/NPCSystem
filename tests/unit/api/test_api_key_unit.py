"""
test_api_key_unit.py - Unit tests for auth/api_key.py token validation and scope resolution.

Does NOT: start a server or touch Neo4j.

Dependencies injected: Settings constructed inline.
"""
from __future__ import annotations

import pytest

pytest.importorskip("neo4j")

from npc_engine.auth.api_key import validate_bearer_token, resolve_scope_from_authorization
from npc_engine.auth.permissions import SCOPE_GRAPH_ADMIN, SCOPE_GRAPH_WRITE
from npc_engine.utils.errors import AuthError

_STRONG_SECRET = "local_dev_secret_change_this_2026"
_STRONG_ADMIN = "a_strong_admin_key_longer_than_16a"
_STRONG_WRITE = "a_strong_write_key_longer_than_16w"


def _make_settings(admin: str | None = None, write: str | None = None):
    from npc_engine.config import Settings

    return Settings(  # type: ignore[call-arg]
        API_KEY_SECRET=_STRONG_SECRET,
        API_KEY_GRAPH_ADMIN=admin,
        API_KEY_GRAPH_WRITE=write,
    )


# ---------------------------------------------------------------------------
# validate_bearer_token
# ---------------------------------------------------------------------------


def test_validate_bearer_token_raises_on_wrong_token() -> None:
    """Wrong token must raise AuthError with reason invalid_secret."""
    with pytest.raises(AuthError):
        validate_bearer_token(
            authorization=f"Bearer wrong_token_value",
            expected_secret=_STRONG_SECRET,
        )


def test_validate_bearer_token_passes_on_correct_token() -> None:
    """Correct token must return None (no exception)."""
    result = validate_bearer_token(
        authorization=f"Bearer {_STRONG_SECRET}",
        expected_secret=_STRONG_SECRET,
    )
    assert result is None


def test_validate_bearer_token_raises_on_missing_bearer_prefix() -> None:
    """Header without 'Bearer ' prefix must raise AuthError."""
    with pytest.raises(AuthError):
        validate_bearer_token(
            authorization=_STRONG_SECRET,
            expected_secret=_STRONG_SECRET,
        )


# ---------------------------------------------------------------------------
# resolve_scope_from_authorization — no matching key
# ---------------------------------------------------------------------------


def test_resolve_scope_no_matching_key_raises() -> None:
    """Token that matches no configured secret must raise AuthError."""
    settings = _make_settings()
    with pytest.raises(AuthError):
        resolve_scope_from_authorization(
            authorization="Bearer completely_wrong_token_xyz",
            settings=settings,
        )


# ---------------------------------------------------------------------------
# resolve_scope_from_authorization — graph-admin key
# ---------------------------------------------------------------------------


def test_resolve_scope_graph_admin_key_returns_admin_scope() -> None:
    """Token matching API_KEY_GRAPH_ADMIN must resolve to SCOPE_GRAPH_ADMIN."""
    settings = _make_settings(admin=_STRONG_ADMIN, write=_STRONG_WRITE)
    scope = resolve_scope_from_authorization(
        authorization=f"Bearer {_STRONG_ADMIN}",
        settings=settings,
    )
    assert scope == SCOPE_GRAPH_ADMIN


# ---------------------------------------------------------------------------
# resolve_scope_from_authorization — graph-write key
# ---------------------------------------------------------------------------


def test_resolve_scope_graph_write_key_returns_write_scope() -> None:
    """Token matching API_KEY_GRAPH_WRITE must resolve to SCOPE_GRAPH_WRITE."""
    settings = _make_settings(admin=_STRONG_ADMIN, write=_STRONG_WRITE)
    scope = resolve_scope_from_authorization(
        authorization=f"Bearer {_STRONG_WRITE}",
        settings=settings,
    )
    assert scope == SCOPE_GRAPH_WRITE


def test_resolve_scope_fallback_secret_returns_admin_scope() -> None:
    """Token matching the fallback API_KEY_SECRET must resolve to SCOPE_GRAPH_ADMIN."""
    settings = _make_settings()
    scope = resolve_scope_from_authorization(
        authorization=f"Bearer {_STRONG_SECRET}",
        settings=settings,
    )
    assert scope == SCOPE_GRAPH_ADMIN
