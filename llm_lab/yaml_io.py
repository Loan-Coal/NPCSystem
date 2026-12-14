"""
Layer: tooling (llm_lab)
Purpose: Read a YAML file, parsing each content once: the ladders take seconds in PyYAML and one command reads them
    several times. Keyed by the text, so an edited file is always parsed again.
"""

from __future__ import annotations

import copy
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

_MAX_FILES = 16


@lru_cache(maxsize=_MAX_FILES)
def _parse(text: str) -> Any:
    return yaml.safe_load(text)


def load_yaml(path: Path) -> Any:
    """Return the file's content; the caller owns the copy and may change it."""
    return copy.deepcopy(_parse(path.read_text(encoding="utf-8")))
