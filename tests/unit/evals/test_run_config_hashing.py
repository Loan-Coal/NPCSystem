"""
Module: test_run_config_hashing
Layer: tests (unit)
Purpose: T20.1 — hash_dialogue_prompts must cover exactly the four designated inputs
         (DEC-307). Editing an unrelated prompt YAML must not change the hash; editing
         any of the four inputs must change it.
Dependencies: _run_config_hashing (evals/).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[3] / "evals"))

from _run_config_hashing import hash_dialogue_prompts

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
