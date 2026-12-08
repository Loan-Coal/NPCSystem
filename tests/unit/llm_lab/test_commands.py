"""
Module: test_commands
Layer: tests
Purpose: The commands keep batch numbering, store only confirmed labels, and report only current verdicts.
Dependencies: pytest, pyyaml, llm_lab.__main__
Used by: pytest
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
import yaml

from llm_lab import __main__ as cli
from llm_lab import judge_commands
from llm_lab.golden_labels import read_labels
from llm_lab.judge import JudgeInput, Verdict, prompt_sha
from llm_lab.review_items import load_items

_KEYS = [f"case_{n}:commits_judge:2#r0" for n in (1, 2)]


def _context() -> list[dict[str, str]]:
    event = {"summary": "The mill burned.", "distorted_summary": "Two mills burned.", "knowledge_state": "rumor"}
    people = [
        {"id": "a", "name": "Mira", "archetype": "wool_trader", "biography": "Sells wool."},
        {"id": "b", "name": "Tester", "archetype": "player"},
    ]
    values: dict[str, Any] = {
        "npc": {
            "profile": {"name": "Berta", "archetype": "shepherd", "biography": "Old.", "voice_descriptor": "Dry."},
            "beliefs": [], "goals": [], "memories": [],
        },
        "world": {"epoch": "Spring", "active_conditions": ["trade_ban"]},
        "npc_known_events": [event], "nearby_npcs": people, "retrieved_context": [],
    }
    return [{"key": key, "text": json.dumps(value)} for key, value in values.items()]


@pytest.fixture
def lab(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    rows: dict[str, list[dict[str, Any]]] = {"outputs": [], "judged": [], "judged_panel_votes": []}
    labels = []
    for number, key in enumerate(_KEYS, 1):
        base = {"record_id": key.split("#")[0], "repetition": 0}
        reply = f"reply {number}"
        rows["outputs"].append(
            {**base, "npc_response": reply, "judge_kind": "commits_judge", "retrieved_context": _context()}
        )
        rows["judged"].append({**base, "score": False})
        rows["judged_panel_votes"].append({**base, "judge_model": "m", "score": False, "detail": "why"})
        labels.append(
            {"record_id": key, "npc_output": reply, "player_message": "Hello?", "criteria": "Does  she\n commit?",
             "label": True, "labeller": "model"}
        )
    for name, content in rows.items():
        (tmp_path / f"{name}.jsonl").write_text("\n".join(json.dumps(r) for r in content), encoding="utf-8")
    (tmp_path / "truth.yaml").write_text(yaml.safe_dump({"records": labels}), encoding="utf-8")
    (tmp_path / "batch_01.json").write_text(json.dumps({"1": _KEYS[1], "2": _KEYS[0]}), encoding="utf-8")
    monkeypatch.setattr(cli, "_GENERATION", tmp_path)
    monkeypatch.setattr(cli, "_GROUND_TRUTH", tmp_path / "truth.yaml")
    monkeypatch.setattr(cli, "_GOLDEN_DIR", tmp_path)
    monkeypatch.setattr(cli, "_LABEL_FILE", tmp_path / "labels.jsonl")
    monkeypatch.setattr(judge_commands, "_VERDICT_FILE", tmp_path / "verdicts.jsonl")
    return tmp_path


def _dictate(lab: Path, *rows: dict[str, Any]) -> str:
    path = lab / "dictated.jsonl"
    path.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
    return str(path)


def test_labels_are_stored_only_when_confirmed(lab: Path) -> None:
    file = _dictate(lab, {"number": 1, "verdict": "fail", "reason": "confirms the price"})
    assert cli.main(["save-labels", "--batch", "1", file]) == 0
    assert not (lab / "labels.jsonl").exists()
    assert cli.main(["save-labels", "--batch", "1", file, "--confirmed"]) == 0
    assert [(label.key, label.verdict) for label in read_labels(lab / "labels.jsonl")] == [(_KEYS[1], "fail")]


def test_one_bad_row_stores_nothing(lab: Path, capsys: pytest.CaptureFixture[str]) -> None:
    file = _dictate(lab, {"number": 1, "verdict": "pass"}, {"number": 99, "verdict": "pass"})
    assert cli.main(["save-labels", "--batch", "1", file, "--confirmed"]) == 1
    assert not (lab / "labels.jsonl").exists()
    assert "99" in capsys.readouterr().err


def test_rebuilding_the_pdf_keeps_the_numbering(lab: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    before = (lab / "batch_01.json").read_bytes()
    sources: list[str] = []

    def fake_compile(source: str, out_dir: Path, name: str) -> Path:
        sources.append(source)
        return out_dir / f"{name}.pdf"

    monkeypatch.setattr(cli, "compile_pdf", fake_compile)
    assert cli.main(["review-pdf", "--batch", "1"]) == 0
    assert (lab / "batch_01.json").read_bytes() == before
    assert sources[0].index("reply 2") < sources[0].index("reply 1")


@pytest.mark.parametrize(
    ("flags", "views"),
    [([], ["reply", "player", "facts"]), (["--view", "player"], ["player"]), (["--checks-only"], [])],
)
def test_judge_flags_choose_the_views(
    lab: Path, monkeypatch: pytest.MonkeyPatch, flags: list[str], views: list[str]
) -> None:
    calls: list[tuple[list[str], list[str]]] = []

    def fake_judge(model: str, inputs: Sequence[JudgeInput], chosen: Sequence[str]) -> int:
        calls.append(([item.key for item in inputs], list(chosen)))
        return 0

    monkeypatch.setattr(cli, "judge_command", fake_judge)
    cli.main(["save-labels", "--batch", "1", _dictate(lab, {"number": 1, "verdict": "fail"}), "--confirmed"])
    assert cli.main(["judge", "m", *flags]) == 0
    assert calls == [([_KEYS[1]], views)]  # Example 2 has no label yet, so no judge may see it.


def test_report_needs_labels(lab: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["judge-report"]) == 1
    assert "no human labels" in capsys.readouterr().err


def test_report_ignores_verdicts_on_an_older_prompt(lab: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rows = [{"number": 1, "verdict": "fail"}, {"number": 2, "verdict": "pass"}]
    cli.main(["save-labels", "--batch", "1", _dictate(lab, *rows), "--confirmed"])
    verdicts = [
        Verdict(
            key=item.key, judge=judge, digest="d", view="reply", prompt_sha=sha or prompt_sha(item, "reply"),
            passed=True, reason="", problem=None, seconds=1.0,
        ).model_dump_json()
        for item in cli._labelled_inputs()
        for judge, sha in (("current", None), ("outdated", "old"))
    ]
    (lab / "verdicts.jsonl").write_text("\n".join(verdicts) + "\n", encoding="utf-8")
    capsys.readouterr()
    assert cli.main(["judge-report"]) == 0
    out = capsys.readouterr().out
    assert "n=2 too strict=0 too lenient=1" in out
    assert "outdated" not in out


def test_facts_mark_rumours_and_hide_the_test_player(lab: Path) -> None:
    item = load_items(lab, lab / "truth.yaml", "commits_judge")[0]
    assert item.rule == "Does she commit?"
    assert item.facts["News known"] == ["Two mills burned. (rumour)"]
    assert item.facts["People"] == ["Mira (wool trader): Sells wool."]


def test_a_label_for_different_text_is_refused(lab: Path) -> None:
    truth = lab / "truth.yaml"
    truth.write_text(truth.read_text(encoding="utf-8").replace("reply 1", "edited"), encoding="utf-8")
    with pytest.raises(ValueError, match="does not belong"):
        load_items(lab, truth, "commits_judge")


def test_a_correction_replaces_the_verdict_and_keeps_the_old_line(lab: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cli.main(["save-labels", "--batch", "1", _dictate(lab, {"number": 1, "verdict": "pass"}), "--confirmed"])
    changed = _dictate(lab, {"number": 1, "verdict": "fail", "blind": False})
    assert cli.main(["save-labels", "--batch", "1", changed, "--confirmed"]) == 1
    assert cli.main(["save-labels", "--batch", "1", changed, "--confirmed", "--correct"]) == 0
    assert [(label.key, label.verdict) for label in read_labels(lab / "labels.jsonl")] == [(_KEYS[1], "fail")]
    assert len((lab / "labels.jsonl").read_text(encoding="utf-8").splitlines()) == 2


def test_only_a_stored_label_can_be_corrected(lab: Path, capsys: pytest.CaptureFixture[str]) -> None:
    file = _dictate(lab, {"number": 1, "verdict": "fail"})
    assert cli.main(["save-labels", "--batch", "1", file, "--confirmed", "--correct"]) == 1
    assert "no stored label" in capsys.readouterr().err
