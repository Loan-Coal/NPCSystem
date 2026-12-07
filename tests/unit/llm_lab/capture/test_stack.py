"""
Module: test_stack
Layer: tests
Purpose: The capture stack is separate from every other stack, and is removed even after a failure.
"""

from __future__ import annotations

import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import httpx
import pytest

from llm_lab.capture import stack
from llm_lab.capture.capture_file import CaptureError


@pytest.fixture()
def env_file(tmp_path: Path) -> Path:
    path = tmp_path / ".env"
    path.write_text("NEO4J_PASSWORD=x\nAPI_KEY_SECRET=secret-key\n", encoding="utf-8")
    return path


@pytest.fixture()
def commands(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Record commands instead of running them; /health always reports abc1234."""
    ran: list[list[str]] = []

    def run(command: Sequence[str], **_: Any) -> subprocess.CompletedProcess[str]:
        ran.append(list(command))
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr(stack.subprocess, "run", run)
    monkeypatch.setattr(stack.httpx, "get", lambda *_, **__: httpx.Response(200, json={"data": {"version": "abc1234"}}))
    return ran


def test_the_stack_is_its_own_project_and_is_removed_afterwards(env_file: Path, commands: list[list[str]]) -> None:
    with stack.lab_stack(env_file, "abc1234"):
        pass
    docker = [command for command in commands if command[0] == "docker"]
    assert all(command[command.index("-p") + 1] == "npcsystem-lab" for command in docker)
    assert [command[-2:] for command in docker] == [["down", "-v"], ["-d", "--build"], ["restart", "app"], ["down", "-v"]]


def test_the_stack_is_removed_when_the_capture_fails(env_file: Path, commands: list[list[str]]) -> None:
    with pytest.raises(CaptureError), stack.lab_stack(env_file, "abc1234"):
        raise CaptureError("boom")
    assert commands[-1][-2:] == ["down", "-v"]


def test_worlds_are_seeded_before_the_restart_that_indexes_them(env_file: Path, commands: list[list[str]]) -> None:
    with stack.lab_stack(env_file, "abc1234"):
        pass
    names = ["seed" if "demo_game.seeds" in " ".join(command) else command[-2] for command in commands]
    assert names == ["down", "-d", "seed", "seed", "seed", "restart", "down"]


def test_worlds_that_need_admin_routes_are_seeded_through_the_admin_port(
    env_file: Path, monkeypatch: pytest.MonkeyPatch, commands: list[list[str]]
) -> None:
    urls: dict[str, str] = {}

    def run(command: Sequence[str], env: dict[str, str] | None = None, **_: Any) -> subprocess.CompletedProcess[str]:
        if "demo_game.seeds" in command[-1] and env is not None:
            urls[command[-1].rsplit(".", 1)[-1]] = env["NPC_BASE_URL"]
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr(stack.subprocess, "run", run)
    with stack.lab_stack(env_file, "abc1234"):
        pass
    public, admin = "http://127.0.0.1:8002", "http://127.0.0.1:8092"
    assert urls == {"seed": public, "seed_village_world": admin, "seed_tavern_world": admin}


def test_the_api_key_is_never_on_a_command_line(env_file: Path, commands: list[list[str]]) -> None:
    with stack.lab_stack(env_file, "abc1234"):
        pass
    assert not [command for command in commands if "secret-key" in " ".join(command)]


def test_an_engine_built_from_other_code_is_refused(env_file: Path, commands: list[list[str]]) -> None:
    with pytest.raises(CaptureError, match="abc1234"), stack.lab_stack(env_file, "fffffff"):
        pytest.fail("entered with the wrong engine")
    assert commands[-1][-2:] == ["down", "-v"]


def test_a_missing_env_file_is_refused_before_docker_starts(tmp_path: Path, commands: list[list[str]]) -> None:
    with pytest.raises(CaptureError, match="not found"), stack.lab_stack(tmp_path / ".env", "abc1234"):
        pytest.fail("entered without settings")
    assert commands == []


def test_an_env_file_without_a_key_is_refused(tmp_path: Path) -> None:
    path = tmp_path / ".env"
    path.write_text("NEO4J_PASSWORD=x\n", encoding="utf-8")
    with pytest.raises(CaptureError, match="API_KEY_SECRET"):
        stack.read_api_key(path)


def test_uncommitted_engine_changes_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    result = subprocess.CompletedProcess([], 0, stdout=" M src/npc_engine/config.py\n", stderr="")
    monkeypatch.setattr(stack.subprocess, "run", lambda *_, **__: result)
    with pytest.raises(CaptureError, match="uncommitted"):
        stack.engine_sha()
