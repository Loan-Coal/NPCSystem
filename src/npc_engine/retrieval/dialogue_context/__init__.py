"""
Package: dialogue_context
Layer: retrieval
Purpose: Per-session dialogue context cache, Neo4j-backed adapter, and startup warm-up.
Public surface: PartialDialogueContextCache, Neo4jDialogueContextAdapter, warm_up_context.
Does NOT: access Neo4j directly or call LLMs.
"""

from __future__ import annotations

from .dialogue_context_cache import PartialDialogueContextCache
from .dialogue_context_adapter import Neo4jDialogueContextAdapter
from .context_warmup import warm_up_context

__all__ = [
    'PartialDialogueContextCache',
    'Neo4jDialogueContextAdapter',
    'warm_up_context',
]
