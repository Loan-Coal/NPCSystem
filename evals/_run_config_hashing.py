"""
Module: _run_config_hashing
Layer: evals (eval harness — not part of src/)
Purpose: Content-hash helpers for run_config — golden_set_version, harness_version,
         case_set_version, dialogue_prompt_hash, and per-engine prompt hashes.
         Extracted from run_config.py to keep that module within the 300-line limit
         (EVAL-P18.2).
         T16.3: harness_version covers only the instrument (matchers + prompts/eval/);
         case_set_version covers only the subject (evals/cases/).
         T20.1 (DEC-307): dialogue_prompt_hash covers exactly four inputs —
         dialogue/system_v1, dialogue/system_state_v1, moderation/content_ceiling_v1,
         and prompt.version — so editing an unrelated prompt YAML does not break
         comparability.
         T31.3a (DEC-334): per-engine hashes and staleness check.
         T31.3b (DEC-334): monolithic hash_all_prompts deleted; npc_engine_hash is a tolerant reader in RunConfig.
Dependencies: hashlib, logging, pathlib (stdlib only).
Used by: evals/run_config.py
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from typing import Mapping

_logger = logging.getLogger(__name__)

_GOLDEN_SET_HEX_CHARS = 12
_HARNESS_VERSION_HEX_CHARS = 12
_CASE_SET_VERSION_HEX_CHARS = 12
_DIALOGUE_PROMPT_HEX_CHARS = 12
_ENGINE_PROMPT_HEX_CHARS = 12
_CASE_YAML_GLOB = "*.yaml"

_DIALOGUE_PROMPT_INPUTS: tuple[Path, ...] = (
    Path("dialogue") / "system_v1.yaml",
    Path("dialogue") / "system_state_v1.yaml",
    Path("moderation") / "content_ceiling_v1.yaml",
)


class GoldenSetVersionError(ValueError):
    """Raised when golden_set_version cannot be computed due to an empty or missing cases dir."""

    def __init__(self, cases_dir: Path) -> None:
        """Initialise with the offending directory path."""
        super().__init__(
            f"Cannot compute golden_set_version: no case files found in {cases_dir!r}. "
            "Provide a directory containing at least one case file."
        )
        self.cases_dir = cases_dir


def resolve_golden_set_version(cases_dir: Path) -> str:
    """Compute a content-stable version hash from case file names and bytes.

    Hashes each file's name and byte content in sorted-name order with SHA-256.
    Returns the first 12 hex characters — stable across mtime changes, unstable
    across any content or naming edit.

    The retrieved context recorded in each GenerationRecord is an approximation
    (re-run from GET /v1/admin/debug/retrieval with session_turns=[]) — this hash
    describes what was in the case files, not what retrieval returned.

    Args:
        cases_dir: Directory containing eval case files.
    Returns:
        12-hex-char content hash string.
    Raises:
        GoldenSetVersionError: If cases_dir has no files (including missing dir).
    """
    try:
        files = sorted(
            (f for f in cases_dir.iterdir() if f.is_file()),
            key=lambda f: f.name,
        )
    except (FileNotFoundError, NotADirectoryError, OSError) as exc:
        _logger.warning("golden_set_version: cannot list %s: %s", cases_dir, exc)
        files = []

    if not files:
        raise GoldenSetVersionError(cases_dir)

    digest = hashlib.sha256()
    for f in files:
        digest.update(f.name.encode())
        digest.update(f.read_bytes())

    return digest.hexdigest()[:_GOLDEN_SET_HEX_CHARS]


def _feed_case_files(digest: "hashlib._Hash", cases_dir: Path) -> None:
    for f in sorted(
        (f for f in cases_dir.rglob(_CASE_YAML_GLOB) if f.is_file()),
        key=lambda p: str(p.relative_to(cases_dir)),
    ):
        digest.update(str(f.relative_to(cases_dir)).encode())
        digest.update(f.read_bytes())


def _feed_prompt_yamls(digest: "hashlib._Hash", prompts_eval_dir: Path) -> None:
    try:
        prompt_files = sorted(
            (f for f in prompts_eval_dir.glob(_CASE_YAML_GLOB) if f.is_file()),
            key=lambda f: f.name,
        )
    except (FileNotFoundError, OSError) as exc:
        _logger.warning("harness_version: cannot list %s: %s", prompts_eval_dir, exc)
        return
    for f in prompt_files:
        digest.update(f.name.encode())
        digest.update(f.read_bytes())


def resolve_case_set_version(cases_dir: Path) -> str:
    """Compute a content-stable version hash from the eval case files only.

    Hashes recursive .yaml case files under cases_dir in sorted path order.
    Changing, adding, or removing a case file changes this hash; changing the
    instrument (matchers.py or prompts/eval/) does not.

    T16.3: split from resolve_harness_version so a case edit does not orphan
    every prior run. ComparabilityKey keys on the instrument (harness_version),
    not on the subject (case_set_version) — case drift is already handled by
    compare.py's case-intersection refusal.

    Args:
        cases_dir: Root directory of eval cases; .yaml files discovered recursively.
    Returns:
        12-hex-char content hash string, or '' when cases_dir is empty or missing.
    """
    digest = hashlib.sha256()
    _feed_case_files(digest, cases_dir)
    return digest.hexdigest()[:_CASE_SET_VERSION_HEX_CHARS]


def resolve_harness_version(
    *,
    prompts_eval_dir: Path,
    matchers_path: Path,
) -> str:
    """Compute a content-stable harness version covering the eval instrument only.

    Hashes judge prompt .yaml files and matchers.py. Case files are excluded
    (T16.3): they are tracked separately by resolve_case_set_version so editing
    a case no longer orphans every prior run.

    Args:
        prompts_eval_dir: Directory containing judge criteria .yaml files.
        matchers_path: Path to evals/matchers.py (encodes judge sampling options).
    Returns:
        12-hex-char content hash string.
    Raises:
        FileNotFoundError: If matchers_path does not exist.
    """
    digest = hashlib.sha256()
    _feed_prompt_yamls(digest, prompts_eval_dir)
    digest.update(matchers_path.read_bytes())
    return digest.hexdigest()[:_HARNESS_VERSION_HEX_CHARS]


def hash_dialogue_prompts(prompts_dir: Path, *, prompt_version: str) -> str:
    """Hash exactly the four dialogue-prompt inputs (DEC-307).

    Covers: dialogue/system_v1.yaml, dialogue/system_state_v1.yaml,
    moderation/content_ceiling_v1.yaml, and the prompt.version string from
    llm_config.yaml.  Editing any other YAML under prompts_dir does not change
    this hash, preserving run comparability across unrelated prompt edits.

    Args:
        prompts_dir: Root of the runtime prompt tree (src/npc_engine/prompts/).
        prompt_version: The ``prompt.version`` value from llm_config.yaml.
    Returns:
        12-hex-char content hash, or '' if any designated file is unreadable.
    """
    digest = hashlib.sha256()
    for rel in _DIALOGUE_PROMPT_INPUTS:
        p = prompts_dir / rel
        try:
            digest.update(str(rel).encode())
            digest.update(p.read_bytes())
        except (FileNotFoundError, OSError) as exc:
            _logger.warning("dialogue_prompt_hash: cannot read %s: %s", p, exc)
            return ""
    digest.update(b"prompt.version:")
    digest.update(prompt_version.encode())
    return digest.hexdigest()[:_DIALOGUE_PROMPT_HEX_CHARS]


ENGINE_PROMPT_DIRS: tuple[str, ...] = (
    "dialogue",
    "gossip",
    "chapter",
    "memory_consolidation",
    "proactive",
    "quest_generation",
    "warmup",
)
"""Engine prompt subdirectories of src/npc_engine/prompts/; RunConfig stamps <name>_hash for each."""

_ENGINE_EXTRA_PROMPT_INPUTS: dict[str, tuple[Path, ...]] = {
    "dialogue": (Path("moderation") / "content_ceiling_v1.yaml",),
}
"""Prompt files an engine reads from OUTSIDE its own subdirectory, relative to prompts/.

Audited 2026-11-26 by grepping every prompt-path constant in src/: only the dialogue
prompt builder reads across (prompt_builder.py loads the moderation content ceiling).
moderation/ has no engine of its own, so this is the only hash it feeds. A new
cross-directory read is a new entry here, or the engine's runs will not go stale on it.
"""

_VERSIONED_ENGINE = "dialogue"
"""The one engine whose llm_config prompt.version reaches the model (build_prompt embeds it)."""

_PROMPT_VERSION_SALT = b"prompt.version:"


def _engine_input_paths(prompts_dir: Path, engine: str) -> list[Path]:
    own = (prompts_dir / engine).rglob(_CASE_YAML_GLOB)
    rels = [f.relative_to(prompts_dir) for f in own if f.is_file()]
    return sorted(rels + list(_ENGINE_EXTRA_PROMPT_INPUTS.get(engine, ())), key=Path.as_posix)


def _hash_engine_prompts(prompts_dir: Path, engine: str, prompt_version: str) -> str:
    """Hash one engine's prompt inputs; '' when it has none or one is unreadable.

    Paths are fed as POSIX strings so the same tree hashes identically on every OS.
    """
    rels = _engine_input_paths(prompts_dir, engine)
    if not rels:
        return ""
    digest = hashlib.sha256()
    for rel in rels:
        try:
            content = (prompts_dir / rel).read_bytes()
        except OSError as exc:
            _logger.warning("engine_prompt_hash: engine=%s cannot read %s: %s", engine, rel, exc)
            return ""
        digest.update(rel.as_posix().encode())
        digest.update(content)
    if prompt_version:
        digest.update(_PROMPT_VERSION_SALT)
        digest.update(prompt_version.encode())
    return digest.hexdigest()[:_ENGINE_PROMPT_HEX_CHARS]


def resolve_engine_hashes(prompts_dir: Path, *, dialogue_prompt_version: str) -> dict[str, str]:
    """Hash every prompt input of every engine, one hash per engine (DEC-334, amended).

    Each hash covers the engine's own prompts/<engine>/**/*.yaml, the files it reads from
    other prompt directories (_ENGINE_EXTRA_PROMPT_INPUTS), and — for dialogue only — the
    llm_config prompt.version string, which build_prompt puts into the prompt text (DEC-307).

    Args:
        prompts_dir: Root of the runtime prompt tree (src/npc_engine/prompts/).
        dialogue_prompt_version: The dialogue llm_config.yaml ``prompt.version`` value.
    Returns:
        Mapping of engine name (ENGINE_PROMPT_DIRS) to a 12-hex-char hash, or '' when the
        engine has no prompt files or one of its inputs is unreadable.
    """
    return {
        engine: _hash_engine_prompts(
            prompts_dir,
            engine,
            dialogue_prompt_version if engine == _VERSIONED_ENGINE else "",
        )
        for engine in ENGINE_PROMPT_DIRS
    }


def check_per_engine_hash_staleness(
    engine_hashes: Mapping[str, str],
    prompts_dir: Path,
    *,
    dialogue_prompt_version: str,
) -> set[str]:
    """Return the engines whose stored hash no longer matches the prompt tree, warning per engine.

    An empty stored or current hash means unknown, not stale, so runs recorded before
    DEC-334 never warn.

    Args:
        engine_hashes: Stored hashes keyed by engine name, as stamped by resolve_engine_hashes.
        prompts_dir: Root of the runtime prompt tree to compare against.
        dialogue_prompt_version: The current dialogue llm_config.yaml ``prompt.version``.
    Returns:
        Names of the stale engines (empty when every known hash still matches).
    """
    current = resolve_engine_hashes(prompts_dir, dialogue_prompt_version=dialogue_prompt_version)
    stale = {
        engine
        for engine, stored in engine_hashes.items()
        if stored and current.get(engine) and current[engine] != stored
    }
    for engine in sorted(stale):
        _logger.warning(
            "per_engine_prompt_hash stale: engine=%s stored=%s current=%s; "
            "rerun generation to refresh comparability",
            engine, engine_hashes[engine], current[engine],
        )
    return stale
