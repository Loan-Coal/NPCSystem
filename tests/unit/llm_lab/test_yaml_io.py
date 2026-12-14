"""
Layer: tests
Purpose: The YAML cache never returns stale or shared data.
"""

from __future__ import annotations

from pathlib import Path

from llm_lab.yaml_io import load_yaml


def test_an_edited_file_is_parsed_again(tmp_path: Path) -> None:
    path = tmp_path / "a.yaml"
    path.write_text("k: [1]\n", encoding="utf-8")
    assert load_yaml(path) == {"k": [1]}
    path.write_text("k: [2]\n", encoding="utf-8")
    assert load_yaml(path) == {"k": [2]}


def test_a_caller_cannot_change_what_the_next_one_reads(tmp_path: Path) -> None:
    path = tmp_path / "a.yaml"
    path.write_text("k: [1]\n", encoding="utf-8")
    load_yaml(path)["k"].append(9)
    assert load_yaml(path) == {"k": [1]}
