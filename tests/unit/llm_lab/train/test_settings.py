"""
Layer: tests
Purpose: The training config loads into typed settings and rejects bad values.
"""

from __future__ import annotations

import copy
import re
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from llm_lab.train.settings import load_config

TRAIN_DIR = Path(__file__).resolve().parents[4] / "llm_lab" / "train"


def _raw() -> dict[str, Any]:
    return yaml.safe_load((TRAIN_DIR / "config.yaml").read_text(encoding="utf-8"))


def _write(tmp_path: Path, raw: dict[str, Any]) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    return path


def test_compose_runs_one_gpu_service_with_the_named_cache_volume() -> None:
    compose = yaml.safe_load((TRAIN_DIR / "compose.yml").read_text(encoding="utf-8"))
    assert len(compose["services"]) == 1
    service = next(iter(compose["services"].values()))
    assert any(str(v).endswith(":/work") for v in service["volumes"])
    assert "npc-train-hf" in compose["volumes"]
    assert "gpu" in str(service["deploy"]["resources"]["reservations"]["devices"])


def test_dockerfile_is_unsloth_at_a_pinned_digest() -> None:
    text = (TRAIN_DIR / "Dockerfile").read_text(encoding="utf-8")
    assert re.search(r"^FROM unsloth/unsloth@sha256:[0-9a-f]{64}\s*$", text, re.MULTILINE)


def test_base_and_load_settings() -> None:
    cfg = load_config()
    assert cfg.base_model == "Qwen/Qwen2.5-0.5B-Instruct"
    assert cfg.load_in_4bit is True
    assert cfg.max_seq_length == 4096


def test_lora_settings() -> None:
    lora = load_config().lora
    assert (lora.r, lora.alpha, lora.dropout) == (16, 16, 0)
    assert set(lora.target_modules) == {
        "q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj",
    }
    assert lora.gradient_checkpointing == "unsloth"


def test_sft_settings() -> None:
    sft = load_config().sft
    assert sft.learning_rate == 2e-4
    assert sft.lr_scheduler == "cosine"
    assert sft.warmup_ratio == 0.05
    assert sft.batch_size == 2
    assert sft.grad_accum == 8
    assert sft.max_epochs == 3
    assert sft.assistant_only_loss is True
    assert sft.eval_steps == 25
    assert sft.load_best is True
    assert sft.early_stopping_patience == 3


def test_dpo_settings() -> None:
    dpo = load_config().dpo
    assert dpo.beta == 0.1
    assert dpo.rpo_alpha == 1.0
    assert dpo.learning_rate == 5e-6
    assert dpo.epochs == 1


def test_export_settings() -> None:
    export = load_config().export
    assert export.quantization == "q4_k_m"
    assert export.temperature == 0.15
    assert export.num_predict == 250


def test_loading_needs_no_torch() -> None:
    load_config()
    assert "torch" not in sys.modules
    assert "unsloth" not in sys.modules


def test_negative_sft_lr_is_rejected(tmp_path: Path) -> None:
    raw = copy.deepcopy(_raw())
    raw["sft"]["learning_rate"] = -2e-4
    with pytest.raises(ValidationError):
        load_config(_write(tmp_path, raw))


def test_negative_dpo_lr_is_rejected(tmp_path: Path) -> None:
    raw = copy.deepcopy(_raw())
    raw["dpo"]["learning_rate"] = -1e-6
    with pytest.raises(ValidationError):
        load_config(_write(tmp_path, raw))


def test_unknown_top_level_key_is_rejected(tmp_path: Path) -> None:
    raw = copy.deepcopy(_raw())
    raw["surprise"] = 1
    with pytest.raises(ValidationError):
        load_config(_write(tmp_path, raw))


def test_unknown_nested_key_is_rejected(tmp_path: Path) -> None:
    raw = copy.deepcopy(_raw())
    raw["sft"]["surprise"] = 1
    with pytest.raises(ValidationError):
        load_config(_write(tmp_path, raw))
