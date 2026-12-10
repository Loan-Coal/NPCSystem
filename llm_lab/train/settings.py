"""
Layer: llm_lab
Purpose: Load the training config.yaml into frozen, strict Pydantic models.
Does NOT: import torch or unsloth, so tests run without a GPU.
"""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, PositiveFloat, PositiveInt

DEFAULT_CONFIG_PATH = Path(__file__).parent / "config.yaml"


class _Strict(BaseModel):
    """Base model: frozen and rejecting unknown keys."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class LoraConfig(_Strict):
    """LoRA adapter shape."""

    r: PositiveInt
    alpha: PositiveInt
    dropout: float
    target_modules: list[str]
    gradient_checkpointing: str


class SftConfig(_Strict):
    """Supervised fine-tuning hyperparameters."""

    learning_rate: PositiveFloat
    lr_scheduler: str
    warmup_ratio: float
    batch_size: PositiveInt
    grad_accum: PositiveInt
    max_epochs: PositiveInt
    assistant_only_loss: bool
    eval_steps: PositiveInt
    load_best: bool
    early_stopping_patience: PositiveInt


class DpoConfig(_Strict):
    """Preference-tuning hyperparameters."""

    beta: PositiveFloat
    rpo_alpha: float
    learning_rate: PositiveFloat
    epochs: PositiveInt


class ExportConfig(_Strict):
    """GGUF export and Ollama options."""

    quantization: str
    temperature: float
    num_predict: PositiveInt


class TrainConfig(_Strict):
    """The validated training configuration."""

    base_model: str
    load_in_4bit: bool
    max_seq_length: PositiveInt
    lora: LoraConfig
    sft: SftConfig
    dpo: DpoConfig
    export: ExportConfig


def load_config(path: Path = DEFAULT_CONFIG_PATH) -> TrainConfig:
    """Load and validate the training config."""
    return TrainConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
