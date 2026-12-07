"""
Package: tts
Layer: engines
Purpose: Text-to-speech adapters and emotion-to-voice-parameter modulation for NPC synthesis.
Does NOT: perform LLM calls or graph queries.
Public surface: TTSClientProtocol, VoiceParams, PiperAdapter, MockTTSAdapter, modulate
"""

from __future__ import annotations
