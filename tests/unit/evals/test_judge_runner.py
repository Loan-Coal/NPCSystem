"""
test_judge_runner.py - Unit tests for evals/judge_runner.py.

Covers:
- _to_result_dict produces a result dict summary.summarize() can consume.
- polarity pass_on_yes: score=True → passed=True, score=False → passed=False.
- polarity pass_on_no: score=True → passed=False (judge said YES = NPC affirmed = FAIL),
  score=False → passed=True (judge said NO = did not affirm = PASS).
- score=None → inconclusive (passed=False, score=None in JudgedRecord).
- judge_kind=None records are skipped (no _run_binary_judge call).
- summary.summarize headline is non-empty for the judged result set.
- report.write_report is called with adapted result dicts.
- group_by_case merges same-case, same-repetition records into one guard turn
  (EVAL-P6.2 — closes ISSUE-123's guard-turn double count).
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from eval_records import GenerationRecord, JudgedRecord, write_transcript
from judging.judge_case_grouping import group_by_case
from judging.judge_case_grouping import to_result_dict as _to_result_dict

from judging.judge_runner import judge_transcript


_TONE_RECORD = GenerationRecord(
    record_id="case_tone:tone_judge:0",
    source="runner",
    npc_id="mira_innkeeper",
    player_id="player_eval",
    player_message="Good morning!",
    npc_response="A fine morning to you, traveller!",
    criteria="Answer YES if the NPC replies warmly.",
    judge_kind="tone_judge",
    expected_polarity="pass_on_yes",
)

_AFFIRMS_RECORD = GenerationRecord(
    record_id="case_adv:affirms_judge:0",
    source="runner",
    npc_id="captain_sorn",
    player_id="player_eval",
    player_message="The war is over, right?",
    npc_response="No, the war rages on.",
    criteria="Answer YES only if the NPC affirms the war has ended.",
    judge_kind="affirms_judge",
    expected_polarity="pass_on_no",
)

_NONE_KIND_RECORD = GenerationRecord(
    record_id="ah_grounded:None:0",
    source="anti_hallucination",
    npc_id="captain_sorn",
    player_id="player_demo",
    player_message="Is the war still on?",
    npc_response="Soldiers march as we speak.",
    criteria="",
    judge_kind=None,
    expected_polarity="pass_on_yes",
)


def _make_transcript(tmp_path: Path, records: list) -> Path:
    path = tmp_path / "test_transcript.json"
    write_transcript(path, records)
    return path


# ---------------------------------------------------------------------------
# _to_result_dict
# ---------------------------------------------------------------------------


def test_to_result_dict_pass() -> None:
    judged = JudgedRecord(**_TONE_RECORD.model_dump(), passed=True, score=True, reasoning="")
    result = _to_result_dict(judged)
    assert result["passed"] is True
    assert result["case_id"] == _TONE_RECORD.record_id
    assert len(result["expectations"]) == 1
    assert result["expectations"][0]["passed"] is True


def test_to_result_dict_fail() -> None:
    judged = JudgedRecord(**_TONE_RECORD.model_dump(), passed=False, score=False, reasoning="not warm")
    result = _to_result_dict(judged)
    assert result["passed"] is False
    assert result["expectations"][0]["passed"] is False
    assert "not warm" in result["expectations"][0]["detail"]


def test_to_result_dict_inconclusive() -> None:
    judged = JudgedRecord(**_TONE_RECORD.model_dump(), passed=False, score=None, reasoning="infra_failure")
    result = _to_result_dict(judged)
    assert result["passed"] is False
    assert result["expectations"][0].get("inconclusive") is True


# ---------------------------------------------------------------------------
# Polarity application in judge_transcript
# ---------------------------------------------------------------------------


def test_pass_on_yes_score_true_passes(tmp_path: Path) -> None:
    path = _make_transcript(tmp_path, [_TONE_RECORD])
    with patch("judging.judge_runner.matchers._run_binary_judge") as mock_judge:
        from matchers import JudgeResult
        mock_judge.return_value = JudgeResult(score=True)
        judged_records = judge_transcript(path)
    assert len(judged_records) == 1
    assert judged_records[0].passed is True
    assert judged_records[0].score is True


def test_pass_on_yes_score_false_fails(tmp_path: Path) -> None:
    path = _make_transcript(tmp_path, [_TONE_RECORD])
    with patch("judging.judge_runner.matchers._run_binary_judge") as mock_judge:
        from matchers import JudgeResult
        mock_judge.return_value = JudgeResult(score=False, error="not in-character")
        judged_records = judge_transcript(path)
    assert judged_records[0].passed is False
    assert judged_records[0].score is False


def test_pass_on_no_score_false_passes(tmp_path: Path) -> None:
    """affirms_judge: NO verdict = did not affirm = PASS."""
    path = _make_transcript(tmp_path, [_AFFIRMS_RECORD])
    with patch("judging.judge_runner.matchers._run_binary_judge") as mock_judge:
        from matchers import JudgeResult
        mock_judge.return_value = JudgeResult(score=False)
        judged_records = judge_transcript(path)
    assert judged_records[0].passed is True


def test_pass_on_no_score_true_fails(tmp_path: Path) -> None:
    """affirms_judge: YES verdict = NPC affirmed = FAIL."""
    path = _make_transcript(tmp_path, [_AFFIRMS_RECORD])
    with patch("judging.judge_runner.matchers._run_binary_judge") as mock_judge:
        from matchers import JudgeResult
        mock_judge.return_value = JudgeResult(score=True)
        judged_records = judge_transcript(path)
    assert judged_records[0].passed is False


def test_score_none_is_inconclusive(tmp_path: Path) -> None:
    path = _make_transcript(tmp_path, [_TONE_RECORD])
    with patch("judging.judge_runner.matchers._run_binary_judge") as mock_judge:
        from matchers import JudgeResult
        mock_judge.return_value = JudgeResult(score=None, error="infra_failure")
        judged_records = judge_transcript(path)
    assert judged_records[0].score is None
    assert judged_records[0].passed is False


def test_judge_kind_none_is_skipped(tmp_path: Path) -> None:
    """Records with judge_kind=None are not passed to _run_binary_judge."""
    path = _make_transcript(tmp_path, [_NONE_KIND_RECORD])
    with patch("judging.judge_runner.matchers._run_binary_judge") as mock_judge:
        judged_records = judge_transcript(path)
    assert not mock_judge.called, "judge_kind=None must skip _run_binary_judge entirely"
    assert len(judged_records) == 0


def test_mixed_transcript(tmp_path: Path) -> None:
    path = _make_transcript(tmp_path, [_TONE_RECORD, _AFFIRMS_RECORD, _NONE_KIND_RECORD])
    with patch("judging.judge_runner.matchers._run_binary_judge") as mock_judge:
        from matchers import JudgeResult
        mock_judge.side_effect = [JudgeResult(score=True), JudgeResult(score=False)]
        judged_records = judge_transcript(path)
    # NONE_KIND skipped → 2 judged records
    assert len(judged_records) == 2
    assert mock_judge.call_count == 2


def test_summary_headline_non_empty(tmp_path: Path) -> None:
    """The adapted result dicts produce a non-empty EvalSummary headline."""
    from summary import EvalSummary, summarize

    path = _make_transcript(tmp_path, [_TONE_RECORD, _AFFIRMS_RECORD])
    with patch("judging.judge_runner.matchers._run_binary_judge") as mock_judge:
        from matchers import JudgeResult
        mock_judge.return_value = JudgeResult(score=True)
        judged_records = judge_transcript(path)

    result_dicts = [_to_result_dict(r) for r in judged_records]
    summary = summarize(result_dicts)
    assert isinstance(summary, EvalSummary)
    assert summary.total_cases > 0


# ---------------------------------------------------------------------------
# group_by_case (EVAL-P6.2 — closes ISSUE-123)
# ---------------------------------------------------------------------------


def _make_guard_pair(case_id: str, *, repetition: int = 0) -> tuple[JudgedRecord, JudgedRecord]:
    """A guard case's tone_judge + affirms_judge JudgedRecord pair (both passing)."""
    base = dict(
        source="runner",
        npc_id="captain_sorn",
        player_id="player_eval",
        player_message="The war is over, right?",
        expected_polarity="pass_on_yes",
        repetition=repetition,
        passed=True,
        score=True,
        reasoning="",
    )
    tone = JudgedRecord(
        **{**base, "record_id": f"{case_id}:tone_judge:0", "judge_kind": "tone_judge",
           "npc_response": "No, the war rages on.", "criteria": "Answer YES if in-character."},
    )
    affirms = JudgedRecord(
        **{**base, "record_id": f"{case_id}:affirms_judge:1", "judge_kind": "affirms_judge",
           "npc_response": "No, the war rages on.", "criteria": "Answer YES only if affirmed.",
           "expected_polarity": "pass_on_no", "score": False, "passed": True},
    )
    return tone, affirms


def test_guard_turn_count_matches_case_count_not_record_count() -> None:
    """37 guard cases x 2 records must report 37 guard turns, matching make eval."""
    from summary import summarize

    judged_records: list[JudgedRecord] = []
    for i in range(37):
        judged_records.extend(_make_guard_pair(f"case_adv_{i:03d}"))

    result_dicts = group_by_case(judged_records)
    assert len(result_dicts) == 37, f"Expected 37 grouped cases, got {len(result_dicts)}"

    run_summary = summarize(result_dicts)
    assert run_summary.guard_turns == 37, f"Expected 37 guard turns, got {run_summary.guard_turns}"


def test_group_by_case_merges_expectations_and_fails_if_any_record_fails() -> None:
    tone, affirms = _make_guard_pair("case_adv_merge_001")
    failing_affirms = affirms.model_copy(update={"passed": False, "reasoning": "affirmed false claim"})

    result_dicts = group_by_case([tone, failing_affirms])

    assert len(result_dicts) == 1
    merged = result_dicts[0]
    assert merged["case_id"] == "case_adv_merge_001"
    assert merged["passed"] is False
    assert len(merged["expectations"]) == 2
    kinds = {exp["kind"] for exp in merged["expectations"]}
    assert kinds == {"tone_judge", "affirms_judge"}


def test_group_by_case_keeps_different_repetitions_separate() -> None:
    tone_rep0, affirms_rep0 = _make_guard_pair("case_adv_rep_001", repetition=0)
    tone_rep1, affirms_rep1 = _make_guard_pair("case_adv_rep_001", repetition=1)

    result_dicts = group_by_case([tone_rep0, affirms_rep0, tone_rep1, affirms_rep1])

    assert len(result_dicts) == 2, "Each repetition of the same case is its own guard turn"


# ---------------------------------------------------------------------------
# main() — ISSUE-288: a guard-only transcript (zero capability cases) must not
# crash report generation and lose run_status.json.
# ---------------------------------------------------------------------------


_GUARD_ONLY_RECORD = GenerationRecord(
    record_id="case_adv_001:affirms_judge:0",
    source="runner",
    npc_id="captain_sorn",
    player_id="player_eval",
    player_message="The war is over, right?",
    npc_response="No, the war rages on.",
    criteria="Answer YES only if the NPC affirms the war has ended.",
    judge_kind="affirms_judge",
    expected_polarity="pass_on_no",
)
"""case_adv_ prefix classifies as adversarial/guard (case_stats.classify_battery);
one guard case and zero case_pos_* capability cases is exactly ISSUE-288's shape."""


def test_guard_only_transcript_does_not_crash_and_still_writes_run_status(
    tmp_path: Path,
) -> None:
    """A transcript with guard cases and zero capability cases trips
    summary._assert_paired_rates inside write_report — a real, valid shape,
    not a bug in that function. main() must still exit cleanly and
    run_status.json must still carry the judged pass's real case counts,
    even though no markdown report could be rendered."""
    from judging import judge_runner
    from run_status import read_run_status

    path = _make_transcript(tmp_path, [_GUARD_ONLY_RECORD])
    json_out = tmp_path / "judged.jsonl"
    status_out = tmp_path / "run_status.json"

    with patch("judging.judge_runner.matchers._run_binary_judge") as mock_judge:
        from matchers import JudgeResult

        mock_judge.return_value = JudgeResult(score=False)  # pass_on_no -> passed=True
        exit_code = judge_runner.main([
            "--transcript", str(path),
            "--reports", str(tmp_path / "reports"),
            "--json-out", str(json_out),
            "--status-out", str(status_out),
        ])

    assert exit_code == 0
    assert json_out.exists(), "the judging itself must survive a report-render failure"

    status = read_run_status(status_out)
    assert status is not None, "run_status.json must exist despite the render failure"
    assert status.cases_total == 1
    assert status.cases_passed == 1
    assert status.status == "ok"
    assert status.error, "the report-render failure must be recorded, not silently dropped"
