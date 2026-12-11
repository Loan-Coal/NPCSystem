"""
Layer: tooling (llm_lab)
Purpose: `python -m llm_lab.bench MODEL --split validation|test --prompt long|short [--locked]`.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import httpx

from llm_lab.bench.run import bench_command
from llm_lab.certification import CERTIFICATE_FILE
from llm_lab.gpu_lock import default_lock_path
from llm_lab.judge_commands import OLLAMA_URL, TIMEOUT_SECONDS
from llm_lab.label_batch import QUESTIONS

_LAB = Path(__file__).resolve().parent.parent
_FILES = [_LAB / "training" / name for name in ("dialogue_matrix.yaml", "dialogue_ladders.yaml", "dialogue_pilot.yaml")]


def main(argv: Sequence[str]) -> int:
    """Run the bench command line; return the process exit code."""
    parser = argparse.ArgumentParser(prog="python -m llm_lab.bench")
    parser.add_argument("model")
    parser.add_argument("--split", choices=["validation", "test"], required=True)
    parser.add_argument("--prompt", choices=["long", "short"], required=True)
    parser.add_argument("--locked", action="store_true", help="needed to score the test split")
    args = parser.parse_args(list(argv))
    sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=False)
    with httpx.Client(base_url=OLLAMA_URL, timeout=TIMEOUT_SECONDS) as client:
        return bench_command(
            args.model, args.split, args.prompt, locked=args.locked, files=_FILES, client=client,
            out_dir=_LAB / "runs" / "bench", test_log=_LAB / "runs" / "test_log.csv", certificate_path=CERTIFICATE_FILE,
            questions_path=QUESTIONS, lock_path=default_lock_path(), today=date.today().isoformat(),
            sha=sha.stdout.strip() or "unknown",
        )


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
