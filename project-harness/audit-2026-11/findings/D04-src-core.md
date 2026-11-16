# D04-src-core — Code Simplicity audit findings

**Agent:** D04-src-core · **SHA:** 8aca2d23 · **7 findings**

---

## Top findings

### D04-src-core-001 · P2 · S · high — schema/model_factory.py is a dead duplicate of type_registry/runtime_models.py

`schema/model_factory.py::generate_runtime_models` dynamically builds Pydantic models from `SchemaConfig.extension_fields`. It has zero production callers; only 5 tests in `tests/unit/config/test_schema_resolvers.py` exercise it. The live implementation of this concept is `type_registry/runtime_models.py::build_runtime_models`, called at startup by `build_type_registry()`. **Delete the file and its 5 test functions.** (~−60 LOC)

### D04-src-core-002 · P2 · S · high — Dead semantic resolver chain (3 files, 0 production callers)

`schema/semantic_field_resolver.py`, `schema/context_field_resolver.py`, and `schema/gossip_weight_resolver.py` form a chain with no live non-test entry point:

- `resolve_gossip_weight_fields` duplicates the gossip-weight concept already served by `engines/gossip/gossip_config.py::GossipWeightConfig`, which reads its own YAML directly (Rule 7).
- `resolve_context_fields` wraps two calls to `semantic_field_resolver`; nothing outside tests imports it.
- `semantic_field_resolver` is only reached by the two dead wrappers.

**Delete all three files and their tests.** (~−47 LOC)

### D04-src-core-003 · P2 · S · high — schema/enum_validator.py::build_enum_values has no production reader

`EnumValueSet` and `build_enum_values` define a merged event-type/participation-role catalogue with zero production callers. **Delete the file and its tests.** (~−43 LOC)

### D04-src-core-004 · P2 · S · high — schema/llm_config_models.py is a self-described deprecated shim

The file's own docstring reads "Deprecated re-export shim". Grep confirms zero imports outside itself. **Delete immediately.** (~−14 LOC)

### D04-src-core-005 · P2 · S · high — RuntimeFieldDefinition.semantics is written at startup but never read

`merge_field_builders.py` stores `semantics=tuple(field.semantics)` into every `RuntimeFieldDefinition`, but no production code ever reads `.semantics` on the registry. The only reader was `semantic_field_resolver.py` (dead, see F002). Remove the field from `contracts.py` and all assignment sites in `merge_field_builders.py`. If no active game_schema.yaml uses the `semantics` key, also remove `SemanticTag` and `ExtensionField.semantics` from `schema_models.py`. **Needs decision:** confirm no live game schema populates `semantics` before removing the Pydantic field. (~−8 LOC gated on decision)

### D04-src-core-006 · P2 · M · medium — Two live node-payload validation paths (Rule 7)

`type_registry/node_validator.py::validate_node_write` uses Pydantic runtime models with silent passthrough on unknown types; called by 3 engine-layer files (`event_handler.py:34`, `quest_engine_helpers.py:18`, `scheme_advance_tick.py:27`). `type_registry/validation.py::validate_node_payload` uses field-by-field `RuntimeFieldDefinition` lookup and raises on unknown types; called by `graph/generic/generic_node_service.py` and `generic_edge_service.py`. Two implementations of "validate a node payload write" violates Rule 7. **Needs decision:** choose the error contract (passthrough vs raise for unknown types), then delete one path and migrate its callers. (~−30 LOC after migration)

### D04-src-core-007 · P3 · S · medium — load_base_node_labels() re-globs base_nodes/*.yaml already read by load_base_node_types()

Both functions in `base_contract_loader.py` independently glob and parse the same `base_nodes/*.yaml` directory. Merging them into a single pass that returns a tuple eliminates the double I/O at startup. (~−25 LOC)

---

## What I could not check

- **External schema files**: Whether any game_schema.yaml outside the repo declares `semantics` on extension fields — required to determine if F005's full cleanup is safe.
- **Dead-surface gate**: Whether `make check-dead-surface` already catches F001–F004; if so, severity is enforced and these are queued tasks, not surprises.
- **observability/ content**: Did not audit Prometheus rules or Grafana dashboard variables for references to metrics that no longer exist.
- **manual_system_test_v14.ps1**: PowerShell script excluded from Python static analysis; may have drifted from current API surface.

---

## Summary

Findings F001–F005 are a cluster: the `schema/` module accumulated ~164 lines of dead surface (resolver chain, model factory, enum catalogue, deprecated shim, unused semantics field). All stem from the same design — schema semantics were planned to drive multiple downstream consumers, but the consumers were never wired up or were superseded by simpler alternatives. The entire cluster is safe to delete once F006's decision (which validation path survives) is made, since F005's cleanup overlaps with F002.
