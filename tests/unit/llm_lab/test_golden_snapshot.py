"""
Layer: tests
Purpose: A labelled reply keeps the scene it answered: snapshots are frozen, checked against the live
    ladders, and used to render and store labels, so editing a ladder YAML cannot change what a label means.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from llm_lab import __main__ as cli
from llm_lab.golden_snapshot import (
    SnapshotError, SnapshotItem, check_snapshot, read_snapshot, scene_sha, write_snapshot,
)
from llm_lab.replay import Reply, Scene, append_row, request_sha

_REAL_GOLDEN = Path(cli.__file__).parent / "golden"
_TRAINING = Path(cli.__file__).parent / "training"


def _scene(key: str = "cave_a", player: str = "Hello?", memory: str = "old roof") -> Scene:
    return Scene(
        key=key, npc_id="dagmar", player_id="p", player_message=player,
        context={"npc": {"profile": {"name": "Dagmar"}}, "memories": [memory]},
    )


def _item(scene: Scene, number: int = 4, batch: int = 3) -> SnapshotItem:
    return SnapshotItem(
        batch=batch, number=number, key=f"{scene.key}@qwen", scene=scene.key, model="qwen", npc_name="Dagmar",
        player=scene.player_message, reply="Aye.", facts={"Testing": ["x"]}, context=scene.context,
        request_sha="abc", scene_sha=scene_sha(scene),
    )


def test_the_scene_hash_follows_context_and_player_only() -> None:
    base = _scene()
    assert scene_sha(base) == scene_sha(_scene(key="renamed_but_same_content"))
    assert scene_sha(base) != scene_sha(_scene(memory="new roof"))
    assert scene_sha(base) != scene_sha(_scene(player="Anyone hurt?"))
    assert len(scene_sha(base)) == 64


def test_an_untouched_scene_passes_the_check() -> None:
    scene = _scene()
    assert check_snapshot([_item(scene)], {scene.key: scene}) == []


def test_an_edited_scene_is_named_with_its_batch_and_the_fix() -> None:
    old = _scene()
    (problem,) = check_snapshot([_item(old)], {old.key: _scene(memory="new roof")})
    assert "cave_a was edited after replies to it were labelled (batch 3 #4)" in problem
    assert "restore it and add the change as a new variant id" in problem


def test_a_deleted_scene_is_a_problem_too() -> None:
    (problem,) = check_snapshot([_item(_scene())], {})
    assert "cave_a was deleted" in problem and "batch 3 #4" in problem


def test_a_snapshot_round_trips_and_is_never_overwritten(tmp_path: Path) -> None:
    path = tmp_path / "batch_03_scenes.jsonl"
    items = [_item(_scene("a"), 1), _item(_scene("b"), 2)]
    write_snapshot(path, items)
    assert read_snapshot(path) == items
    assert "\r" not in path.read_text(encoding="utf-8") and len(path.read_text().splitlines()) == 2
    with pytest.raises(SnapshotError, match="already exists"):
        write_snapshot(path, items[:1])
    assert read_snapshot(path) == items


def test_reading_a_missing_snapshot_fails_clearly(tmp_path: Path) -> None:
    with pytest.raises(SnapshotError, match="no snapshot"):
        read_snapshot(tmp_path / "nope.jsonl")


@pytest.fixture
def lab(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    golden, training = tmp_path / "golden", tmp_path / "training"
    golden.mkdir()
    training.mkdir()
    for name in ("dialogue_ladders.yaml", "worlds.yaml"):
        shutil.copy(_TRAINING / name, training / name)
    monkeypatch.setattr(cli, "_TRAINING", training)
    monkeypatch.setattr(cli, "_GOLDEN_DIR", golden)
    monkeypatch.setattr(cli, "_LABEL_FILE", golden / "labels.jsonl")
    monkeypatch.setattr(cli, "_QUESTION_LABEL_FILE", golden / "labels_v2.jsonl")
    monkeypatch.setattr(cli, "_LADDER_REPLIES", tmp_path / "ladder_replies.jsonl")
    rendered: list[str] = []
    monkeypatch.setattr(cli, "compile_pdf", lambda source, out_dir, name: rendered.append(source) or out_dir / name)
    monkeypatch.setattr(cli, "_RENDERED", rendered, raising=False)
    return tmp_path


def _write_replies(lab: Path, *, sha_ok: bool = True) -> None:
    from llm_lab.replay import engine_request

    _, scenes, _ = cli._ladders()
    for key, scene in scenes.items():
        sha = request_sha(engine_request(scene, "qwen", thinks=False)) if sha_ok else "stale"
        append_row(lab / "ladder_replies.jsonl", Reply(
            scene=key, model="qwen", digest="d", request_sha=sha, text=f"Reply to {key}.", problem=None,
            prompt_tokens=0, seconds=0.0,
        ))


def _make_batch(lab: Path, *, with_snapshot: bool) -> None:
    """Create batch 3 through the real command; optionally drop its snapshot to mimic the old state."""
    _write_replies(lab)
    assert cli.main(["review-pdf", "--batch", "3"]) == 0
    if not with_snapshot:
        (lab / "golden" / "batch_03_scenes.jsonl").unlink()


def _edit_first_player_line(lab: Path) -> SnapshotItem:
    item = read_snapshot(lab / "golden" / "batch_03_scenes.jsonl")[0]
    yaml_path = lab / "training" / "dialogue_ladders.yaml"
    text = yaml_path.read_text(encoding="utf-8")
    assert item.player in text
    yaml_path.write_text(text.replace(item.player, "A completely different line", 1), encoding="utf-8", newline="\n")
    return item


def test_creating_a_batch_freezes_its_scenes(lab: Path) -> None:
    _make_batch(lab, with_snapshot=True)
    items = read_snapshot(lab / "golden" / "batch_03_scenes.jsonl")
    keys = json.loads((lab / "golden" / "batch_03.json").read_text())
    assert [i.number for i in items] == list(range(1, 31))
    assert {i.key for i in items} == set(keys.values())
    assert all(i.reply == f"Reply to {i.scene}." and i.batch == 3 and i.context for i in items)


def test_the_pdf_of_an_existing_batch_comes_from_the_snapshot(lab: Path) -> None:
    from llm_lab.review_pdf import escape_latex

    _make_batch(lab, with_snapshot=True)
    item = _edit_first_player_line(lab)
    cli._RENDERED.clear()  # type: ignore[attr-defined]
    assert cli.main(["review-pdf", "--batch", "3"]) == 0
    source = cli._RENDERED[0]  # type: ignore[attr-defined]
    assert escape_latex(item.player) in source
    assert "A completely different line" not in source


def test_an_existing_batch_without_a_snapshot_is_not_rendered(lab: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _make_batch(lab, with_snapshot=False)
    assert cli.main(["review-pdf", "--batch", "3"]) == 1
    assert "freeze-batch 3" in capsys.readouterr().err


def test_freeze_batch_writes_the_snapshot_when_the_requests_match(lab: Path) -> None:
    _make_batch(lab, with_snapshot=False)
    assert cli.main(["freeze-batch", "3"]) == 0
    assert len(read_snapshot(lab / "golden" / "batch_03_scenes.jsonl")) == 30


def test_freeze_batch_refuses_when_a_request_changed_and_writes_nothing(
    lab: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _make_batch(lab, with_snapshot=False)
    (lab / "ladder_replies.jsonl").unlink()
    _write_replies(lab, sha_ok=False)
    assert cli.main(["freeze-batch", "3"]) == 1
    assert "request differs" in capsys.readouterr().err
    assert not (lab / "golden" / "batch_03_scenes.jsonl").exists()


def test_freeze_batch_refuses_when_a_snapshot_exists(lab: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _make_batch(lab, with_snapshot=True)
    before = (lab / "golden" / "batch_03_scenes.jsonl").read_bytes()
    assert cli.main(["freeze-batch", "3"]) == 1
    assert "already" in capsys.readouterr().err
    assert (lab / "golden" / "batch_03_scenes.jsonl").read_bytes() == before


def _dictate(lab: Path) -> Path:
    path = lab / "dictated.jsonl"
    path.write_text(json.dumps({"number": 1, "verdict": "pass"}), encoding="utf-8")
    return path


def test_save_labels_refuses_a_batch_without_a_snapshot(lab: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _make_batch(lab, with_snapshot=False)
    assert cli.main(["save-labels", "--batch", "3", str(_dictate(lab)), "--confirmed"]) == 1
    assert "freeze-batch 3" in capsys.readouterr().err
    assert not (lab / "golden" / "labels_v2.jsonl").exists()


def test_save_labels_refuses_when_a_scene_was_edited(lab: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _make_batch(lab, with_snapshot=True)
    _edit_first_player_line(lab)
    assert cli.main(["save-labels", "--batch", "3", str(_dictate(lab)), "--confirmed"]) == 1
    assert "was edited" in capsys.readouterr().err
    assert not (lab / "golden" / "labels_v2.jsonl").exists()


def test_save_labels_stores_for_a_clean_snapshot(lab: Path) -> None:
    _make_batch(lab, with_snapshot=True)
    assert cli.main(["save-labels", "--batch", "3", str(_dictate(lab)), "--confirmed"]) == 0
    assert (lab / "golden" / "labels_v2.jsonl").exists()


def test_check_golden_passes_then_names_an_edited_scene(lab: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _make_batch(lab, with_snapshot=True)
    assert cli.main(["save-labels", "--batch", "3", str(_dictate(lab)), "--confirmed"]) == 0
    assert cli.main(["check-golden"]) == 0
    assert "OK" in capsys.readouterr().out
    item = _edit_first_player_line(lab)
    assert cli.main(["check-golden"]) == 1
    assert f"{item.scene} was edited" in capsys.readouterr().err


def test_check_golden_fails_for_a_label_with_no_snapshot(lab: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _make_batch(lab, with_snapshot=True)
    stray: dict[str, Any] = {"key": "ghost@qwen", "verdict": "pass", "reason": ""}
    (lab / "golden" / "labels_v2.jsonl").write_text(json.dumps(stray) + "\n", encoding="utf-8")
    assert cli.main(["check-golden"]) == 1
    assert "ghost@qwen" in capsys.readouterr().err


def test_a_truncated_snapshot_is_a_problem_and_blocks_labels(lab: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _make_batch(lab, with_snapshot=True)
    snapshot = lab / "golden" / "batch_03_scenes.jsonl"
    snapshot.write_text("".join(snapshot.read_text(encoding="utf-8").splitlines(keepends=True)[:12]), encoding="utf-8")
    assert cli.main(["check-golden"]) == 1
    assert "#13" in capsys.readouterr().err
    assert cli.main(["save-labels", "--batch", "3", str(_dictate(lab)), "--confirmed"]) == 1
    assert "#30" in capsys.readouterr().err
    assert not (lab / "golden" / "labels_v2.jsonl").exists()


def test_a_batch_file_edited_after_the_snapshot_blocks_labels(lab: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _make_batch(lab, with_snapshot=True)
    batch_file = lab / "golden" / "batch_03.json"
    numbered = json.loads(batch_file.read_text(encoding="utf-8"))
    numbered["1"], numbered["2"] = numbered["2"], numbered["1"]
    batch_file.write_text(json.dumps(numbered), encoding="utf-8")
    assert cli.main(["save-labels", "--batch", "3", str(_dictate(lab)), "--confirmed"]) == 1
    assert "#1" in capsys.readouterr().err
    assert not (lab / "golden" / "labels_v2.jsonl").exists()
    assert cli.main(["check-golden"]) == 1


def test_a_batch_file_without_a_snapshot_is_a_check_golden_problem(lab: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _make_batch(lab, with_snapshot=False)
    assert cli.main(["check-golden"]) == 1
    assert "batch 3" in capsys.readouterr().err


def test_a_failed_write_leaves_no_snapshot_and_no_temp_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import os

    def boom(*_: Any) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError, match="disk full"):
        write_snapshot(tmp_path / "batch_03_scenes.jsonl", [_item(_scene())])
    assert list(tmp_path.iterdir()) == []


def test_freeze_batch_refuses_a_key_with_two_different_replies(lab: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _make_batch(lab, with_snapshot=False)
    key = json.loads((lab / "golden" / "batch_03.json").read_text(encoding="utf-8"))["1"]
    scene, model = key.split("@")
    from llm_lab.replay import engine_request

    sha = request_sha(engine_request(cli._ladders()[1][scene], model, thinks=False))
    append_row(lab / "ladder_replies.jsonl", Reply(
        scene=scene, model=model, digest="d", request_sha=sha, text="A newer, different reply.", problem=None,
        prompt_tokens=0, seconds=0.0,
    ))
    assert cli.main(["freeze-batch", "3"]) == 1
    assert f"{key}: more than one different reply" in capsys.readouterr().err
    assert not (lab / "golden" / "batch_03_scenes.jsonl").exists()


def test_the_real_labelled_scenes_are_unchanged() -> None:
    """Fails the day someone edits a scene that a stored human label refers to."""
    from llm_lab.golden_commands import golden_problems

    _, scenes, _ = cli._ladders()
    assert golden_problems(_REAL_GOLDEN, _REAL_GOLDEN / "labels_v2.jsonl", scenes) == []
