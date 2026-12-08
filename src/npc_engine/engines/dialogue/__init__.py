"""
dialogue package - Dialogue pipeline orchestration components.
Layer: engines
Purpose: LLM dialogue pipeline — context assembly, prompt build, generation,
         response parsing, action resolution, and bounded relation mutation.
Public surface: (list re-exports here)

Does NOT: expose HTTP route handlers directly.

"""

from __future__ import annotations
