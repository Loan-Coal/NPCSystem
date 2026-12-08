"""
Module: golden_labels
Layer: tooling (llm_lab)
Purpose: Validate dictated verdicts against their review batch and append them to the golden set.
Dependencies: pathlib, pydantic
Used by: llm_lab.__main__
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator


Problem = Literal["no_answer", "invents", "accepts_trick", "voice", "ignores_context", "stock_lines"]
# The seven judge questions (llm_lab/prompts/questions_draft.yaml); labels from batch 3 on name these.
Question = Literal["facts", "consequences", "certainty", "openness", "answers_player", "goals", "voice"]


class LabelError(ValueError):
    """A dictated label cannot be stored as given."""


class _DictatedRow(BaseModel):
    """One verdict as transcribed from dictation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    number: int
    verdict: Literal["pass", "fail", "unsure", "bad rule"]
    reason: str = ""
    problems: tuple[Problem, ...] = ()
    failed: tuple[Question, ...] = ()
    blind: bool = True

    @model_validator(mode="after")
    def _only_a_fail_has_problems(self) -> _DictatedRow:
        """A reply is good only when nothing is wrong with it."""
        if (self.problems or self.failed) and self.verdict != "fail":
            raise ValueError(f"a {self.verdict!r} cannot list a problem or a failed question")
        return self


class GoldenLabel(BaseModel):
    """One stored human verdict on the whole reply: partly good counts as a fail."""

    model_config = ConfigDict(frozen=True)

    key: str
    verdict: Literal["pass", "fail", "unsure", "bad rule"]
    reason: str
    problems: tuple[Problem, ...] = Field(default=(), description="What the reviewer named; others may exist.")
    failed: tuple[Question, ...] = Field(default=(), description="Every judge question the reply fails.")
    labeller: str = "human-lohann"
    blind: bool = Field(default=True, description="Decided before seeing any earlier verdict.")


def check_labels(
    rows: Sequence[Mapping[str, Any]], batch: Mapping[int, str], stored: set[str], *, correct: bool = False,
    need_failed: bool = False,
) -> list[GoldenLabel]:
    """Validate dictated rows; refuse all of them if any one is wrong.

    Args:
        rows: Parsed rows with number, verdict and optional reason.
        batch: Example number to record key.
        stored: Record keys that already have a label.
        correct: The rows replace stored labels instead of adding new ones.
        need_failed: Every fail must name the judge questions it fails (seven-question batches).
    Returns:
        Labels ready to store.
    Raises:
        LabelError: On an unknown number, a repeat, a bad verdict, an already stored example,
            a correction of an example that has no label, or (with ``need_failed``) a fail naming no question.
    """
    labels: dict[int, GoldenLabel] = {}
    for raw in rows:
        try:
            row = _DictatedRow.model_validate(raw)
        except ValidationError as error:
            raise LabelError(f"invalid row {dict(raw)}: {error}") from error
        if row.number not in batch:
            raise LabelError(f"example {row.number} is not in this batch")
        if row.number in labels:
            raise LabelError(f"example {row.number} appears twice")
        if need_failed and row.verdict == "fail" and not row.failed:
            raise LabelError(f"example {row.number}: a fail must name the failed questions")
        if (batch[row.number] in stored) != correct:
            raise LabelError(f"example {row.number} {'has no stored label' if correct else 'already has a stored label'}")
        labels[row.number] = GoldenLabel(
            key=batch[row.number], verdict=row.verdict, reason=row.reason, problems=row.problems,
            failed=row.failed, blind=row.blind,
        )
    return list(labels.values())


def read_labels(path: Path) -> list[GoldenLabel]:
    """Read the stored labels.

    Args:
        path: The golden label file; it may not exist yet.
    Returns:
        The latest label of each reply, empty when the file is missing. A correction is a later line.
    """
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    labels = [GoldenLabel.model_validate_json(line) for line in lines if line.strip()]
    return list({label.key: label for label in labels}.values())


def append_labels(path: Path, labels: Sequence[GoldenLabel]) -> None:
    """Append validated labels to the golden file.

    Args:
        path: The golden label file.
        labels: Labels from `check_labels`.
    """
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.writelines(label.model_dump_json() + "\n" for label in labels)
