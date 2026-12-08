"""
Module: __main__
Layer: tooling (llm_lab)
Purpose: One command that plays the scenes with each model and writes the comparison page.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

import httpx

from llm_lab.capture import read_capture
from llm_lab.compare.report import render_report, summarise
from llm_lab.compare.run import run_model
from llm_lab.compare.scenes import replay_differences, scenes_from_capture
from llm_lab.gpu_lock import GpuBusyError, default_lock_path, gpu_lock
from llm_lab.judge import connect_judge
from llm_lab.judge_commands import OLLAMA_URL, TIMEOUT_SECONDS
from llm_lab.replay import load_scenes

_LAB = Path(__file__).resolve().parents[1]
_EVAL_RUN = _LAB.parent / "evals" / "generations" / "k3_61b01dad_negadv" / "outputs.jsonl"
_RESULTS = _LAB / "runs" / "compare"
_SMOKE_RESULTS = _LAB / "out" / "compare_smoke"
_PAGE = "comparison.md"
_RUNS = 3
_SMOKE_SCENES = 5
_SMOKE_RUNS = 2


def main(argv: Sequence[str] | None = None) -> int:
    """Run the comparison.

    Args:
        argv: Arguments without the program name; None reads the command line.
    Returns:
        Process exit code.
    """
    parser = argparse.ArgumentParser(prog="python -m llm_lab.compare")
    parser.add_argument("models", nargs="+", help="installed Ollama models")
    parser.add_argument("--runs", type=int, choices=range(1, 11), metavar="1-10", help=f"default: {_RUNS}")
    parser.add_argument("--capture", type=Path, help="prompts saved by llm_lab.capture; default: the saved eval run")
    parser.add_argument("--smoke", action="store_true", help=f"{_SMOKE_SCENES} scenes, saved outside git")
    args = parser.parse_args(argv)
    capture = read_capture(args.capture) if args.capture else None
    scenes = scenes_from_capture(capture) if capture else load_scenes(_EVAL_RUN)
    source = f"{len(scenes)} prompts captured from engine {capture.engine_sha}" if capture else (
        f"{len(scenes)} contexts from the eval run {_EVAL_RUN.parent.name}, as first meetings"
    )
    folder, runs = _RESULTS, args.runs or _RUNS
    if args.smoke:
        scenes, folder, runs = scenes[:_SMOKE_SCENES], _SMOKE_RESULTS, args.runs or _SMOKE_RUNS
        source = f"smoke run, the first {len(scenes)} of {source}"
    folder.mkdir(parents=True, exist_ok=True)
    npcs = {scene.key: scene.npc_id for scene in scenes}
    rows = {}
    try:
        with httpx.Client(base_url=OLLAMA_URL, timeout=TIMEOUT_SECONDS) as client:
            for model in args.models:
                connect_judge(model, client)  # A missing model should stop the command now, not hours later.
            with gpu_lock(default_lock_path()):
                for model in args.models:
                    sys.stdout.write(f"{model}: {runs} runs of {len(scenes)} scenes\n")
                    sys.stdout.flush()
                    rows[model] = summarise(*run_model(model, scenes, runs, client, folder), npcs)
    except (GpuBusyError, LookupError, httpx.HTTPError) as error:
        sys.stderr.write(f"stopped: {error}. Finished replies are kept; run again to continue.\n")
        return 1
    page = folder / _PAGE
    differences = replay_differences(capture) if capture else None
    page.write_text(render_report(rows, source=source, differences=differences), encoding="utf-8", newline="\n")
    sys.stdout.write(f"{page}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
