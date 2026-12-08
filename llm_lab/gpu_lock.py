"""
Module: gpu_lock
Layer: tooling (llm_lab)
Purpose: Hold the GPU lock shared with the overnight loop and AssetLab, or refuse to start.
         Same path and format as scripts/loop_compat.sh (DEC-376).
Dependencies: contextlib, ctypes, os, shutil, sys, time, pathlib
Used by: llm_lab.__main__
"""

from __future__ import annotations

import ctypes
import os
import shutil
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

_OWNER = "llm-lab"
_PIDLESS_GRACE_SECONDS = 30.0
_STILL_ACTIVE = 259
_QUERY_LIMITED_INFORMATION = 0x1000


class GpuBusyError(RuntimeError):
    """Another live process holds the GPU."""


def default_lock_path() -> Path:
    """Return the lock path every repo on this machine uses.

    Returns:
        GPU_LOCK_DIR when set, else the shared folder under LOCALAPPDATA.
    """
    override = os.environ.get("GPU_LOCK_DIR")
    if override:
        return Path(override)
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "hackathons" / "gpu.lock"


def pid_alive(pid: int) -> bool:
    """Say whether a process is running.

    Args:
        pid: Operating-system process id.
    Returns:
        True when it is running.
    """
    if sys.platform != "win32":
        try:
            os.kill(pid, 0)
        except OSError:
            return False
        return True
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return False
    try:
        code = ctypes.c_ulong()
        return bool(kernel32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == _STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


@contextmanager
def gpu_lock(path: Path, alive: Callable[[int], bool] = pid_alive) -> Iterator[None]:
    """Hold the GPU lock for the block.

    Args:
        path: Lock directory.
        alive: Process check, replaceable in tests.
    Raises:
        GpuBusyError: If another live process holds the lock.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.mkdir()
    except FileExistsError:
        if not _is_stale(path, alive):
            raise GpuBusyError(f"GPU is in use by {_read(path / 'owner') or 'a starting process'}") from None
        shutil.rmtree(path, ignore_errors=True)
        try:
            path.mkdir()
        except FileExistsError:
            raise GpuBusyError("another process took the GPU first") from None
    (path / "pid").write_text(f"{os.getpid()}\n", encoding="utf-8")
    (path / "owner").write_text(f"{_OWNER}\n", encoding="utf-8")
    try:
        yield
    finally:
        if _read(path / "pid") == str(os.getpid()):
            shutil.rmtree(path, ignore_errors=True)


def _is_stale(path: Path, alive: Callable[[int], bool]) -> bool:
    pid = _read(path / "pid")
    if not pid.isdigit():
        return time.time() - path.stat().st_mtime >= _PIDLESS_GRACE_SECONDS
    return not alive(int(pid))


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8").strip() if path.exists() else ""
