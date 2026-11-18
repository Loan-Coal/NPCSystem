"""
test_labels_declared_once.py - Contract test: each in-scope node label is declared
once, in graph/infra/labels.py (DEC-303).

Checks:
- labels.py carries a constant for every label in BASE_NODE_LABELS, _CORE_LABELS,
  and the Title node type.
- Each corresponding base-node YAML label: field equals the labels.py constant.
- BASE_NODE_LABELS values agree with labels.py constants.
- _CORE_LABELS label strings agree with labels.py constants.

Does NOT: touch a real Neo4j database.
Dependencies injected: None.
"""
from __future__ import annotations

import pytest

from npc_engine.graph.generic.generic_graph_utils import BASE_NODE_LABELS
from npc_engine.graph.infra import labels
from npc_engine.graph.infra.schema_bootstrap import _CORE_LABELS
from npc_engine.type_registry.base_contract_loader import load_base_node_labels

# (node_type_yaml_key, labels_module_attribute) for every in-scope label (DEC-303).
_IN_SCOPE: tuple[tuple[str, str], ...] = (
    ("character", "CHARACTER"),
    ("event", "EVENT"),
    ("faction", "FACTION"),
    ("item", "ITEM"),
    ("location", "LOCATION"),
    ("quest", "QUEST"),
    ("world_state", "WORLD"),
    ("title", "TITLE"),
)


@pytest.mark.parametrize(("node_type_key", "attr"), sorted(_IN_SCOPE))
def test_yaml_label_matches_labels_constant(node_type_key: str, attr: str) -> None:
    """YAML label: field must equal the labels.py constant (DEC-303).

    Args:
        node_type_key: snake_case registry key matching the base-node YAML node_type.
        attr: Attribute name on the labels module holding the Cypher label constant.
    """
    yaml_labels = load_base_node_labels()
    constant_value = getattr(labels, attr)
    assert yaml_labels[node_type_key] == constant_value


def test_base_node_labels_values_agree_with_labels_constants() -> None:
    """BASE_NODE_LABELS values must equal the corresponding labels.py constants."""
    assert BASE_NODE_LABELS["character"] == labels.CHARACTER
    assert BASE_NODE_LABELS["event"] == labels.EVENT
    assert BASE_NODE_LABELS["faction"] == labels.FACTION
    assert BASE_NODE_LABELS["item"] == labels.ITEM
    assert BASE_NODE_LABELS["location"] == labels.LOCATION
    assert BASE_NODE_LABELS["quest"] == labels.QUEST
    assert BASE_NODE_LABELS["world_state"] == labels.WORLD


def test_core_labels_values_agree_with_labels_constants() -> None:
    """_CORE_LABELS label strings must equal the corresponding labels.py constants."""
    core_label_strings = {entry[0] for entry in _CORE_LABELS}
    assert labels.CHARACTER in core_label_strings
    assert labels.EVENT in core_label_strings
    assert labels.LOCATION in core_label_strings
    assert labels.WORLD in core_label_strings
    assert labels.ITEM in core_label_strings
    assert labels.QUEST in core_label_strings
    assert labels.FACTION in core_label_strings
