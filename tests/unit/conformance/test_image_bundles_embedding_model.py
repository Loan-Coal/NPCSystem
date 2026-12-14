"""
Module: tests.unit.conformance.test_image_bundles_embedding_model
Layer: tests
Purpose: The app image contains the default embedding model, so a fresh container does not
         download it before /health can answer.
Dependencies: pathlib, re, npc_engine.config
Used by: make test (pytest discovery), make check via test-cov

Startup loads the encoder before the server accepts a request. The weights used to come from
Hugging Face on every fresh container: on 2026-12-14 that download took 67 s instead of 20 s,
/health came up after boot_check.py had given up, and a batch with no app change went red.

Static parse only: reads the Dockerfile, never invokes Docker.
"""

from __future__ import annotations

import re
from pathlib import Path

from npc_engine.config import Settings

_DOCKERFILE = Path(__file__).resolve().parents[3] / "Dockerfile"
_DOWNLOAD = re.compile(r"^RUN .*SentenceTransformer\(", re.M)


def _dockerfile() -> str:
    """Return the Dockerfile text."""
    return _DOCKERFILE.read_text(encoding="utf-8")


def test_image_downloads_the_default_embedding_model() -> None:
    default_model = Settings.model_fields["EMBEDDING_MODEL"].default
    baked = re.search(r"^ARG EMBEDDING_MODEL=(\S+)", _dockerfile(), re.M)
    assert baked, "Dockerfile does not name the embedding model it bundles"
    assert baked[1] == default_model
    assert _DOWNLOAD.search(_dockerfile()), "no RUN step downloads the embedding model"


def test_model_is_downloaded_as_the_runtime_user_and_before_the_source() -> None:
    text = _dockerfile()
    download = _DOWNLOAD.search(text)
    assert download, "no RUN step downloads the embedding model"
    assert "USER npcengine" in text[: download.start()], "the model lands in root's cache, not the app's"
    assert download.start() < text.index("src/ ./src/"), "every source change would download the model again"
