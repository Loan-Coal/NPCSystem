"""
Module: test_report
Layer: tests
Purpose: The page counts failures as results, shows the spread, and never claims quality nobody measured.
"""

from __future__ import annotations

from typing import Any

from llm_lab.compare.report import Incomplete, render_report
from llm_lab.compare.report import summarise as summarise_for
from llm_lab.compare.run import Load
from llm_lab.replay import Reply

_GB = 1_000_000_000
_NPCS = {"a": "berta", "b": "berta"}


def summarise(replies: list[Reply], loads: list[Load]) -> Any:
    return summarise_for(replies, loads, _NPCS)


def _reply(scene: str, repetition: int = 0, **changes: Any) -> Reply:
    values = {
        "scene": scene, "model": "m", "digest": "d", "request_sha": "s", "text": "Aye. Come in.", "problem": None,
        "prompt_tokens": 7000, "seconds": 3.0, "repetition": repetition, "output_tokens": 50, "load_seconds": 0.0,
    }
    return Reply.model_validate({**values, **changes})


def _load(repetition: int = 0, gpu: int = 3 * _GB, total: int = 3 * _GB) -> Load:
    return Load(model="m", digest="d", repetition=repetition, context=12288, gpu_bytes=gpu, total_bytes=total)


def test_a_cut_off_reply_counts_against_the_model() -> None:
    row = summarise([_reply("a"), _reply("b", text=None, problem="cut_off")], [_load()])
    assert (row.asked, row.usable, row.cut_off, row.invalid) == (2, 1, 1, 0)


def test_a_model_with_unanswered_scenes_gets_no_scores() -> None:
    replies = [_reply("a"), _reply("b", text=None, problem="http_error")]
    result = summarise(replies, [_load()])
    assert result == Incomplete(answered=1, wanted=2)
    page = render_report({"m": result}, source="x", differences=None)
    assert "| m | incomplete: 1 of 2 answered |" in page
    assert "1/1" not in page


def test_the_spread_is_the_worst_and_best_run() -> None:
    replies = [_reply("a", 0), _reply("b", 0), _reply("a", 1), _reply("b", 1, text=None, problem="invalid")]
    row = summarise(replies, [_load(0), _load(1)])
    assert (row.worst_run, row.best_run) == (0.5, 1.0)


def test_loading_time_is_left_out_of_the_speed() -> None:
    assert summarise([_reply("a", seconds=23.0, load_seconds=20.0)], [_load()]).median_seconds == 3.0


def test_replies_over_three_sentences_are_counted() -> None:
    long = "One. Two! Three? Four."
    assert summarise([_reply("a"), _reply("b", text=long)], [_load()]).too_long == 1


def test_the_highest_memory_of_any_run_counts_including_the_part_on_the_cpu() -> None:
    assert summarise([_reply("a")], [_load(0), _load(1, gpu=3 * _GB, total=5 * _GB)]).memory_gb == 5.0


def test_the_most_repeated_phrase_is_counted_within_one_run() -> None:
    said = "In these uncertain times, no."
    once = [_reply("a", 0, text=said), _reply("a", 1, text=said), _reply("b", 0, text="Hello.")]
    assert summarise(once, [_load()]).most_repeated == "none"
    twice = [_reply("a", text=said), _reply("b", text=said)]
    assert "in 2 of 2 replies by berta" in summarise(twice, [_load()]).most_repeated


def test_a_model_that_kept_thinking_is_called_out() -> None:
    page = render_report({"m": summarise([_reply("a", thought=True)], [_load()])}, source="x", differences=None)
    assert "Thinking was not switched off" in page


def test_the_page_says_that_quality_is_not_scored() -> None:
    page = render_report({"m": summarise([_reply("a")], [_load()])}, source="eval run", differences=None)
    assert "Reply quality is not scored" in page
    assert "| m |" in page


def test_the_page_says_whether_replay_was_checked_against_the_engine() -> None:
    rows = {"m": summarise([_reply("a")], [_load()])}
    assert "not checked" in render_report(rows, source="x", differences=None)
    assert "matches the engine" in render_report(rows, source="x", differences=[])
    stale = render_report(rows, source="x", differences=["system"])
    assert "STALE" in stale and "system" in stale
