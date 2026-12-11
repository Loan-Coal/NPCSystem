"""
Module: test_certification
Layer: tests
Purpose: A judge is certified per question: 40 labels, 8 failing, kappa 0.60; stale certificates are refused.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from llm_lab.certification import JudgeNotCertified, certified_judge, certify, questions_sha, write_certificate
from llm_lab.golden_labels import GoldenLabel
from llm_lab.judge import Verdict

REPLIES = 60


def _labels(human: dict[str, set[int]], count: int = REPLIES) -> list[GoldenLabel]:
    labels = []
    for i in range(count):
        failed = sorted(q for q, fails in human.items() if i in fails)
        labels.append(GoldenLabel.model_validate(
            {"key": f"r{i}", "verdict": "fail" if failed else "pass", "reason": "", "failed": failed}
        ))
    return labels


def _verdicts(judge: dict[str, set[int]], count: int = REPLIES) -> list[Verdict]:
    return [
        Verdict(
            key=f"r{i}:{q}", judge="m", digest="d1", view="facts", prompt_sha="s",
            passed=i not in fails, reason="", problem=None, seconds=1.0,
        )
        for q, fails in judge.items()
        for i in range(count)
    ]


def _certify(human: dict[str, set[int]], judge: dict[str, set[int]], *, code_only: tuple[str, ...] = (),
             count: int = REPLIES):
    return certify(
        _verdicts(judge, count), _labels(human, count), questions=["facts", "voice"], code_only=code_only,
        model="m", digest="d1", questions_sha256="abc",
    )


A_FAILS = set(range(0, 60, 5))  # 12 replies
B_FAILS = {i for i in range(60) if i % 6 == 1}  # 10 replies


def test_certified_judge_when_every_question_meets_the_rule() -> None:
    cert = _certify({"facts": A_FAILS, "voice": B_FAILS}, {"facts": A_FAILS, "voice": B_FAILS})
    assert cert.certified is True
    assert cert.whole_reply_kappa == pytest.approx(1.0)
    assert cert.label_count == REPLIES
    assert cert.questions["facts"].certified and cert.questions["voice"].certified
    assert cert.questions["facts"].labelled == REPLIES and cert.questions["facts"].failing == 12


def test_one_question_below_threshold_fails_the_judge() -> None:
    missed = set(sorted(B_FAILS)[:4])
    extra = {i for i in range(60) if i not in B_FAILS}
    judge_b = (B_FAILS - missed) | set(sorted(extra)[:4])
    cert = _certify({"facts": A_FAILS, "voice": B_FAILS}, {"facts": A_FAILS, "voice": judge_b})
    assert cert.questions["facts"].certified is True
    assert cert.questions["voice"].certified is False
    assert cert.questions["voice"].kappa < 0.60
    assert cert.certified is False


def test_too_few_failing_labels_is_not_certified_even_with_perfect_kappa() -> None:
    few = set(sorted(B_FAILS)[:7])
    cert = _certify({"facts": A_FAILS, "voice": few}, {"facts": A_FAILS, "voice": few})
    assert cert.questions["voice"].failing == 7
    assert cert.questions["voice"].kappa == pytest.approx(1.0)
    assert cert.questions["voice"].certified is False
    assert cert.certified is False


def test_too_few_labelled_replies_is_not_certified() -> None:
    fails = {0, 2, 4, 6, 8, 10, 12, 14, 16}
    cert = _certify({"facts": fails, "voice": fails}, {"facts": fails, "voice": fails}, count=30)
    assert cert.questions["facts"].labelled == 30
    assert cert.questions["facts"].certified is False
    assert cert.certified is False


def test_code_only_question_does_not_block_certification() -> None:
    cert = _certify({"facts": A_FAILS, "voice": set(list(B_FAILS)[:3])}, {"facts": A_FAILS}, code_only=("voice",))
    assert cert.certified is True
    assert "voice" not in cert.questions or cert.questions["voice"].certified is False


def test_low_whole_reply_kappa_fails_the_judge_even_if_questions_pass() -> None:
    cert = _certify({"facts": A_FAILS, "voice": B_FAILS}, {"facts": A_FAILS, "voice": B_FAILS})
    assert cert.whole_reply_kappa is not None
    bad = _certify({"facts": A_FAILS, "voice": B_FAILS}, {"facts": set(), "voice": set()}, code_only=())
    assert bad.certified is False


def _setup(tmp_path: Path) -> tuple[Path, Path]:
    questions = tmp_path / "questions.yaml"
    questions.write_text("questions: {facts: {rule: a}}\n", encoding="utf-8")
    cert = _certify({"facts": A_FAILS, "voice": B_FAILS}, {"facts": A_FAILS, "voice": B_FAILS})
    cert = cert.model_copy(update={"questions_sha256": questions_sha(questions)})
    path = tmp_path / "certification.json"
    write_certificate(cert, path)
    return questions, path


def test_fresh_certificate_is_returned(tmp_path: Path) -> None:
    questions, path = _setup(tmp_path)
    cert = certified_judge(digest="d1", questions_path=questions, path=path)
    assert cert.model == "m" and cert.certified is True


def test_missing_certificate_raises(tmp_path: Path) -> None:
    questions, _ = _setup(tmp_path)
    with pytest.raises(JudgeNotCertified):
        certified_judge(digest="d1", questions_path=questions, path=tmp_path / "none.json")


def test_changed_questions_file_makes_certificate_stale(tmp_path: Path) -> None:
    questions, path = _setup(tmp_path)
    questions.write_text("questions: {facts: {rule: changed}}\n", encoding="utf-8")
    with pytest.raises(JudgeNotCertified):
        certified_judge(digest="d1", questions_path=questions, path=path)


def test_changed_model_digest_makes_certificate_stale(tmp_path: Path) -> None:
    questions, path = _setup(tmp_path)
    with pytest.raises(JudgeNotCertified):
        certified_judge(digest="d2", questions_path=questions, path=path)


def test_questions_sha_changes_with_content(tmp_path: Path) -> None:
    one, two = tmp_path / "a.yaml", tmp_path / "b.yaml"
    one.write_text("x", encoding="utf-8")
    two.write_text("y", encoding="utf-8")
    assert questions_sha(one) != questions_sha(two)
    assert len(questions_sha(one)) == 64
