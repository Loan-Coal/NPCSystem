"""
Module: test_run_config_hashing
Layer: tests (unit)
Purpose: T31.3a (DEC-334, amended 2026-11-26) — each per-engine prompt hash covers every
         prompt input that engine reads, including files outside its own prompts/ subdir
         (dialogue reads moderation/content_ceiling_v1.yaml and embeds llm_config
         prompt.version, DEC-307). Editing one engine's input flags that engine only, and the
         staleness check warns for the stale engine only.
Dependencies: _run_config_hashing (evals/).
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[3] / "evals"))

from _run_config_hashing import (
    ENGINE_PROMPT_DIRS,
    check_per_engine_hash_staleness,
    resolve_engine_hashes,
)

_STUB_PROMPT_VERSION = "stage_b_v3.2"


def _make_prompt_tree(tmp_path: Path) -> Path:
    """Create a prompt tree with one YAML per engine dir plus the moderation ceiling."""
    for engine in ENGINE_PROMPT_DIRS:
        (tmp_path / engine).mkdir()
        (tmp_path / engine / "prompt_v1.yaml").write_text(f"content: {engine}")
    (tmp_path / "moderation").mkdir()
    (tmp_path / "moderation" / "content_ceiling_v1.yaml").write_text("ceiling: low")
    return tmp_path


def _changed_engines(before: dict[str, str], after: dict[str, str]) -> set[str]:
    return {engine for engine in before if before[engine] != after[engine]}


def test_every_engine_gets_a_non_empty_hash(tmp_path: Path) -> None:
    hashes = resolve_engine_hashes(_make_prompt_tree(tmp_path), dialogue_prompt_version=_STUB_PROMPT_VERSION)
    assert set(hashes) == set(ENGINE_PROMPT_DIRS)
    assert all(len(h) == 12 for h in hashes.values())


def test_moderation_edit_flags_dialogue_and_nothing_else(tmp_path: Path) -> None:
    """The content ceiling is a dialogue prompt input that lives outside prompts/dialogue/."""
    tree = _make_prompt_tree(tmp_path)
    before = resolve_engine_hashes(tree, dialogue_prompt_version=_STUB_PROMPT_VERSION)
    (tree / "moderation" / "content_ceiling_v1.yaml").write_text("ceiling: modified")
    after = resolve_engine_hashes(tree, dialogue_prompt_version=_STUB_PROMPT_VERSION)
    assert _changed_engines(before, after) == {"dialogue"}


def test_prompt_version_edit_flags_dialogue_and_nothing_else(tmp_path: Path) -> None:
    """build_prompt embeds prompt.version in the dialogue prompt text (DEC-307)."""
    tree = _make_prompt_tree(tmp_path)
    before = resolve_engine_hashes(tree, dialogue_prompt_version=_STUB_PROMPT_VERSION)
    after = resolve_engine_hashes(tree, dialogue_prompt_version=f"{_STUB_PROMPT_VERSION}-edited")
    assert _changed_engines(before, after) == {"dialogue"}


def test_gossip_edit_flags_gossip_and_nothing_else(tmp_path: Path) -> None:
    tree = _make_prompt_tree(tmp_path)
    before = resolve_engine_hashes(tree, dialogue_prompt_version=_STUB_PROMPT_VERSION)
    (tree / "gossip" / "prompt_v1.yaml").write_text("modified: yes")
    after = resolve_engine_hashes(tree, dialogue_prompt_version=_STUB_PROMPT_VERSION)
    assert _changed_engines(before, after) == {"gossip"}


def test_quest_template_edit_flags_quest_generation(tmp_path: Path) -> None:
    """quest_generation reads prompts/quest_generation/templates/*.yaml (template_loader)."""
    tree = _make_prompt_tree(tmp_path)
    (tree / "quest_generation" / "templates").mkdir()
    (tree / "quest_generation" / "templates" / "fetch_item.yaml").write_text("id: fetch")
    before = resolve_engine_hashes(tree, dialogue_prompt_version=_STUB_PROMPT_VERSION)
    (tree / "quest_generation" / "templates" / "fetch_item.yaml").write_text("id: fetch2")
    after = resolve_engine_hashes(tree, dialogue_prompt_version=_STUB_PROMPT_VERSION)
    assert _changed_engines(before, after) == {"quest_generation"}


def test_missing_moderation_file_records_unknown_dialogue_hash(tmp_path: Path) -> None:
    """An unreadable extra input yields '' (unknown), never a hash over a partial input set."""
    tree = _make_prompt_tree(tmp_path)
    (tree / "moderation" / "content_ceiling_v1.yaml").unlink()
    hashes = resolve_engine_hashes(tree, dialogue_prompt_version=_STUB_PROMPT_VERSION)
    assert hashes["dialogue"] == ""
    assert hashes["gossip"] != ""


def test_moderation_edit_makes_only_dialogue_stale(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Stored hashes from before a moderation edit: the check flags dialogue only."""
    tree = _make_prompt_tree(tmp_path)
    stored = resolve_engine_hashes(tree, dialogue_prompt_version=_STUB_PROMPT_VERSION)
    (tree / "moderation" / "content_ceiling_v1.yaml").write_text("ceiling: modified")

    with caplog.at_level(logging.WARNING, logger="_run_config_hashing"):
        stale = check_per_engine_hash_staleness(
            stored, tree, dialogue_prompt_version=_STUB_PROMPT_VERSION
        )

    assert stale == {"dialogue"}
    assert any("engine=dialogue" in r.getMessage() for r in caplog.records)
    assert not any("engine=gossip" in r.getMessage() for r in caplog.records)


def test_empty_stored_hash_is_never_stale(tmp_path: Path) -> None:
    """Runs recorded before DEC-334 carry '' — unknown is not the same as stale."""
    tree = _make_prompt_tree(tmp_path)
    stale = check_per_engine_hash_staleness(
        {engine: "" for engine in ENGINE_PROMPT_DIRS}, tree, dialogue_prompt_version=_STUB_PROMPT_VERSION
    )
    assert stale == set()


# ---------------------------------------------------------------------------
# T47.2 (DEC-403): the dialogue prompt gained items_npc_would_buy, so its version is raised
# ---------------------------------------------------------------------------

_SRC = Path(__file__).parents[3] / "src" / "npc_engine"


def test_the_dialogue_prompt_version_is_raised_for_selling() -> None:
    import yaml

    config = yaml.safe_load((_SRC / "engines" / "dialogue" / "llm_config.yaml").read_text(encoding="utf-8"))
    assert config["prompt"]["version"] != _STUB_PROMPT_VERSION


def test_the_shipped_dialogue_prompts_tell_the_model_about_items_npc_would_buy() -> None:
    """Rule 11 lets propose_trade name one of the player's items; rule 18 says what the list is."""
    prompts = _SRC / "prompts" / "dialogue"
    rule_11 = (prompts / "system_v1.yaml").read_text(encoding="utf-8").split("11. INTERACTIONS")[1]
    rule_11 = rule_11.split("12.")[0]
    assert "items_npc_would_buy" in rule_11
    assert "items_npc_would_buy" in (prompts / "system_state_v1.yaml").read_text(encoding="utf-8")
