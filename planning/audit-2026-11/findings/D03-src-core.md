# D03-src-core — Maintainability Audit

**Shard:** `type_registry`, `schema`, `common`, `utils`, `setup`, `observability`, `prompts`, `scripts`, `config_*.py`
**SHA:** `8aca2d23`
**Findings:** 9 (7× P2, 2× P3)

---

## Summary

The scope is internally consistent and well-typed. `make check` exits 0; ruff and mypy are clean. The maintainability cost is concentrated in three patterns: scan duplication at startup, three-way function cloning in validators, and a documentation format whose overhead scales inversely with file size.

---

## Findings

### D03-src-core-001 · P2 · S · high — Double YAML scan in base_contract_loader

`load_base_node_types()` and `load_base_node_labels()` both iterate the 34 `base_nodes/*.yaml` files and call `_load_node_document` on each. The loop body, duplicate-key guard, and file I/O are identical; only what gets extracted differs. Merge into `load_base_node_definitions()` returning a NamedTuple with both maps. Registry builds at startup; this runs once per boot, so the fix is low-risk. **−30 LOC.**

### D03-src-core-002 · P2 · S · high — Three cloned path-resolution functions in config_validators.py

`check_game_schema_path`, `check_llm_config_path`, and `check_package_data_path` share identical bodies (strip, empty-check, absolute-or-resolve). Only the error message differs. Extract private `_resolve_config_path(value, project_root, field_name)`. **−25 LOC.**

### D03-src-core-003 · P2 · S · high — Duplicated YAML→RegistryValidationError try/except in two modules

`base_contract_loader._load_yaml` and the inline block in `extension_loader._load_one_extension` are the same two-clause try/except (OSError/UnicodeError → RegistryValidationError; ValueError/yaml.YAMLError → RegistryValidationError). Move to `common/yaml_utils.load_yaml_mapping_for_registry`. **−12 LOC.**

### D03-src-core-004 · P2 · M · medium — config.py at 562 lines; inline comments are decision records

Multi-paragraph measurement-rationale blocks (OLLAMA_CONTEXT_LENGTH: 25 lines; OLLAMA_KEEP_ALIVE: 20 lines; VECTOR_STORE_HYDRATE_ON_STARTUP: 15 lines) explain _why a value was chosen on a specific date_. That is DECISIONS.md content, not operational documentation. Trimming each field to 1–3 operational lines would bring the file under the 400-line advisory. **Needs decision.** **−100 LOC (est).**

### D03-src-core-005 · P2 · S · high — check_contracts.py loads engine contracts twice

`validate_contracts` calls `load_engine_contracts(contracts_dir)` at line 39 and `_check_test_paths_exist` calls it again at line 71. Pass the already-loaded list as a parameter to `_check_test_paths_exist`. **−8 LOC.**

### D03-src-core-006 · P2 · M · medium — Structurally identical merge loops in merge_rules.py

`_merge_core_types` and `_merge_custom_node_types` both execute a 2-phase pattern: iterate base entries calling a field builder + `validate_extension_field_count`, then iterate extensions the same way. Both return `MappingProxyType[str, MappingProxyType[str, RuntimeFieldDefinition]]`. Extract private `_merge_typed_node_fields(base_entries, extensions, build_fn, source_accessor)`. **−35 LOC.**

### D03-src-core-007 · P2 · S · medium — 6-field module docstring format, disproportionate on small files _(challenges npc-documentation)_

The mandated six fields (Module, Layer, Purpose, Does NOT, Dependencies, Dependencies injected) cost 7–9 lines per file regardless of file size. `knowledge_types.py` (20 code lines) is 45% docstring. "Module:" repeats the filename; "Dependencies: None" repeats the import block two lines down. The constraint record (Layer, Purpose, Does NOT) is worth keeping. Proposal: slim to three required fields. **−45 LOC across scope.**

### D03-src-core-008 · P3 · S · medium — Docstrings on ≤5-line validators exceed the functions _(challenges npc-documentation)_

`check_redis_url`, `check_redis_connect_timeout`, `check_embedding_reconcile_interval`, and similar 3-line validators carry 8-line Args/Returns/Raises docstrings. The function name and ValueError message already state the invariant. Proposal: for functions ≤5 lines matching the `check_`/`validate_` prefix convention, allow a one-line docstring. **−40 LOC across config_validators.py.**

### D03-src-core-009 · P3 · S · medium — observability/ artifacts have no CI validation _(needs decision)_

`staging_alert_rules.yaml` and `staging_dashboard.json` live in `src/` with no CI gate, no test, and no Python import path. `README.md` is a reference orphan. As metric names evolve these will silently drift. Either add a yamllint gate or move artifacts to `ops/` outside `src/`. **Needs decision.**

---

## Could Not Check

- Integration test behavior (eval containers active; `integration_allowed: false`).
- `setup/` filesystem operations (subprocess calls, system-level; not exercisable read-only).
