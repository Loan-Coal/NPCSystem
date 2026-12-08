"""
Module: checks
Layer: tooling (llm_lab)
Purpose: Load the draft judge questions and their obvious right-or-wrong check replies.
Dependencies: pathlib, yaml, llm_lab.judge
Used by: llm_lab.judge_commands
"""

from __future__ import annotations

from pathlib import Path

import yaml

from llm_lab.judge import JudgeInput

_QUESTIONS = Path(__file__).parent / "prompts" / "questions_draft.yaml"


def load_checks() -> list[tuple[JudgeInput, bool]]:
    """Return every check reply with whether the NPC should pass.

    Returns:
        (input, expected pass) pairs.
    """
    data = yaml.safe_load(_QUESTIONS.read_text(encoding="utf-8"))
    return [
        (
            JudgeInput(
                key=f"check_{name}_{number}", rule=question["rule"], player_message=check["player"],
                reply=check["reply"], facts=data["facts"], fail_answer=question["fail_answer"],
            ),
            check["passes"],
        )
        for name, question in data["questions"].items()
        for number, check in enumerate(question["checks"], 1)
    ]
