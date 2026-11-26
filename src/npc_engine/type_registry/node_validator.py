"""
node_validator.py - Validates and normalises node property dicts against TypeRegistry models.
Layer: config
Purpose: Validates and normalises node property dicts against TypeRegistry models.

Does NOT: write to the graph or enforce business rules.

Dependencies injected: TypeRegistry.
"""

from __future__ import annotations

from typing import Any
from npc_engine.type_registry.contracts import TypeRegistry
from npc_engine.utils.errors import UnknownNodeTypeError


def validate_node_write(registry: TypeRegistry, node_type: str, props: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalise a raw props dict[str, Any] against the registry model for node_type.

    Args:
        registry: Immutable type registry holding dynamic node models.
        node_type: Registry key for the node type (case-sensitive, matches registry keys).
        props: Raw property dict[str, Any] to validate.

    Returns:
        Validated, None-stripped dict[str, Any] suitable for graph node writes.

    Raises:
        UnknownNodeTypeError: If node_type has no registered model in the registry.
        pydantic.ValidationError: If props fail validation against the registered model.
    """
    model_cls = registry.node_models.get(node_type)
    if model_cls is None:
        raise UnknownNodeTypeError(node_type=node_type)
    return model_cls.model_validate(props).model_dump(exclude_none=True)
