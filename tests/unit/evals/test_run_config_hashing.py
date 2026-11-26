"""
Module: test_run_config_hashing
Layer: tests (unit)
Purpose: T20.1 — hash_dialogue_prompts must cover exactly the four designated inputs
         (DEC-307). Editing an unrelated prompt YAML must not change the hash; editing
         any of the four inputs must change it.
         T31.3a — per-engine hash staleness check warns for the stale engine only
         (DEC-334).
Dependencies: _run_config_hashing (evals/).
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[3] / "evals"))

from _run_config_hashing import (
    check_per_engine_hash_staleness,
    hash_dialogue_prompts,
    hash_engine_prompts,
)

_STUB_PROMPT_VERSION = "stage_b_v2.13"


def _make_prompt_tree(tmp_path: Path) -> Path:
    """Create a minimal prompt tree with the four hashed inputs plus an unrelated file."""
    (tmp_path / "dialogue").mkdir()
    (tmp_path / "moderation").mkdir()
    (tmp_path / "gossip").mkdir()
    (tmp_path / "dialogue" / "system_v1.yaml").write_text("content: system_v1")
    (tmp_path / "dialogue" / "system_state_v1.yaml").write_text("content: system_state_v1")
    (tmp_path / "moderation" / "content_ceiling_v1.yaml").write_text("ceiling: low")
    (tmp_path / "gossip" / "unrelated.yaml").write_text("unrelated: data")
    return tmp_path


def test_unrelated_prompt_does_not_change_hash(tmp_path: Path) -> None:
    """Editing an unrelated YAML must not change dialogue_prompt_hash (DEC-307).

    Before T20.1 the function hashed all YAML files under prompts_dir, so touching
    gossip/unrelated.yaml would invalidate every stored run. After T20.1 only the
    four designated inputs feed the hash.
    """
    tree = _make_prompt_tree(tmp_path)
    before = hash_dialogue_prompts(tree, prompt_version=_STUB_PROMPT_VERSION)
    (tree / "gossip" / "unrelated.yaml").write_text("modified: yes")
    after = hash_dialogue_prompts(tree, prompt_version=_STUB_PROMPT_VERSION)
    assert before == after


def test_moderation_ceiling_changes_hash(tmp_path: Path) -> None:
    """Editing moderation/content_ceiling_v1.yaml must change dialogue_prompt_hash."""
    tree = _make_prompt_tree(tmp_path)
    before = hash_dialogue_prompts(tree, prompt_version=_STUB_PROMPT_VERSION)
    (tree / "moderation" / "content_ceiling_v1.yaml").write_text("ceiling: modified")
    after = hash_dialogue_prompts(tree, prompt_version=_STUB_PROMPT_VERSION)
    assert before != after


def test_stale_dialogue_hash_warns_for_dialogue_not_gossip(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Stale dialogue_hash warns about dialogue, unchanged gossip_hash does not (DEC-334 T31.3a).

    RED anchor for T31.3a: loading an eval case generated under dialogue_hash=X with a
    changed dialogue prompt gives a stale-hash warning on that case, but not on gossip cases.
    """
    (tmp_path / "dialogue").mkdir()
    (tmp_path / "gossip").mkdir()
    (tmp_path / "dialogue" / "system_v1.yaml").write_text("dialogue: v1")
    (tmp_path / "gossip" / "distortion.yaml").write_text("gossip: v1")

    stored_dialogue = hash_engine_prompts(tmp_path, "dialogue")
    stored_gossip = hash_engine_prompts(tmp_path, "gossip")

    # Simulate dialogue prompt change after the generation was recorded
    (tmp_path / "dialogue" / "system_v1.yaml").write_text("dialogue: v2 changed")

    with caplog.at_level(logging.WARNING, logger="_run_config_hashing"):
        stale = check_per_engine_hash_staleness(
            {"dialogue": stored_dialogue, "gossip": stored_gossip},
            tmp_path,
        )

    assert "dialogue" in stale, "Stale dialogue_hash must be detected"
    assert "gossip" not in stale, "Unchanged gossip_hash must not be flagged"
    assert any("dialogue" in r.message for r in caplog.records), (
        "Warning must name the stale engine"
    )
