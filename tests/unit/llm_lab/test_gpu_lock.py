"""
Module: test_gpu_lock
Layer: tests
Purpose: The lab respects the GPU lock shared with the overnight loop and AssetLab.
Dependencies: llm_lab.gpu_lock
Used by: pytest
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from llm_lab.gpu_lock import GpuBusyError, gpu_lock


def _hold(path: Path, pid: int) -> None:
    path.mkdir()
    (path / "pid").write_text(f"{pid}\n", encoding="utf-8")
    (path / "owner").write_text("loop\n", encoding="utf-8")


def test_the_lock_is_held_inside_the_block_and_freed_after(tmp_path: Path) -> None:
    path = tmp_path / "gpu.lock"
    with gpu_lock(path):
        assert (path / "pid").read_text(encoding="utf-8").strip() == str(os.getpid())
    assert not path.exists()


def test_a_live_holder_is_named_and_left_alone(tmp_path: Path) -> None:
    path = tmp_path / "gpu.lock"
    _hold(path, 4242)
    with pytest.raises(GpuBusyError, match="loop"), gpu_lock(path, alive=lambda _: True):
        pytest.fail("entered while another process holds the GPU")
    assert (path / "pid").read_text(encoding="utf-8").strip() == "4242"


def test_a_dead_holder_is_replaced(tmp_path: Path) -> None:
    path = tmp_path / "gpu.lock"
    _hold(path, 4242)
    with gpu_lock(path, alive=lambda _: False):
        assert (path / "owner").read_text(encoding="utf-8").strip() == "llm-lab"


def test_losing_the_race_for_a_dead_lock_reports_busy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "gpu.lock"
    path.mkdir()
    (path / "pid").write_text("999\n", encoding="utf-8")
    # Another process clears and retakes the lock first, so ours is still there after the delete.
    monkeypatch.setattr("llm_lab.gpu_lock.shutil.rmtree", lambda *args, **kwargs: None)
    with pytest.raises(GpuBusyError), gpu_lock(path, alive=lambda pid: False):
        pass
