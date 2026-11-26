"""
Module: generate_ground_truth
Layer: evals (eval harness — not part of src/)
Purpose: Generate one human-readable per-judge ground-truth YAML file under
         evals/ground_truth/ from evals/calibration/labels_v1.jsonl.
         Run once after labels_v1.jsonl changes to refresh the YAML files.
         Never writes to evals/calibration/ (frozen, DEC-316).
         DEC-336, T31.4a.
Dependencies: calibration (IN_SCOPE_SCORERS), json, pathlib, sys, yaml
Used by: CLI (python evals/generate_ground_truth.py), T31.4a bootstrap
"""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

import yaml

from calibration import IN_SCOPE_SCORERS

_logger = logging.getLogger(__name__)

_LABELS_FILE = Path(__file__).parent / "calibration" / "labels_v1.jsonl"
_OUTPUT_DIR = Path(__file__).parent / "ground_truth"


def _effective_label(record: dict) -> bool:
    """Return the ground-truth label: human_verdict when set, else pre_label."""
    hv = record.get("human_verdict")
    return bool(hv) if hv is not None else bool(record["pre_label"])


def generate(labels_file: Path = _LABELS_FILE, output_dir: Path = _OUTPUT_DIR) -> None:
    """Write one YAML file per in-scope judge to output_dir."""
    output_dir.mkdir(parents=True, exist_ok=True)

    by_scorer: dict[str, list[dict]] = {s: [] for s in IN_SCOPE_SCORERS}
    with labels_file.open(encoding="utf-8") as fh:
        for line in fh:
            rec = json.loads(line)
            if rec["scorer"] in by_scorer:
                by_scorer[rec["scorer"]].append({
                    "record_id": rec["record_id"],
                    "player_message": rec["player_message"],
                    "npc_output": rec["output_text"],
                    "criteria": rec["criteria"],
                    "label": _effective_label(rec),
                    "labeller": rec["pre_labeller_model"],
                    "note": rec.get("notes", ""),
                })

    for scorer, records in by_scorer.items():
        path = output_dir / f"{scorer}.yaml"
        header = (
            f"# Ground-truth labels for {scorer}\n"
            f"# Source: evals/calibration/labels_v1.jsonl\n"
            f"# Records: {len(records)}\n"
        )
        body = yaml.dump({"records": records}, allow_unicode=True, sort_keys=False)
        path.write_text(header + body, encoding="utf-8")
        _logger.info("wrote %s (%d records)", path, len(records))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    generate()
    sys.exit(0)
