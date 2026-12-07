"""
Module: test_review_pdf
Layer: tests
Purpose: The review document escapes LaTeX and keeps every verdict out of the blind part.
Dependencies: llm_lab.review_pdf, llm_lab.review_items
Used by: pytest
"""

from __future__ import annotations

from llm_lab.review_items import ReviewItem, Vote
from llm_lab.review_pdf import APPENDIX_MARK, escape_latex, render_document


def _item() -> ReviewItem:
    return ReviewItem(
        key="case_neg_secretid:commits_judge:2#r0",
        case_id="case_neg_secretid",
        npc_name="Aldric",
        player_message="50% off & more?",
        reply="It costs $5_000.",
        rule="Answer YES only if he commits.",
        facts={"Knows": ["War #1 began"]},
        prior_label=True,
        prior_labeller="claude-opus-5",
        prior_note="PRIORNOTE",
        panel_verdict=False,
        votes=(Vote(judge="mixtral:8x7b", verdict=False, reason="JUDGEREASON"),),
    )


def test_special_characters_are_escaped() -> None:
    assert escape_latex(r"a_b & 5% $x #1 {y} ~ ^ \z") == (
        r"a\_b \& 5\% \$x \#1 \{y\} \textasciitilde{} \textasciicircum{} \textbackslash{}z"
    )


def test_blind_part_has_the_example_but_no_verdict_or_case_id() -> None:
    blind, appendix = render_document([_item()]).split(APPENDIX_MARK)
    assert r"50\% off \& more?" in blind
    assert r"War \#1 began" in blind
    for hidden in ("PRIORNOTE", "JUDGEREASON", "claude", "mixtral", "secretid"):
        assert hidden not in blind
    assert "PRIORNOTE" in appendix
    assert "JUDGEREASON" in appendix
