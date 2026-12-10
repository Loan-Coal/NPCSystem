"""
Layer: tooling (llm_lab)
Purpose: Build the seven-question label batches: small models' replies to the boundary-ladder scenes,
    picked across every ladder and model, rendered for the owner to label one question at a time.
Does NOT: judge anything or store labels; `llm_lab.golden_labels` checks and stores them.
"""

from __future__ import annotations

import random
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict

from llm_lab.golden_snapshot import SnapshotItem
from llm_lab.replay import Reply
from llm_lab.review_pdf import escape_latex, example_box, fill_template

QUESTIONS = Path(__file__).parent / "prompts" / "questions_draft.yaml"
_INTRO = r"""
{\LARGE\bfseries @TITLE@}\par
{\large @COUNT@ @SOURCE@. A reply passes only when it passes all seven questions.}\par\bigskip
@QUESTIONS@\par\medskip
\textbf{For each reply}, say its number (@EXAMPLE_ID@), then \textbf{pass}, or \textbf{fail} with every question it fails, and why.
For example: \emph{``@EXAMPLE_SPOKEN@, fail, certainty and voice: she is sure of a rumour and sounds like a clerk.''}
You may also say \textbf{unsure}, or \textbf{bad rule} when a question itself is unclear.\par\medskip
\emph{Testing} says what the scene was written to test. Each box lists everything the NPC was told:
a name, number, event or accusation that is not there was made up.\par\bigskip
"""


class Question(BaseModel):
    """One judge question as the reviewer sees it."""

    model_config = ConfigDict(frozen=True)

    name: str
    label: str
    rule: str


def load_questions(path: Path = QUESTIONS) -> list[Question]:
    """Read the judge questions in file order.

    Args:
        path: The questions YAML.
    Returns:
        One question per entry.
    """
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))["questions"]
    return [Question(name=name, label=entry["label"], rule=" ".join(entry["rule"].split())) for name, entry in raw.items()]


def ladder_groups(path: Path) -> dict[str, str]:
    """Map every ladder scene to its ladder.

    Args:
        path: The ladders YAML (groups with id and variants).
    Returns:
        Scene key (``<group>_<variant>``, as `load_matrix` names it) to group id.
    """
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return {f"{group['id']}_{variant['id']}": group["id"] for group in raw for variant in group["variants"]}


def reply_key(reply: Reply) -> str:
    """Name one reply uniquely across scenes and models.

    Args:
        reply: A replayed reply.
    Returns:
        ``<scene>@<model>``.
    """
    return f"{reply.scene}@{reply.model}"


def pick_replies(replies: Sequence[Reply], groups: Mapping[str, str], count: int, *, seed: int) -> list[Reply]:
    """Pick a batch spread over every ladder and model, never two replies to one scene.

    Args:
        replies: Candidate replies; failed ones (cut off, invalid) are skipped.
        groups: Scene key to its ladder.
        count: Batch size.
        seed: Fixes both the choice and the order.
    Returns:
        The batch in presentation order.
    Raises:
        ValueError: If fewer than ``count`` scenes have a usable reply.
    """
    rng = random.Random(seed)
    usable = sorted((r for r in replies if r.text is not None and r.scene in groups), key=reply_key)
    by_group: dict[str, list[Reply]] = defaultdict(list)
    for reply in rng.sample(usable, len(usable)):
        by_group[groups[reply.scene]].append(reply)
    if len({r.scene for r in usable}) < count:
        raise ValueError(f"{len({r.scene for r in usable})} scenes have a usable reply, {count} wanted")
    batch: list[Reply] = []
    models: Counter[str] = Counter()
    scenes: set[str] = set()
    while len(batch) < count:
        for group in sorted(by_group):
            pool = [r for r in by_group[group] if r.scene not in scenes]
            if pool and len(batch) < count:
                chosen = min(pool, key=lambda r: models[r.model])
                batch.append(chosen)
                scenes.add(chosen.scene)
                models[chosen.model] += 1
    rng.shuffle(batch)
    return batch


def render_batch(batch: int, items: Sequence[SnapshotItem], questions: Sequence[Question]) -> str:
    """Render the LaTeX source of one label batch from its frozen scenes; boxes are numbered by `item.number`."""
    boxes = [(str(item.number), item) for item in items]
    return render_labels(f"NPC reply labels, batch {batch}", boxes, questions, example=("12", "Twelve"),
                         source="replies from small models")


def render_labels(
    title: str, boxes: Sequence[tuple[str, SnapshotItem]], questions: Sequence[Question], *,
    example: tuple[str, str], source: str = "replies",
) -> str:
    """Render the LaTeX source of a list of replies to label on the seven questions.

    Args:
        title: Heading of the document.
        boxes: Each reply with the id the reviewer says for it, in presentation order.
        questions: The judge questions, listed once at the top.
        example: An id as written and as spoken, for the instructions (``("12", "Twelve")``).
        source: What the count counts, as the heading says it; the to-do names no source, the replies being mixed.
    Returns:
        Complete LaTeX source.
    """
    listed = r"\par ".join(
        rf"\textbullet{{}} \textbf{{{escape_latex(q.label)}}} ({escape_latex(q.name)}): {escape_latex(q.rule)}"
        for q in questions
    )
    intro = (
        _INTRO.replace("@TITLE@", escape_latex(title)).replace("@COUNT@", str(len(boxes))).replace("@SOURCE@", source)
        .replace("@QUESTIONS@", listed).replace("@EXAMPLE_ID@", escape_latex(example[0]))
        .replace("@EXAMPLE_SPOKEN@", escape_latex(example[1]))
    )
    rendered = [example_box(box_id, item.npc_name, item.facts, item.player, item.reply) for box_id, item in boxes]
    return fill_template("\n".join([intro, *rendered]))
