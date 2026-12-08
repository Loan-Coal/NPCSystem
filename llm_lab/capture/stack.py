"""
Module: stack
Layer: tooling (llm_lab)
Purpose: Start a throwaway engine and database for one capture, and always remove them.
Does NOT: touch the dev stack or the loop's eval stack; it has its own project name, ports and volume.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path

import httpx

from llm_lab.capture.capture_file import CaptureError

ROOT = Path(__file__).resolve().parents[2]
RECORDER_PORT = 11435
ENGINE_URL = "http://127.0.0.1:8002"
_ADMIN_URL = "http://127.0.0.1:8092"
_PROJECT = "npcsystem-lab"
_COMPOSE_FILES = ("docker-compose.yml", "docker-compose.freeze.yml", "llm_lab/capture/compose.yml")
# The two smaller worlds take one address and need admin routes; the admin port also serves the graph routes.
_SEEDS = {
    "demo_game.seeds.seed": ENGINE_URL,
    "demo_game.seeds.worlds.seed_village_world": _ADMIN_URL,
    "demo_game.seeds.worlds.seed_tavern_world": _ADMIN_URL,
}
# Everything that can reach the engine image, the worlds or the cases.
_CAPTURED_FILES = (".", ":!llm_lab", ":!tests", ":!planning", ":!docs")
_HEALTH_SECONDS = 180.0


def engine_sha() -> str:
    """Return the commit the engine will be built from.

    Returns:
        Short commit id.
    Raises:
        CaptureError: If the engine, worlds or cases have uncommitted changes, because the id would be wrong.
    """
    changed = _run(["git", "status", "--porcelain", "--", *_CAPTURED_FILES]).strip()
    if changed:
        raise CaptureError(f"commit these first, uncommitted changes would be captured under the wrong id:\n{changed}")
    return _run(["git", "rev-parse", "--short", "HEAD"]).strip()


def default_env_file() -> Path:
    """Return the main checkout's .env; worktrees do not have one.

    Returns:
        Path to the file, which may not exist.
    """
    return Path(_run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"]).strip()).parent / ".env"


def read_api_key(env_file: Path) -> str:
    """Read the engine's API key.

    Args:
        env_file: The engine's settings file.
    Returns:
        The key.
    Raises:
        CaptureError: If the file or the key is missing.
    """
    if not env_file.is_file():
        raise CaptureError(f"settings file not found: {env_file}")
    found = re.search(r"^API_KEY_SECRET=(.+)$", env_file.read_text(encoding="utf-8"), re.MULTILINE)
    if found is None:
        raise CaptureError(f"{env_file} has no API_KEY_SECRET")
    return found.group(1).strip().strip("\"'")


@contextmanager
def lab_stack(env_file: Path, sha: str) -> Iterator[None]:
    """Run a freshly seeded engine for the length of the block.

    Args:
        env_file: The engine's settings file.
        sha: Commit the engine must report.
    Raises:
        CaptureError: If the stack cannot start, or runs other code.
    """
    key = read_api_key(env_file)
    compose = ["docker", "compose", "--env-file", str(env_file), "-p", _PROJECT]
    compose += [part for name in _COMPOSE_FILES for part in ("-f", name)]
    env = {**os.environ, "LAB_ENV_FILE": env_file.as_posix(), "BUILD_SHA": sha}
    seed_env = {**os.environ, "NPC_ADMIN_URL": _ADMIN_URL, "NPC_API_KEY": key, "API_KEY_SECRET": key}
    _run([*compose, "down", "-v"], env)
    try:
        _run([*compose, "up", "-d", "--build"], env)
        _wait_for(sha)
        for module, url in _SEEDS.items():
            _run([sys.executable, "-m", module], {**seed_env, "NPC_BASE_URL": url})
        # The engine indexes the world for search at startup. Players are added later, so they stay out of it.
        _run([*compose, "restart", "app"], env)
        _wait_for(sha)
        yield
    finally:
        _run([*compose, "down", "-v"], env)


def _wait_for(sha: str) -> None:
    """Wait until the engine answers, then check which code it runs."""
    deadline = time.monotonic() + _HEALTH_SECONDS
    while time.monotonic() < deadline:
        try:
            response = httpx.get(f"{ENGINE_URL}/health", timeout=3.0)
        except httpx.HTTPError:
            time.sleep(2.0)
            continue
        if response.status_code == httpx.codes.OK:
            running = response.json()["data"]["version"]
            if running != sha:
                raise CaptureError(f"the engine runs {running}, expected {sha}")
            return
        time.sleep(2.0)
    raise CaptureError(f"the engine did not answer within {_HEALTH_SECONDS:.0f} s")


def _run(command: Sequence[str], env: Mapping[str, str] | None = None) -> str:
    """Run a command from the repo root and return its output; a failure carries the end of its error text."""
    result = subprocess.run(
        command, cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False
    )
    if result.returncode != 0:
        raise CaptureError(f"{' '.join(command[:3])} ... {command[-1]} failed:\n{(result.stderr or result.stdout)[-1500:]}")
    return result.stdout
