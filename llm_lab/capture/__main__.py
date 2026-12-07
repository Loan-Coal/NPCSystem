"""
Module: __main__
Layer: tooling (llm_lab)
Purpose: One command that starts the capture stack, records every eval case's prompt, saves them and cleans up.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path

import httpx

from llm_lab.capture.capture_file import CaptureError, build_capture, write_capture
from llm_lab.capture.drive import capture_cases, load_cases
from llm_lab.capture.recorder import Recorder, serve
from llm_lab.capture.stack import (
    ENGINE_URL,
    RECORDER_PORT,
    ROOT,
    default_env_file,
    engine_sha,
    lab_stack,
    read_api_key,
)

_CASES = ROOT / "evals" / "cases"
_CAPTURES = ROOT / "llm_lab" / "captures"
_SMOKE_FOLDER = ROOT / "llm_lab" / "out"
_SMOKE_CASES = 3
_TURN_SECONDS = 120.0


def main(argv: Sequence[str] | None = None) -> int:
    """Run one capture.

    Args:
        argv: Arguments without the program name; None reads the command line.
    Returns:
        Process exit code; nothing is saved unless it is 0.
    """
    parser = argparse.ArgumentParser(prog="python -m llm_lab.capture")
    parser.add_argument("--smoke", action="store_true", help=f"only {_SMOKE_CASES} cases, saved outside git")
    parser.add_argument("--env-file", type=Path, help="engine settings; default: the main checkout's .env")
    args = parser.parse_args(argv)
    try:
        path = _capture(args.env_file, smoke=args.smoke)
    except (CaptureError, httpx.HTTPError, OSError) as error:
        sys.stderr.write(f"nothing saved: {error}\n")
        return 1
    sys.stdout.write(f"{path}\n")
    return 0


def _capture(env_file: Path | None, *, smoke: bool) -> Path:
    """Capture the cases and return the saved file."""
    sha = engine_sha()
    settings = (env_file or default_env_file()).resolve()
    headers = {"Authorization": f"Bearer {read_api_key(settings)}"}
    cases = load_cases(_CASES)[: _SMOKE_CASES if smoke else None]
    recorder = Recorder()
    sys.stdout.write(f"capturing {len(cases)} cases from engine {sha}; the first build can take several minutes\n")
    sys.stdout.flush()
    with serve(recorder, RECORDER_PORT), lab_stack(settings, sha):
        with httpx.Client(base_url=ENGINE_URL, headers=headers, timeout=_TURN_SECONDS) as engine:
            captured, skipped = capture_cases(engine, recorder, cases)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    capture = build_capture(captured, engine_sha=sha, captured_at=now, skipped=skipped)
    path = _SMOKE_FOLDER / f"capture_smoke_{sha}.json" if smoke else _CAPTURES / f"{sha}.json"
    write_capture(path, capture)
    sys.stdout.write(f"{len(capture.calls)} prompts saved, {len(skipped)} skipped {skipped or ''}\n")
    return path


if __name__ == "__main__":
    raise SystemExit(main())
