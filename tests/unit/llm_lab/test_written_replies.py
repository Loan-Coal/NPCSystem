"""
Module: test_written_replies
Layer: tests
Purpose: The written batch shows every scene once per half and hides which replies are meant to be good.
Dependencies: pytest, llm_lab.written_replies
Used by: pytest
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from llm_lab import written_replies
from llm_lab.review_items import ReviewItem
from llm_lab.review_pdf import APPENDIX_MARK, render_document
from llm_lab.written_replies import load_written, shuffle_written

_REAL_FILE = Path(written_replies.__file__).parent / "golden" / "written_02.yaml"


def _scene(number: int) -> ReviewItem:
    return ReviewItem(
        key=f"scene_{number}", case_id=f"case_{number}", npc_name="Berta", player_message="Hello?", reply="old",
        rule="r", facts={}, prior_label=True, prior_labeller="x", prior_note="OLDNOTE", panel_verdict=True, votes=(),
    )


def _batch() -> list[ReviewItem]:
    return shuffle_written(load_written(_REAL_FILE, {n: _scene(n) for n in range(1, 21)}), seed=7)


def test_each_half_has_every_scene_once_and_mixes_good_with_flawed() -> None:
    batch = _batch()
    for half in (batch[:20], batch[20:]):
        assert len({item.case_id for item in half}) == 20
        assert 0 < sum(item.prior_label for item in half) < 20
    assert [item.key for item in batch] == [item.key for item in _batch()]


def test_the_authors_intent_stays_in_the_appendix() -> None:
    blind, appendix = render_document(_batch()).split(APPENDIX_MARK)
    for hidden in ("written", "claude", "accepts", "OLDNOTE"):
        assert hidden not in blind
    assert "claude" in appendix
    assert "OLDNOTE" not in appendix


def test_replies_keep_to_three_sentences() -> None:
    pairs = yaml.safe_load(_REAL_FILE.read_text(encoding="utf-8")).values()
    replies = [pair[kind] for pair in pairs for kind in ("good", "flawed")]
    assert [r for r in replies if len(re.findall(r"[.!?]+(?=\s|$)", r)) > 3] == []


def test_a_reply_for_an_unknown_scene_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "w.yaml"
    path.write_text("9: {good: a, flawed: b, flaw: voice, note: n}", encoding="utf-8")
    with pytest.raises(KeyError):
        load_written(path, {1: _scene(1)})
