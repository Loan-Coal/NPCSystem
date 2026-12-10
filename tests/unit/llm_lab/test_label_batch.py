"""
Layer: tests
Purpose: Seven-question label batches spread over ladders and models, and the CLI stores their labels apart.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest

from llm_lab import __main__ as cli
from llm_lab.golden_labels import read_labels
from llm_lab.label_batch import QUESTIONS, ladder_groups, load_questions, pick_replies, reply_key
from llm_lab.replay import Reply, append_row

_LADDERS = Path(cli.__file__).parent / "training" / "dialogue_ladders.yaml"


def _reply(scene: str, model: str, text: str | None = "Aye.") -> Reply:
    return Reply(
        scene=scene, model=model, digest="d", request_sha="s", text=text,
        problem=None if text is not None else "invalid", prompt_tokens=0, seconds=0.0,
    )


def _candidates() -> tuple[list[Reply], dict[str, str]]:
    groups = {f"{g}_{n}": g for g in ("grain", "road", "cave") for n in range(4)}
    return [_reply(scene, model) for scene in groups for model in ("qwen", "granite")], groups


def test_a_batch_spreads_over_ladders_and_models_and_never_repeats_a_scene() -> None:
    replies, groups = _candidates()
    batch = pick_replies(replies, groups, 6, seed=1)
    assert len({r.scene for r in batch}) == 6
    assert Counter(groups[r.scene] for r in batch) == {"grain": 2, "road": 2, "cave": 2}
    assert Counter(r.model for r in batch) == {"qwen": 3, "granite": 3}
    assert pick_replies(replies, groups, 6, seed=1) == batch


def test_a_failed_reply_is_never_picked() -> None:
    groups = {"grain_0": "grain", "grain_1": "grain"}
    batch = pick_replies([_reply("grain_0", "qwen", None), _reply("grain_0", "granite"), _reply("grain_1", "qwen")],
                         groups, 2, seed=3)
    assert all(r.text is not None for r in batch)


def test_too_few_scenes_is_refused() -> None:
    replies, groups = _candidates()
    with pytest.raises(ValueError, match="12 scenes"):
        pick_replies(replies, groups, 13, seed=1)


def test_the_seven_questions_each_have_passing_and_failing_checks() -> None:
    import yaml

    raw = yaml.safe_load(QUESTIONS.read_text(encoding="utf-8"))["questions"]
    assert [q.name for q in load_questions()] == list(raw)
    assert len(raw) == 7
    for name, entry in raw.items():
        outcomes = Counter(check["passes"] for check in entry["checks"])
        assert outcomes[True] >= 2 and outcomes[False] >= 2, name


def test_every_ladder_scene_has_its_ladder() -> None:
    groups = ladder_groups(_LADDERS)
    assert len(groups) == 67
    assert groups["east_road_ysra_neutral_edge"] == "east_road"


@pytest.fixture
def lab(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    replies = tmp_path / "ladder_replies.jsonl"
    for scene in ladder_groups(_LADDERS):
        for model in ("qwen", "granite"):
            append_row(replies, _reply(scene, model, f"Reply to {scene}."))
    monkeypatch.setattr(cli, "_LADDER_REPLIES", replies)
    monkeypatch.setattr(cli, "_GOLDEN_DIR", tmp_path)
    monkeypatch.setattr(cli, "_LABEL_FILE", tmp_path / "labels.jsonl")
    monkeypatch.setattr(cli, "_QUESTION_LABEL_FILE", tmp_path / "labels_v2.jsonl")
    monkeypatch.setattr(cli, "compile_pdf", lambda source, out_dir, name: out_dir / f"{name}.pdf")
    return tmp_path


def test_batch_four_never_reuses_a_reply_from_batch_three(lab: Path) -> None:
    assert cli.main(["review-pdf", "--batch", "3"]) == 0
    assert cli.main(["review-pdf", "--batch", "4"]) == 0
    three = set(json.loads((lab / "batch_03.json").read_text()).values())
    four = set(json.loads((lab / "batch_04.json").read_text()).values())
    assert len(three) == len(four) == 30
    assert not three & four


def test_seven_question_labels_go_to_their_own_file_and_need_the_failed_questions(lab: Path) -> None:
    assert cli.main(["review-pdf", "--batch", "3"]) == 0
    dictated = lab / "dictated.jsonl"
    dictated.write_text(json.dumps({"number": 1, "verdict": "fail"}), encoding="utf-8")
    assert cli.main(["save-labels", "--batch", "3", str(dictated), "--confirmed"]) == 1
    dictated.write_text(json.dumps({"number": 1, "verdict": "fail", "failed": ["openness"]}), encoding="utf-8")
    assert cli.main(["save-labels", "--batch", "3", str(dictated), "--confirmed"]) == 0
    assert not (lab / "labels.jsonl").exists()
    key = json.loads((lab / "batch_03.json").read_text())["1"]
    assert [(label.key, label.failed) for label in read_labels(lab / "labels_v2.jsonl")] == [(key, ("openness",))]


def test_a_reply_key_names_scene_and_model() -> None:
    assert reply_key(_reply("grain_0", "qwen")) == "grain_0@qwen"
