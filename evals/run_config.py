"""
Module: run_config
Layer: evals (eval harness — not part of src/)
Purpose: Frozen Pydantic v2 run-config model capturing exact reproducibility metadata
         for one eval generation run: LLM config, judge model, model digests, git state,
         golden-set version, harness version, and dialogue prompt hash.
Dependencies: pydantic, subprocess, logging, pathlib, yaml, judge_config, engine_adapter,
              _run_config_hashing (evals/).
Used by: evals/eval_records.py (EVAL-P1.3), evals/generate_runner.py (EVAL-P1.4).

Note: ``seed`` is recorded and is real (EVAL-P20.0 / DEC-176, reversing the ``seed``-absent
half of DEC-146). LLMGenerateProtocol now carries an optional ``seed`` on generate/
generate_structured/stream; ollama_adapter.py sets ``options.seed``; and the dialogue engine
forwards the value from its llm_config.yaml — the same file this module reads temperature,
top_p and max_tokens from, so the recorded seed is exactly as trustworthy as those. DEC-146
was right that claiming a seed the adapter never sets is dishonest; this makes the claim true
rather than removing it. A seed is not a bit-identical guarantee across differing
model/quantisation/driver, which is why ``generation_model_digest`` and ``ollama_version``
are recorded alongside it. Retrieved context is an approximation from
GET /v1/admin/debug/retrieval which re-runs retrieval with session_turns=[] — also noted per
EVAL-P1 constraint.
"""

from __future__ import annotations

import logging
import os
import subprocess
from pathlib import Path
from typing import Any, Callable

import yaml
from pydantic import BaseModel, ConfigDict

import judge_config as _judge_config
from _run_config_corpus import corpus_fields
from _run_config_hashing import (
    ENGINE_PROMPT_DIRS,
    GoldenSetVersionError,
    check_per_engine_hash_staleness,
    hash_dialogue_prompts as _hash_dialogue_prompts,
    resolve_engine_hashes,
    resolve_case_set_version,
    resolve_golden_set_version,
    resolve_harness_version,
)

_REPO_ROOT = Path(__file__).resolve().parents[1]
_logger = logging.getLogger(__name__)
_DIALOGUE_LLM_CONFIG = (
    _REPO_ROOT / "src" / "npc_engine" / "engines" / "dialogue" / "llm_config.yaml"
)
_CASES_DIR = _REPO_ROOT / "evals" / "cases"

_LLM_KEY = "llm"
_PROMPT_KEY = "prompt"
_MODEL_KEY = "model"
_TEMPERATURE_KEY = "temperature"
_TOP_P_KEY = "top_p"
_MAX_TOKENS_KEY = "max_tokens"
_SEED_KEY = "seed"
_VERSION_KEY = "version"

_DEFAULT_RETRIEVAL_PROFILE = "default"
_ENGINE_BASE_URL_ENV = "EVAL_BASE_URL"
_DEFAULT_ENGINE_BASE_URL = "http://localhost:8000"
_EVAL_PROMPTS_DIR = _REPO_ROOT / "prompts" / "eval"
_MATCHERS_FILE = _REPO_ROOT / "evals" / "matchers.py"
_DIALOGUE_PROMPTS_DIR = _REPO_ROOT / "src" / "npc_engine" / "prompts"

UNKNOWN_DIGEST: str = "UNKNOWN_DIGEST"
"""Sentinel recorded when no digest injector is provided and no backend is reachable.

Distinct from None: None means the field was never populated (old rows); UNKNOWN_DIGEST
means the digest was explicitly not fetched — a deliberate choice, not a silent omission.
Production callers (generate_runner, paired_arms) inject engine_adapter.fetch_model_digest
explicitly; this sentinel is reached only when no injector is provided (unit tests, CI
without Ollama). See DEC-295.
"""

# Re-export for callers that import from run_config (e.g. test_run_config.py).
__all__ = [
    "GoldenSetVersionError",
    "ModelDigestUnavailableError",
    "RunConfig",
    "UNKNOWN_DIGEST",
    "resolve_golden_set_version",
    "resolve_run_config",
    "warn_on_stale_prompt_hashes",
]


def effective_generation_temperature(*, configured: float) -> float:
    """Return the temperature a dialogue generation actually runs at.

    ``configured`` is what llm_config.yaml declares. It is not what runs: dialogue reaches
    the backend only through ``generate_structured``, which carries no temperature argument
    in LLMStructuredProtocol, so the adapter substitutes STRUCTURED_OUTPUT_TEMPERATURE.
    Recording the declared value describes a run that did not happen.

    Args:
        configured: The temperature declared in the engine's llm_config.yaml.
    Returns:
        The temperature the structured path actually used.
    """
    import engine_adapter as _engine_adapter

    del configured  # Recorded separately; kept in the signature to document the difference.
    # float() is not redundant: ISSUE-289 leaves intra-evals imports Any-typed to mypy.
    return float(_engine_adapter.structured_output_temperature())


class ModelDigestUnavailableError(RuntimeError):
    """Raised when Ollama could not be probed for a model's content digest.

    A digest is the only field that distinguishes two runs of the same model tag
    across a re-pull or a quantisation change, so a run recorded with a ``None``
    digest is not attributable to a model — it merely names one. Prior behaviour
    silently recorded ``None`` and CI published the unattributable result (R2.1).
    Fatal everywhere, not only when publishing: a local run that cannot identify
    its model produces numbers nobody can reproduce either.

    Follows the local-typed-error idiom of ``JudgeModelCollisionError``
    (judge_config.py) — evals/ does not depend on src/npc_engine/utils/errors.py.
    """

    def __init__(self, role: str, model: str, ollama_url: str) -> None:
        self.role = role
        self.model = model
        self.ollama_url = ollama_url
        super().__init__(
            f"No content digest for the {role} model {model!r} from {ollama_url}. "
            f"Ollama is unreachable or does not know the model; a run recorded "
            f"without a digest is not attributable. Start Ollama and pull the "
            f"model, or inject an explicit digest fetcher."
        )


def _sentinel_digest(model: str, ollama_url: str) -> str:
    """Return UNKNOWN_DIGEST when no digest injector is provided (no network call).

    Used as the default for fetch_generation_digest and fetch_judge_digest in
    resolve_run_config. Production callers inject engine_adapter.fetch_model_digest
    explicitly; this sentinel is the no-network fallback for unit tests and CI
    contexts where Ollama is not present. See DEC-295.

    Args:
        model: Ollama model tag (ignored — no call is made).
        ollama_url: Ollama base URL (ignored — no call is made).
    Returns:
        UNKNOWN_DIGEST sentinel string.
    """
    return UNKNOWN_DIGEST


def _require_digest(
    role: str,
    model: str,
    ollama_url: str,
    fetch: Callable[[str, str], str | None],
) -> str:
    """Fetch a model digest, raising rather than returning None.

    Args:
        role: 'generation' or 'judge' — names the model in the error message.
        model: Ollama model tag.
        ollama_url: Ollama base URL passed to the fetcher.
        fetch: Callable(model, url) -> digest or None.
    Returns:
        The non-empty digest string.
    Raises:
        ModelDigestUnavailableError: If the fetcher returns None.
    """
    digest = fetch(model, ollama_url)
    if digest is None:
        raise ModelDigestUnavailableError(role=role, model=model, ollama_url=ollama_url)
    return digest


class RunConfig(BaseModel):
    """Exact reproducibility snapshot for one eval generation run.

    Frozen so instances are immutable once created — safe to embed in TranscriptFile.

    Attributes:
        prompt_version: Dialogue prompt version from engines/dialogue/llm_config.yaml
            (string-coerced so it remains stable when the YAML value is non-integer).
        generation_model: LLM model tag used for generation (e.g. 'qwen2.5:7b').
        generation_model_digest: Ollama content digest for generation_model (from
            /api/show). None when Ollama is unreachable at config resolution time.
        temperature: Sampling temperature the generation actually ran at. NOT the value in
            llm_config.yaml: dialogue reaches the backend only through generate_structured,
            which takes no temperature argument, so the adapter substitutes
            STRUCTURED_OUTPUT_TEMPERATURE. Runs recorded before this was corrected carry the
            declared 0.15 rather than the 0.1 that ran — see DEC-273.
        top_p: Top-p nucleus sampling parameter from llm_config.yaml.
        max_tokens: Maximum token budget per generation from llm_config.yaml.
        seed: Deterministic sampling seed from llm_config.yaml, forwarded by the dialogue
            engine to the adapter's options.seed. None for runs generated before EVAL-P20.0
            (and for any engine that does not set one), which is why it defaults — the
            committed pre-seed artifact k3_73e6c36 must keep loading.
        judge_model: LLM model tag used for judging (must differ from generation_model,
            enforced by judge_config.resolve_judge_model()).
        judge_model_digest: Ollama content digest for judge_model (from /api/show).
            None when Ollama is unreachable at config resolution time.
        judge_temperature: Sampling temperature used by the binary judge, read from
            judge_config.resolve_judge_temperature() — the same call matchers.py
            makes for its Ollama request options, so this field can never drift from
            what the judge actually ran with.
        ollama_version: Ollama server version string (from /api/version).
            None when Ollama is unreachable at config resolution time.
        retrieval_profile: Named retrieval configuration applied during generation, and
            the arm identity of a paired run. Wired as of DEC-194: it is sent per turn
            on /v1/dialogue and resolved strictly engine-side, so a run cannot record a
            profile it did not use. Identical across every other field between the arms
            of one paired run (paired_arms._arm_config), which is what lets compare.py
            attribute a delta to it.
        git_sha: Short (7-char) git commit hash at the time resolve_run_config() ran.
        golden_set_version: First 12 hex chars of a SHA-256 digest over sorted case file
            names and bytes — changes on any content edit, stable across mtime-only changes.
        harness_version: First 12 hex chars of a SHA-256 digest covering the eval
            instrument: prompts/eval/*.yaml judge criteria and evals/matchers.py (which
            encodes judge sampling options). T16.3: case files are no longer included —
            they are tracked by case_set_version so editing a case does not orphan every
            prior run. Two runs are comparable when their harness_version values match.
        case_set_version: First 12 hex chars of a SHA-256 digest over recursive
            .yaml case files under evals/cases/. Changes on any case edit; does NOT
            affect ComparabilityKey or baseline selection (case-set drift is handled
            by compare.py's case-intersection refusal).
        dialogue_prompt_hash: First 12 hex chars of a SHA-256 digest over all YAML files
            under src/npc_engine/prompts/ — changes when any runtime LLM prompt changes.
        corpus_item_count: Entries the vector store held when this run started. None
            means the engine could not be asked, which is DELIBERATELY distinct from 0.
        corpus_embedding_model: Model that produced the stored vectors.
        corpus_embedding_dim: Stored vector width.
        corpus_sha: Digest over corpus MEMBERSHIP. Two arms with the same sha retrieved
            from the same set of nodes; a changed sha means they are not comparable, and
            a P10 gate can assert the corpus did not move between a run's first turn and
            its last. All four default so the committed pre-P8 generations keep loading.
        engine_build_sha: The BUILD_SHA the running engine image reported at
            GET /health data.version (T16.4 / DEC-294). None when the engine was
            unreachable at config-resolution time — non-fatal, does not block the run.
            Defaults to None so runs generated before T16.4 still load. The two fields
            differing from git_sha is the stale-image signal.
        npc_engine_hash: Tolerant reader for the monolithic hash deleted by T31.3b (DEC-334). Field kept so older generation records still load; new runs always leave it empty.
        dialogue_hash: Per-engine hash (DEC-334) over prompts/dialogue/, the moderation
            content ceiling it also reads, and llm_config prompt.version (DEC-307).
            Every <engine>_hash covers all that engine's prompt inputs
            (_run_config_hashing.resolve_engine_hashes). '' on older runs.
        gossip_hash: Per-engine hash for prompts/gossip/. '' on older runs.
        chapter_hash: Per-engine hash for prompts/chapter/. '' on older runs.
        memory_consolidation_hash: Per-engine hash for prompts/memory_consolidation/.
        proactive_hash: Per-engine hash for prompts/proactive/. '' on older runs.
        quest_generation_hash: Per-engine hash for prompts/quest_generation/.
        warmup_hash: Per-engine hash for prompts/warmup/. '' on older runs.

    The ``seed`` field is honest as of EVAL-P20.0 (DEC-176): the protocol carries an
    optional seed, ollama_adapter.py sets ``options.seed``, and the dialogue engine forwards
    the llm_config.yaml value on every structured call. Two runs at the same seed with the
    same harness_version reproduce text, which is what lets human labels survive a
    regeneration. This reverses only the ``seed``-absent half of DEC-146; DEC-146's
    objection — that a recorded seed the adapter never sets is a lie — stands, and is
    answered by making the seed real rather than by dropping the field.
    """

    model_config = ConfigDict(frozen=True)

    prompt_version: str
    generation_model: str
    generation_model_digest: str | None = None
    temperature: float
    top_p: float
    max_tokens: int
    seed: int | None = None
    judge_model: str
    judge_model_digest: str | None = None
    judge_temperature: float = _judge_config.DEFAULT_JUDGE_TEMPERATURE
    ollama_version: str | None = None
    retrieval_profile: str
    git_sha: str
    golden_set_version: str
    harness_version: str
    case_set_version: str = ""
    dialogue_prompt_hash: str = ""
    corpus_item_count: int | None = None
    corpus_embedding_model: str = ""
    corpus_embedding_dim: int | None = None
    corpus_sha: str = ""
    engine_build_sha: str | None = None
    npc_engine_hash: str = ""
    dialogue_hash: str = ""
    gossip_hash: str = ""
    chapter_hash: str = ""
    memory_consolidation_hash: str = ""
    proactive_hash: str = ""
    quest_generation_hash: str = ""
    warmup_hash: str = ""


def _read_llm_config(config_path: Path) -> dict[str, Any]:
    """Parse an engine llm_config.yaml and return its raw dict.

    Args:
        config_path: Path to the YAML file.
    Returns:
        Parsed YAML dict (never None — missing file raises before this returns).
    Raises:
        FileNotFoundError: If config_path does not exist.
    """
    with config_path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def warn_on_stale_prompt_hashes(config: RunConfig) -> set[str]:
    """Warn for each engine whose stored prompt hash no longer matches the prompt tree.

    Called when a stored run is loaded (eval_records.read_transcript), so a run scored or
    compared after one engine's prompt changed says which engine it no longer represents.
    Hashes are stamped per run, not per case (DEC-334, amended 2026-11-26). Informational
    only: nothing is refused, and empty hashes (runs before DEC-334) never warn.

    Args:
        config: The stored run's RunConfig.
    Returns:
        Names of the stale engines.
    """
    current_version = str(_read_llm_config(_DIALOGUE_LLM_CONFIG)[_PROMPT_KEY][_VERSION_KEY])
    stored = {engine: str(getattr(config, f"{engine}_hash")) for engine in ENGINE_PROMPT_DIRS}
    return check_per_engine_hash_staleness(
        stored, _DIALOGUE_PROMPTS_DIR, dialogue_prompt_version=current_version
    )


def _resolve_git_sha() -> str:
    """Return the short (7-char) HEAD commit hash via subprocess.

    The width is pinned with `--short=7` rather than left to bare `--short`. With
    `core.abbrev` unset, git auto-scales the abbreviation with the repository's object
    count, so bare `--short` began returning 8 characters once this repo grew past git's
    threshold — breaking the 7-char contract documented here and, worse, letting the same
    commit record two different `git_sha` values depending on when it was resolved. These
    configs are compared across runs, and a field that drifts with repository size is not
    an identity. Seven characters remain unambiguous in this repository; should they ever
    collide, widen this deliberately rather than restoring the auto-scaling behaviour.

    Returns:
        7-character hex SHA string.
    Raises:
        RuntimeError: If git is unavailable or the working tree is not a repository.
    """
    result = subprocess.run(
        ["git", "rev-parse", "--short=7", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def resolve_run_config(
    *,
    retrieval_profile: str = _DEFAULT_RETRIEVAL_PROFILE,
    cases_dir: Path | None = None,
    config_path: Path | None = None,
    prompts_eval_dir: Path | None = None,
    matchers_path: Path | None = None,
    dialogue_prompts_dir: Path | None = None,
    fetch_generation_digest: Callable[[str, str], str | None] | None = None,
    fetch_judge_digest: Callable[[str, str], str | None] | None = None,
    fetch_ollama_version_fn: Callable[[str], str | None] | None = None,
    judge_temperature: float | None = None,
    fetch_corpus_fingerprint: Callable[[], dict[str, Any] | None] | None = None,
    fetch_build_sha_fn: Callable[[], str | None] | None = None,
) -> RunConfig:
    """Build a RunConfig from live engine config, git state, and judge resolution.

    Reads llm_config.yaml for generation parameters (model, temperature, top_p,
    max_tokens, prompt version); calls git for the commit SHA; calls
    judge_config.resolve_judge_model() for the judge model; computes
    golden_set_version from case file content and harness_version from all
    comparability inputs (cases, judge prompts, matchers); probes Ollama for model
    digests and server version.

    Args:
        retrieval_profile: Named retrieval configuration; defaults to 'default'.
        cases_dir: Directory of eval case files; defaults to evals/cases/.
        config_path: Override path to the dialogue llm_config.yaml (for testing).
        prompts_eval_dir: Override path to judge prompt .yaml directory (for testing);
            defaults to prompts/eval/ relative to the repo root.
        matchers_path: Override path to evals/matchers.py (for testing).
        dialogue_prompts_dir: Override path to runtime prompt tree (for testing);
            defaults to src/npc_engine/prompts/.
        fetch_generation_digest: Callable(model, url) -> digest; defaults to
            _sentinel_digest (returns UNKNOWN_DIGEST, no network call). Production
            callers inject engine_adapter.fetch_model_digest explicitly. An explicit
            injector returning None raises ModelDigestUnavailableError (R2.1). See
            DEC-295.
        fetch_judge_digest: Callable(model, url) -> digest; defaults to
            _sentinel_digest (returns UNKNOWN_DIGEST, no network call). Production
            callers inject engine_adapter.fetch_model_digest explicitly. An explicit
            injector returning None raises ModelDigestUnavailableError (R2.1). See
            DEC-295.
        fetch_ollama_version_fn: Callable(url) -> version; defaults to a no-op
            returning None (no network call). Production callers inject
            engine_adapter.fetch_ollama_version explicitly. See DEC-295.
        judge_temperature: Sampling temperature used by the binary judge; defaults to
            judge_config.resolve_judge_temperature() — the same value matchers.py
            uses for its Ollama request options, so the two can never drift apart.
            Injectable for tests.
        fetch_corpus_fingerprint: Callable() -> the vector store's identity dict, or None
            when the engine is unreachable. Defaults to a probe of
            GET /v1/admin/debug/vector-store. Injectable for tests.
        fetch_build_sha_fn: Callable() -> the engine's build SHA string from
            GET /health data.version, or None when unreachable. Defaults to a probe
            of the engine at EVAL_BASE_URL. Non-fatal: None records unknown, not missing.
            Injectable for tests. See DEC-294.
    Returns:
        Frozen RunConfig instance.
    Raises:
        JudgeModelCollisionError: If the resolved judge model equals the generation model.
        ModelDigestUnavailableError: If either *explicit* digest fetcher returns None
            (R2.1). The default sentinel never returns None; only an explicitly-injected
            fetcher that returns None triggers this. See DEC-295.
        GoldenSetVersionError: If cases_dir is empty or missing.
        RuntimeError: If git rev-parse fails.
        FileNotFoundError: If llm_config.yaml or matchers_path cannot be found.
        KeyError: If llm_config.yaml is missing required keys (llm.model, etc.).
    """
    import engine_adapter as _engine_adapter

    path = config_path or _DIALOGUE_LLM_CONFIG
    data = _read_llm_config(path)
    llm = data[_LLM_KEY]
    prompt = data[_PROMPT_KEY]

    generation_model = str(llm[_MODEL_KEY])
    judge_model = _judge_config.resolve_judge_model()
    ollama_url = _judge_config.resolve_judge_url()
    resolved_judge_temperature = (
        judge_temperature
        if judge_temperature is not None
        else _judge_config.resolve_judge_temperature()
    )

    gen_digest_fn = (
        fetch_generation_digest if fetch_generation_digest is not None else _sentinel_digest
    )
    judge_digest_fn = (
        fetch_judge_digest if fetch_judge_digest is not None else _sentinel_digest
    )
    version_fn = (
        fetch_ollama_version_fn
        if fetch_ollama_version_fn is not None
        else lambda _u: None
    )
    _engine_base_url = os.environ.get(_ENGINE_BASE_URL_ENV, _DEFAULT_ENGINE_BASE_URL)
    _api_key = os.environ.get("API_KEY_SECRET", "")
    build_sha_fn = fetch_build_sha_fn or (
        lambda: _engine_adapter.fetch_build_sha(_engine_base_url, _api_key)
    )

    generation_model_digest = _require_digest(
        "generation", generation_model, ollama_url, gen_digest_fn
    )
    judge_model_digest = _require_digest("judge", judge_model, ollama_url, judge_digest_fn)

    resolved_cases_dir = cases_dir or _CASES_DIR
    resolved_prompts_dir = dialogue_prompts_dir or _DIALOGUE_PROMPTS_DIR
    engine_hashes = resolve_engine_hashes(
        resolved_prompts_dir, dialogue_prompt_version=str(prompt[_VERSION_KEY])
    )

    return RunConfig(
        prompt_version=str(prompt[_VERSION_KEY]),
        generation_model=generation_model,
        generation_model_digest=generation_model_digest,
        temperature=effective_generation_temperature(configured=float(llm[_TEMPERATURE_KEY])),
        top_p=float(llm[_TOP_P_KEY]),
        max_tokens=int(llm[_MAX_TOKENS_KEY]),
        seed=llm.get(_SEED_KEY),
        judge_model=judge_model,
        judge_model_digest=judge_model_digest,
        judge_temperature=resolved_judge_temperature,
        ollama_version=version_fn(ollama_url),
        retrieval_profile=retrieval_profile,
        git_sha=_resolve_git_sha(),
        golden_set_version=resolve_golden_set_version(resolved_cases_dir),
        harness_version=resolve_harness_version(
            prompts_eval_dir=prompts_eval_dir or _EVAL_PROMPTS_DIR,
            matchers_path=matchers_path or _MATCHERS_FILE,
        ),
        case_set_version=resolve_case_set_version(resolved_cases_dir),
        dialogue_prompt_hash=_hash_dialogue_prompts(
            resolved_prompts_dir,
            prompt_version=str(prompt[_VERSION_KEY]),
        ),
        engine_build_sha=build_sha_fn(),
        dialogue_hash=engine_hashes["dialogue"],
        gossip_hash=engine_hashes["gossip"],
        chapter_hash=engine_hashes["chapter"],
        memory_consolidation_hash=engine_hashes["memory_consolidation"],
        proactive_hash=engine_hashes["proactive"],
        quest_generation_hash=engine_hashes["quest_generation"],
        warmup_hash=engine_hashes["warmup"],
        **corpus_fields(fetch_corpus_fingerprint),
    )
