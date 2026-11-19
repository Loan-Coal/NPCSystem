"""
Package: services
Layer: services
Purpose: Shared domain services (moderation) consumed by engines and API.
Does NOT: define HTTP routes, graph queries, or LLM calls.
Dependencies injected: None at the package level; each service takes deps via __init__.
Public surface: InputModerationService, OutputModerationService.
"""

from __future__ import annotations
