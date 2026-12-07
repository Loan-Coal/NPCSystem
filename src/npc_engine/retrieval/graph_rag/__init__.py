"""
Package: graph_rag
Layer: retrieval
Purpose: Graph-augmented retrieval: RAG pipeline, subgraph assembly, memory temporal annotation.
Public surface: graph_rag_retrieve, assemble_tier_a_context, annotate_memory_ages.
Does NOT: access Neo4j directly or call LLMs.
"""

from __future__ import annotations

from .graph_rag import graph_rag_retrieve
from .subgraph_retriever import assemble_tier_a_context
from .memory_temporal import annotate_memory_ages

__all__ = [
    'graph_rag_retrieve',
    'assemble_tier_a_context',
    'annotate_memory_ages',
]
