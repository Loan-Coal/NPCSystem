"""
test_base_contract_loader_single_scan.py - Each base_nodes/*.yaml is read exactly once.
Layer: test (unit)
Purpose: Verify that building both the type map and label map reads each
base_nodes/*.yaml file exactly once, not once per public function.

Does NOT: touch Neo4j or the filesystem outside of the package.
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from npc_engine.type_registry import base_contract_loader as _m
from npc_engine.type_registry.base_contract_loader import load_base_node_labels, load_base_node_types


def test_base_node_yaml_read_once_across_both_loaders() -> None:
    """Building both the type map and label map reads each file exactly once.

    Before the fix: load_base_node_types and load_base_node_labels each glob and
    parse every base_nodes/*.yaml independently, so each file is read twice.
    After the fix: a shared cached loader ensures one scan regardless of how many
    public functions consume the result.
    """
    loader = getattr(_m, "_load_base_node_documents", None)
    if loader is not None and hasattr(loader, "cache_clear"):
        loader.cache_clear()

    base_nodes_dir = Path(_m.__file__).resolve().parent / "base_nodes"
    base_node_paths = {str(p.resolve()) for p in base_nodes_dir.glob("*.yaml")}
    assert base_node_paths, "no base_nodes/*.yaml found — test is misconfigured"

    read_counts: dict[str, int] = {}
    _original = Path.read_text

    def _counter(self: Path, *args: object, **kwargs: object) -> str:
        key = str(self.resolve())
        if key in base_node_paths:
            read_counts[key] = read_counts.get(key, 0) + 1
        return _original(self, *args, **kwargs)  # type: ignore[return-value]

    with patch.object(Path, "read_text", _counter):
        load_base_node_types()
        load_base_node_labels()

    for path in base_node_paths:
        count = read_counts.get(path, 0)
        assert count == 1, f"{Path(path).name!r} was read {count}× (expected exactly 1)"
