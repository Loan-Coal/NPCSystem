"""
Module: tests.unit.conformance.test_image_bundles_embedding_model
Layer: tests
Purpose: The app image contains the embedding and reranker models, so a fresh container downloads
         neither before /health can answer nor during a player's request.
Dependencies: pathlib, re, npc_engine.config, npc_engine.retrieval.embedding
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
from npc_engine.retrieval.embedding import cross_encoder_reranker

_DOCKERFILE = Path(__file__).resolve().parents[3] / "Dockerfile"
_DOWNLOAD = re.compile(r"^RUN .*SentenceTransformer\(", re.M)
_RERANKER_DOWNLOAD = re.compile(r"^RUN .*CrossEncoder\(", re.M)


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


def test_image_downloads_the_reranker_model() -> None:
    baked = re.search(r"^ARG RERANKER_MODEL=(\S+)", _dockerfile(), re.M)
    assert baked, "Dockerfile does not name the reranker model it bundles"
    assert baked[1] == cross_encoder_reranker._MODEL_NAME


def test_reranker_is_downloaded_as_the_runtime_user_and_before_the_source() -> None:
    text = _dockerfile()
    download = _RERANKER_DOWNLOAD.search(text)
    assert download, "no RUN step downloads the reranker model"
    assert "USER npcengine" in text[: download.start()], "the model lands in root's cache, not the app's"
    assert download.start() < text.index("src/ ./src/"), "every source change would download the model again"


def test_image_uses_its_bundled_models_without_asking_hugging_face() -> None:
    text = _dockerfile()
    offline = re.search(r"^ENV HF_HUB_OFFLINE=1$", text, re.M)
    assert offline, "every boot asks Hugging Face for updates, and retries when it does not answer"
    for step in (_DOWNLOAD, _RERANKER_DOWNLOAD):
        download = step.search(text)
        assert download and download.start() < offline.start(), "offline mode would stop the build's download"
