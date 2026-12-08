"""
Package: capture
Layer: tooling (llm_lab)
Purpose: Record the exact requests the engine sends its LLM, so models can be compared without the game stack.
Public surface: Capture, CapturedCall, CaptureError, read_capture
"""

from __future__ import annotations

from llm_lab.capture.capture_file import Capture, CapturedCall, CaptureError, read_capture

__all__ = ["Capture", "CaptureError", "CapturedCall", "read_capture"]
