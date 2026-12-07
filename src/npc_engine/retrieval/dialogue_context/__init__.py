"""
Package: dialogue_context
Layer: retrieval
Purpose: Neo4j-backed dialogue context adapter and startup warm-up.
Public surface: Neo4jDialogueContextAdapter, warm_up_context.
Does NOT: access Neo4j directly or call LLMs.
"""

from __future__ import annotations

from .dialogue_context_adapter import Neo4jDialogueContextAdapter
from .context_warmup import warm_up_context

__all__ = [
    'Neo4jDialogueContextAdapter',
    'warm_up_context',
]
