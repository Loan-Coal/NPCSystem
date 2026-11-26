"""
Module: test_eval_records_prompt_staleness
Layer: test (unit)
Purpose: T31.3a (DEC-334) — loading a stored generation directory through read_transcript
         checks its per-engine prompt hashes against the current prompt tree and warns for
         each stale engine only. Exercises the real load path, not the hashing helper.
Dependencies: logging, pathlib, pytest, yaml, eval_records, run_config, _run_config_hashing
Used by: pytest (make test / make check)
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
import yaml

from _run_config_hashing import resolve_engine_hashes
from eval_records import read_transcript, write_generation_dir
from run_config import RunConfig

_REPO_ROOT = Path(__file__).resolve().parents[3]
_PROMPTS_DIR = _REPO_ROOT / "src" / "npc_engine" / "prompts"
_DIALOGUE_LLM_CONFIG = _REPO_ROOT / "src" / "npc_engine" / "engines" / "dialogue" / "llm_config.yaml"
_STALE_HASH = "000000000000"


def _current_hashes() -> dict[str, str]:
    version = str(yaml.safe_load(_DIALOGUE_LLM_CONFIG.read_text(encoding="utf-8"))["prompt"]["version"])
    return resolve_engine_hashes(_PROMPTS_DIR, dialogue_prompt_version=version)


def _config(**engine_hashes: str) -> RunConfig:
    return RunConfig(
        prompt_version="test_v1",
        generation_model="test-model:7b",
        temperature=0.5,
        top_p=0.9,
        max_tokens=256,
        judge_model="judge-model:7b",
        retrieval_profile="default",
        git_sha="abc1234",
        golden_set_version="v1",
        harness_version="test_harness_v1",
        **engine_hashes,
    )


def _load(tmp_path: Path, config: RunConfig) -> None:
    gen_dir = tmp_path / "gen"
    write_generation_dir(gen_dir, [], gen_id="gen", k=1, config=config)
    read_transcript(gen_dir / "outputs.jsonl")


def _stale_warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if "per_engine_prompt_hash stale" in r.getMessage()]


def test_loading_a_run_with_a_stale_dialogue_hash_warns_for_dialogue_only(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    current = _current_hashes()
    config = _config(dialogue_hash=_STALE_HASH, gossip_hash=current["gossip"])

    with caplog.at_level(logging.WARNING):
        _load(tmp_path, config)

    warnings = _stale_warnings(caplog)
    assert len(warnings) == 1
    assert "engine=dialogue" in warnings[0]


def test_loading_a_run_stamped_with_current_hashes_does_not_warn(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    config = _config(**{f"{engine}_hash": h for engine, h in _current_hashes().items()})

    with caplog.at_level(logging.WARNING):
        _load(tmp_path, config)

    assert _stale_warnings(caplog) == []


def test_loading_a_run_recorded_before_per_engine_hashes_does_not_warn(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING):
        _load(tmp_path, _config())

    assert _stale_warnings(caplog) == []
