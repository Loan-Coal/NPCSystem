"""
test_node_validator.py - Unit tests for validate_node_write.

Does NOT: write to the graph or call LLMs.

Dependencies injected: TypeRegistry stub.
"""

from __future__ import annotations

import pytest

from npc_engine.type_registry.contracts import TypeRegistry
from npc_engine.type_registry.node_validator import validate_node_write
from npc_engine.utils.errors import UnknownNodeTypeError


@pytest.fixture()
def empty_registry() -> TypeRegistry:
    """Registry with no node models registered."""
    return TypeRegistry(schema_version="1.0")


def test_validate_node_write_raises_on_unregistered_type(empty_registry: TypeRegistry) -> None:
    """validate_node_write must raise UnknownNodeTypeError for unregistered node types."""
    with pytest.raises(UnknownNodeTypeError):
        validate_node_write(empty_registry, "ghost_node", {"key": "value"})


def test_validate_node_write_validates_registered_type() -> None:
    """validate_node_write passes through Pydantic-validated props for a registered type."""
    from pydantic import BaseModel

    class FooModel(BaseModel):
        name: str

    registry = TypeRegistry(schema_version="1.0", node_models={"foo": FooModel})
    result = validate_node_write(registry, "foo", {"name": "bar", "extra": None})
    assert result == {"name": "bar"}
