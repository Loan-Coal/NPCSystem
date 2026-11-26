"""
Module: test_ground_truth_files
Layer: test (unit)
Purpose: Verify that per-judge ground-truth YAML files exist under
         evals/ground_truth/ and that their combined record count matches
         the in-scope records in labels_v1.jsonl (DEC-336, T31.4a).
Dependencies: pytest, yaml, calibration (IN_SCOPE_SCORERS), pathlib
Used by: pytest (make check)
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from calibration import IN_SCOPE_SCORERS

_LABELS_FILE = Path(__file__).parents[3] / "evals" / "calibration" / "labels_v1.jsonl"
_GROUND_TRUTH_DIR = Path(__file__).parents[3] / "evals" / "ground_truth"
_REQUIRED_RECORD_KEYS = {
    "record_id",
    "player_message",
    "npc_output",
    "criteria",
    "label",
    "labeller",
    "note",
}


def _in_scope_count_by_scorer() -> dict[str, int]:
    """Return record count per in-scope scorer from labels_v1.jsonl."""
    counts: dict[str, int] = {s: 0 for s in IN_SCOPE_SCORERS}
    with _LABELS_FILE.open(encoding="utf-8") as fh:
        for line in fh:
            rec = json.loads(line)
            if rec["scorer"] in counts:
                counts[rec["scorer"]] += 1
    return counts


@pytest.mark.parametrize("judge", IN_SCOPE_SCORERS)
def test_ground_truth_file_exists(judge: str) -> None:
    """Each in-scope judge must have a YAML file in evals/ground_truth/."""
    path = _GROUND_TRUTH_DIR / f"{judge}.yaml"
    assert path.exists(), f"missing ground-truth file: {path}"


@pytest.mark.parametrize("judge", IN_SCOPE_SCORERS)
def test_ground_truth_record_keys(judge: str) -> None:
    """Every record in each per-judge YAML must carry the required fields."""
    path = _GROUND_TRUTH_DIR / f"{judge}.yaml"
    if not path.exists():
        pytest.skip(f"{path} does not exist")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    records = data.get("records", [])
    assert records, f"{path} has no records"
    for rec in records:
        missing = _REQUIRED_RECORD_KEYS - set(rec.keys())
        assert not missing, f"{path}: record {rec.get('record_id','?')} missing keys {missing}"


def test_ground_truth_record_counts_sum_to_in_scope_total() -> None:
    """Combined record count across in-scope YAML files equals in-scope labels_v1.jsonl count."""
    expected_by_scorer = _in_scope_count_by_scorer()
    expected_total = sum(expected_by_scorer.values())

    actual_total = 0
    for judge in IN_SCOPE_SCORERS:
        path = _GROUND_TRUTH_DIR / f"{judge}.yaml"
        assert path.exists(), f"missing ground-truth file: {path}"
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        count = len(data.get("records", []))
        assert count == expected_by_scorer[judge], (
            f"{path}: expected {expected_by_scorer[judge]} records, got {count}"
        )
        actual_total += count

    assert actual_total == expected_total, (
        f"total records across in-scope files: {actual_total}, "
        f"expected {expected_total} (from labels_v1.jsonl)"
    )


def test_generate_reads_labels_as_utf8(tmp_path: Path) -> None:
    """generate() decodes labels as UTF-8 whatever the locale (Windows is cp1252).

    'Ł' encodes to C5 81; 0x81 is undefined in cp1252, so a locale-default open fails.
    """
    from generate_ground_truth import generate

    labels = tmp_path / "labels.jsonl"
    record = {
        "record_id": "r1", "scorer": IN_SCOPE_SCORERS[0], "player_message": "hi",
        "output_text": "Łukasz greets you", "criteria": "c", "pre_label": True,
        "pre_labeller_model": "human", "notes": "",
    }
    labels.write_text(json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8")
    out = tmp_path / "out"
    generate(labels, out)
    data = yaml.safe_load((out / f"{IN_SCOPE_SCORERS[0]}.yaml").read_text(encoding="utf-8"))
    assert data["records"][0]["npc_output"] == "Łukasz greets you"
