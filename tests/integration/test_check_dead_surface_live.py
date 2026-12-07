"""
test_check_dead_surface_live.py — Integration tests for check_dead_surface against the live repo.

Layer: tests (integration)
Purpose: Run check_dead_surface against the real repository tree and assert zero findings.
         Requires no Neo4j; tagged integration because it reads the entire source tree.

Does NOT: test individual detection rules (those are unit tests).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from check_dead_surface import check_dead_surface  # noqa: E402

_REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.integration
class TestLiveRepo:
    """Integration tests against the actual repository tree.

    test_live_repo_has_no_dead_surface is the RED anchor: it fails until the 9 dead
    Settings fields and 2 dead prompt YAMLs are deleted from the repo. After deletion,
    all four surfaces should be clean and this test passes.
    """

    def test_live_repo_has_no_dead_surface(self) -> None:
        """Live repo reports zero dead-surface findings.

        Covers escort_npc.yaml and fetch_item.yaml too: both are glob-loaded, and a
        regression in glob detection would list them in dead_prompts.
        """
        items = check_dead_surface(_REPO_ROOT)
        dead_fields = [i for i in items if i.kind == "settings_field"]
        dead_prompts = [i for i in items if i.kind == "prompt_yaml"]
        dead_contracts = [i for i in items if i.kind == "contract"]

        assert dead_fields == [], (
            f"Dead Settings fields: {[i.path for i in dead_fields]}"
        )
        assert dead_prompts == [], (
            f"Dead prompt YAMLs: {[i.path for i in dead_prompts]}"
        )
        assert dead_contracts == [], (
            f"Orphaned contracts: {[i.path for i in dead_contracts]}"
        )
