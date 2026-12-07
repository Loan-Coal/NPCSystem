"""
Package: chapter
Layer: engines
Purpose: Chapter detection and LLM-based narrative labeling engine.
Does NOT: expose HTTP routes or manage tick scheduling.
Public surface: ChapterEngine
"""

from __future__ import annotations

from npc_engine.engines.chapter.chapter_engine import ChapterEngine

__all__ = ["ChapterEngine"]
