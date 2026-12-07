"""
Module: test_review_items
Layer: tests
Purpose: The blind review batch has the agreed mix, no repeats, and a stable order.
Dependencies: llm_lab.review_items
Used by: pytest
"""

from __future__ import annotations

from collections import Counter

import pytest

from llm_lab.review_items import ReviewItem, Vote, select_batch, stratum_of

_MIX = {"disagree": 4, "both_pass": 2, "both_fail": 2}


def _item(case: int, rep: int, *, label: bool, panel: bool, reply: str | None = None) -> ReviewItem:
    return ReviewItem(
        key=f"case_{case}:commits_judge:2#r{rep}",
        case_id=f"case_{case}",
        npc_name="Aldric",
        player_message="Hello?",
        reply=reply if reply is not None else f"reply {case} {rep} {label} {panel}",
        rule="Answer YES only if he commits.",
        facts={},
        prior_label=label,
        prior_labeller="claude-opus-5",
        prior_note="",
        panel_verdict=panel,
        votes=(Vote(judge="mixtral:8x7b", verdict=panel, reason="because"),),
    )


def _pool() -> list[ReviewItem]:
    rows = [_item(c, r, label=True, panel=False) for c in range(6) for r in range(3)]
    rows += [_item(c, 0, label=True, panel=True) for c in range(6, 9)]
    return rows + [_item(c, 0, label=False, panel=False) for c in range(9, 12)]


def test_batch_has_the_requested_mix_and_no_repeats() -> None:
    batch = select_batch(_pool(), _MIX, seed=1)
    assert Counter(stratum_of(item) for item in batch) == _MIX
    assert len({item.reply for item in batch}) == 8


def test_batch_spreads_over_cases_before_repeating_one() -> None:
    batch = select_batch(_pool(), _MIX, seed=1)
    assert len({item.case_id for item in batch}) == 8


def test_batch_does_not_depend_on_input_order() -> None:
    forward = select_batch(_pool(), _MIX, seed=1)
    backward = select_batch(list(reversed(_pool())), _MIX, seed=1)
    assert [i.key for i in forward] == [i.key for i in backward]


def test_order_does_not_reveal_the_stratum() -> None:
    strata = [stratum_of(item) for item in select_batch(_pool(), _MIX, seed=1)]
    assert strata != sorted(strata)
    assert strata != sorted(strata, reverse=True)


def test_a_reply_with_a_crashed_judge_is_not_used() -> None:
    crashed = _item(1, 0, label=True, panel=False).model_copy(
        update={"votes": (Vote(judge="mixtral:8x7b", verdict=None, reason="infra_failure"),)}
    )
    with pytest.raises(ValueError, match="disagree"):
        select_batch([crashed], {"disagree": 1}, seed=1)


def test_identical_replies_are_reviewed_once() -> None:
    pool = [
        _item(c, 0, label=True, panel=False, reply="same").model_copy(update={"rule": f"rule {c}"})
        for c in range(3)
    ]
    with pytest.raises(ValueError, match="disagree"):
        select_batch(pool, {"disagree": 2}, seed=1)
