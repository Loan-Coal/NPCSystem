"""
Package: helpers
Layer: api
Purpose: Per-route helper utilities for response shaping, error mapping, and graph warnings.
Public surface: resolve_tick, OkEnvelope, ErrEnvelope, ok_response, error_response, graph_error_to_http, require_node, emit_graph_warnings, attach_warnings_meta.
Does NOT: define routes, middleware, or dependency injection.
"""

from __future__ import annotations

from .route_helpers import (
    ErrEnvelope,
    OkEnvelope,
    error_response,
    graph_error_to_http,
    ok_response,
    require_node,
)
from .clock_helpers import resolve_tick
from .graph_warning_helpers import attach_warnings_meta, emit_graph_warnings

__all__ = [
    "OkEnvelope",
    "resolve_tick",
    "ErrEnvelope",
    "ok_response",
    "error_response",
    "graph_error_to_http",
    "require_node",
    "emit_graph_warnings",
    "attach_warnings_meta",
]
