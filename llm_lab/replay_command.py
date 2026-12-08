"""
Module: replay_command
Layer: tooling (llm_lab)
Purpose: The `replay` command: play every saved scene with one model and summarise the result.
Dependencies: collections, re, sys, pathlib, httpx, llm_lab.gpu_lock, llm_lab.judge, llm_lab.replay
Used by: llm_lab.__main__
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

import httpx

from llm_lab.gpu_lock import GpuBusyError, default_lock_path, gpu_lock
from llm_lab.judge import connect_judge
from llm_lab.judge_commands import OLLAMA_URL, TIMEOUT_SECONDS
from llm_lab.replay import load_scenes, run_replay

_REPLIES = Path(__file__).parent / "runs" / "replies.jsonl"
_PHRASE_WORDS = 4


def repeated_phrases(replies: Sequence[str], *, least: int) -> list[tuple[str, int]]:
    """Find wording that one NPC uses in several replies.

    Args:
        replies: One NPC's replies to different player lines.
        least: How many replies must share a phrase.
    Returns:
        Four-word phrases and the number of replies using them, most used first.
    """
    counts: Counter[str] = Counter()
    for reply in replies:
        words = re.findall(r"[\w'’]+", reply.lower())
        counts.update({" ".join(words[i : i + _PHRASE_WORDS]) for i in range(len(words) - _PHRASE_WORDS + 1)})
    return [(phrase, count) for phrase, count in counts.most_common() if count >= least]


def replay_command(model: str, outputs: Path) -> int:
    """Play all scenes with one model.

    Args:
        model: Ollama tag.
        outputs: The eval run whose contexts are replayed.
    Returns:
        Process exit code.
    """
    scenes = load_scenes(outputs)
    with httpx.Client(base_url=OLLAMA_URL, timeout=TIMEOUT_SECONDS) as client:
        try:
            handle = connect_judge(model, client)
            with gpu_lock(default_lock_path()):
                try:
                    replies = run_replay(scenes, model, handle.digest, client, _REPLIES)
                finally:
                    handle.unload()
        except (GpuBusyError, LookupError, httpx.HTTPError) as error:
            sys.stderr.write(f"stopped: {error}. Finished replies are kept; run again to continue.\n")
            return 1
    problems = Counter(reply.problem for reply in replies if reply.problem)
    seconds = sum(reply.seconds for reply in replies) / len(replies)
    sys.stdout.write(f"{model}: {len(replies)} scenes, problems {dict(problems)}, {seconds:.1f} s each\n")
    return 0
