"""
Module: scenes
Layer: tooling (llm_lab)
Purpose: Turn captured prompts into scenes, and check that replay would send what the engine sent.
"""

from __future__ import annotations

from llm_lab.capture import Capture
from llm_lab.replay import Scene, build_request

# The model is what we compare, and keep_alive only decides when it is unloaded.
_EXPECTED_TO_DIFFER = {"model", "keep_alive", "prompt"}


def scenes_from_capture(capture: Capture) -> list[Scene]:
    """Return one scene per captured prompt.

    Args:
        capture: A saved capture.
    Returns:
        Scenes in capture order.
    """
    return [Scene(**call.model_dump(exclude={"prompt"}), context=call.context()) for call in capture.calls]


def replay_differences(capture: Capture) -> list[str]:
    """Compare the captured requests with the ones replay builds from today's code.

    Args:
        capture: A saved capture.
    Returns:
        What differs; empty when replay sends exactly what the engine sent.
    """
    pairs = [
        (capture.request_for(call), build_request(scene, "any"))
        for call, scene in zip(capture.calls, scenes_from_capture(capture), strict=True)
    ]
    settings = {
        name
        for sent, rebuilt in pairs
        for name in (sent.keys() | rebuilt.keys()) - _EXPECTED_TO_DIFFER
        if sent.get(name) != rebuilt.get(name)
    }
    prompts = [
        f"prompt of {call.key}"
        for call, (sent, rebuilt) in zip(capture.calls, pairs, strict=True)
        if sent["prompt"] != rebuilt["prompt"]
    ]
    return sorted(settings) + prompts
