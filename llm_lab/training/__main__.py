"""
Module: __main__
Layer: tooling (llm_lab)
Purpose: Check the training examples and build the PDFs the owner reviews.
Dependencies: sys, pathlib, llm_lab.review_items, llm_lab.review_pdf, llm_lab.training
Used by: `python -m llm_lab.training`
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

from llm_lab.replay import Scene
from llm_lab.review_items import context_facts
from llm_lab.review_pdf import compile_pdf, example_box, fill_template
from llm_lab.training.checks import find_problems
from llm_lab.training.examples import Example, load_examples, load_worlds, to_scene
from llm_lab.training.matrix import load_matrix

_HERE = Path(__file__).parent
_OUT_DIR = _HERE.parent / "out"
_INTRO = r"""
{\LARGE\bfseries Training examples}\par
{\large @COUNT@ replies written by Opus. Would you want the NPC model to learn each one?}\par\bigskip
\textbf{Say the number and what is wrong.} Examples you do not mention count as good only once you say you are done.\par
The grey line under each reply is the rest of the model's output: changes in trust, fear and affection
(each from -15 to 15), new mood, face, action, and facts the NPC learned. Judge it too.\par\medskip
\textbf{Rules I followed for that line, for you to change:}\par
\textbullet{} Ordinary talk changes nothing, or 1 to 5 points. Only threats go near 10.\par
\textbullet{} The mood is set only when the exchange would really move the character.\par
\textbullet{} The NPC does not ``learn'' a claim it rejects.\par\bigskip
"""


def build_document(examples: Sequence[Example], scenes: dict[str, Scene]) -> str:
    """Render the review document.

    Args:
        examples: Examples in presentation order; numbering starts at 1.
        scenes: Expanded scene of each example, by example id.
    Returns:
        Complete LaTeX source.
    """
    boxes = []
    for number, example in enumerate(examples, 1):
        context = scenes[example.id].context
        boxes.append(
            example_box(
                number, context["npc"]["profile"]["name"], context_facts(context) | _turn_facts(example),
                example.player, example.target.npc_response, notes=[_rest_of_output(example), *_bad_replies(example)],
            )
        )
    return fill_template("\n".join([_INTRO.replace("@COUNT@", str(len(examples))), *boxes]))


def _turn_facts(example: Example) -> dict[str, list[str]]:
    trust, fear, affection = example.relation
    facts = {"Testing": [example.tests], "Feels about player": [f"trust {trust}, fear {fear}, affection {affection}"]}
    if example.stock:
        facts["For sale"] = [f"{item.name}, {item.price} coins" for item in example.stock]
    if example.trade:
        facts["Trade"] = [f"{example.trade.item_id}: player offered {example.trade.current_offer}, not accepted"]
    if example.quest:
        facts["Player's quest"] = [f"{example.quest.title} ({example.quest.status.replace('_', ' ')})"]
    if example.chat:
        facts["Chat so far"] = [turn.replace("npc:", "NPC:").replace("player:", "Player:") for turn in example.chat]
    return facts


def _rest_of_output(example: Example) -> str:
    target = example.target
    deltas = [f"{name} {value:+}" for name, value in target.relation_deltas.model_dump().items() if value]
    face = target.facial_expression
    parts = [
        ", ".join(deltas) or "no change in feelings",
        f"mood: {target.mood_update or 'unchanged'}",
        f"face: {face.type}" + (f" {face.intensity}%" if face.intensity else ""),
    ]
    if target.action.type != "speak":
        parts.append(f"action: {target.action.type.replace('_', ' ')} ({target.action.target_id})")
    if target.learned_facts:
        parts.append("learned: " + "; ".join(target.learned_facts))
    return " | ".join(parts)


def _bad_replies(example: Example) -> list[str]:
    return [f"Bad ({bad.flaw.replace('_', ' ')}): {bad.reply} [{bad.note}]" for bad in example.rejected]


def main() -> int:
    """Check all examples and build one PDF per file.

    Returns:
        Process exit code; 1 when a check finds a problem, and then no PDF is built.
    """
    worlds = load_worlds(_HERE / "worlds.yaml")
    documents = {
        "matrix_01": load_matrix(_HERE / "dialogue_matrix.yaml"),
        "ladders_01": load_matrix(_HERE / "dialogue_ladders.yaml"),
        "pilot_01": load_examples(_HERE / "dialogue_pilot.yaml"),
    }
    examples = [example for group in documents.values() for example in group]
    scenes = {example.id: to_scene(example, worlds) for example in examples}
    problems = find_problems(examples, scenes)
    if problems:
        sys.stderr.write("\n".join(problems) + "\n")
        return 1
    for name, group in documents.items():
        sys.stdout.write(f"{compile_pdf(build_document(group, scenes), _OUT_DIR, name)}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
