# D04-src-api — Code Simplicity Audit

Scope: `src/npc_engine/api`, `src/npc_engine/auth`, `src/npc_engine/data`,
`src/npc_engine/retrieval`, `src/npc_engine/main.py`, `src/npc_engine/config.py`.
Measurements read from `measurements/`; source files read directly. 5 findings.

## Top Findings

**D04-src-api-001 — Duplicate EmbeddingIndexProtocol (P2 / S)**
`graph_rag.py:57-63` defines a local `EmbeddingIndexProtocol` class with no docstring.
The identical protocol already exists, fully documented, in
`retrieval/context/context_protocols.py:18-36`. The two definitions share the same
`search(query, top_k, filter_ids) -> list[VectorSearchResult]` signature. The local copy
is never imported from outside `graph_rag.py`. Fix: delete the 7 local lines and import
from the canonical module. Net: −5 LOC.

**D04-src-api-002 — dependency_singletons.py backward-compat stub still active (P2 / M)**
108 lines of nothing but re-exports. The module's own docstring admits it was created to
"preserve existing import paths after the SEV-23 split." The split happened; the shim
never left. 20+ callers still point at it: `main.py`, 18 route files, and
`dependencies.py`. Worse, `dependencies.py` itself re-exports from the stub with
`# re-exported for X` comments, creating a 3-tier forwarding chain
(route → `dependency_singletons` → actual module). Fix: delete the stub, update all
callers to import from `dependencies_infra`, `dependencies_stores`, `dependencies_engines`,
or `dependencies_advanced` directly. Net: −108 LOC.

**D04-src-api-003 — Qdrant backend declared but always raises NotImplementedError (P2 / S)**
`Settings.VECTOR_STORE_BACKEND` is typed `Literal["memory", "qdrant"]` and
`create_vector_store()` has a branch for qdrant, but that branch unconditionally raises
`NotImplementedError("Qdrant backend is not implemented yet")`. `QDRANT_URL` appears in
`.env.example` but maps to no declared `Settings` field. `InMemoryVectorStore` is the
only real `VectorStoreProtocol` implementor. The qdrant arm is dead configuration surface
violating Rule 3 (config without a live reader) and Rule 2 (should be deleted, not
stubbed). Fix: narrow the Literal to `Literal["memory"]`, delete the NotImplementedError
branch, remove the orphaned `.env.example` line. Net: −5 LOC.

**D04-src-api-004 — main.py::lifespan 142 lines, depth 4 (P2 / M)**
Measurements confirm length 142, complexity 12, nesting depth 4 — 3.5× the binding
40-line rule. The function manages cache clearing, schema loading, graph connection,
emotion bootstrap, session restore, clock hydration, Redis connect, LLM warmup,
reconciler start, autopilot start, and full teardown in one body. Fix: extract into
4–5 named private async helpers; keep `lifespan` as a thin orchestrator.

**D04-src-api-005 — interaction.py::post_interaction 139 lines, depth 4 (P2 / M)**
Length 139, complexity 13, nesting depth 4 — also 3.5× the binding rule. Contains 7+
`proposal.kind` dispatch branches inlined at 20–40 lines each. Fix: extract each branch
into a named private handler; keep `post_interaction` as a thin router.

## What I Could Not Check

- **Integration tests**: `measurements/index.json` shows integration status as `skipped`
  (eval-stack containers were running at measurement time). The five findings above are
  all structural and do not depend on integration-test results, but runtime coupling
  of the qdrant branch was not verified end-to-end.
- **DIP gate vs. graph_rag local Protocol**: `check-dip-threshold` passed with 8 active
  waivers. It operates on declared module-boundary Protocols; the local
  `EmbeddingIndexProtocol` copy inside `graph_rag.py` is invisible to that gate because
  it has no registered waiver and is never exported.
