"""
Package: services
Layer: services
Purpose: Shared domain services (moderation) consumed by engines and API.
Does NOT: define HTTP routes, graph queries, or LLM calls.
Public surface: InputModerationService, OutputModerationService (both from moderation).
"""

from __future__ import annotations
