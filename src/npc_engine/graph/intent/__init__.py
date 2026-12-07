"""
Package: graph.intent
Layer: graph
Purpose: Intent queue and interaction reads/writes.
Public surface: submodules — intent_queries,intent_queue_reader,intent_queue_writer.
Does NOT: orchestrate engine workflows or call LLMs.
"""

from __future__ import annotations
