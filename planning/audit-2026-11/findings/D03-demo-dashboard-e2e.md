# D03 — Maintainability: demo_game, dashboard, e2e

**Scope:** `demo_game/` (18 082 non-test LOC, 194 files), `dashboard/` (747 LOC, 10 files), `e2e/` (6 121 LOC, 50 files).

---

## Top findings

**[001 P1] demo_game/client.py — 1901 lines**
The central HTTP client wrapping the NPC Engine API escapes the 800-line hard gate (which only covers `src/npc_engine/`). Every new demo feature must touch it. Split into client_dialogue.py, client_graph.py, client_world.py. The gate itself should be extended to cover demo_game/.

**[002 P1] game_window.py:__init__ — 205 lines**
The game window constructor starts all pollers, constructs all panels, and handles all layout math in one block. It is impossible to read in one pass. Extract _setup_layout(), _setup_panels(), _start_pollers(); __init__ becomes a ~20-line caller.

**[003 P1] 256 mypy type errors grandfathered in demo_game**
The mypy ratchet is frozen at 256 — the worst baseline in the codebase. Changes to demo_game are type-unchecked in practice. Reduce in passes of ~50 errors, retargeting the ratchet ceiling after each pass.

**[004 P2] seed_all — 257 lines, complexity 24**
Twenty ordered dependency sections are encoded in a single 257-line function. The H2 NPCs already delegate to _seed_h2_npcs(); apply that pattern to all sections. Adds testability and makes extending the demo world a targeted edit rather than a search-and-insert into a monolith.

**[005 P2] 40 no-assertion tests in demo_game/tests/ui**
UI draw tests named `test_X_does_not_crash` only protect against exceptions, not wrong output. A panel that renders a blank screen passes all 40. Add one assertion per test: a surface pixel, a mock call count, or the return value.

**[006 P2] E2E functions at 285 and 273 lines**
scenario_demo_video.py and scenario_demo.py contain the two longest functions in the entire codebase. Each follows a natural SETUP/ACT 1/ACT 2/ACT 3 arc — extract each act into a private helper. This also surfaces a rule challenge: the 40-line limit is too strict for linear E2E narratives and should carve out an exemption for `e2e/scenarios/**`.

**[007 P2] right_panel.py:draw — 20-branch elif chain**
Adding a new panel tab requires finding and extending a 20-branch elif chain (measured at AST depth 20). Replace with a dict mapping RightPanel enum values to draw methods; a new tab is then one dict entry.

**[008 P2] seeds/ duplicates demo_game/seeds/ — 966 LOC at stake**
`seeds/worlds/` (seed_tavern_world.py, seed_village_world.py, 966 LOC) seeds the same kinds of worlds as `demo_game/seeds/`. The inventory MAP confirms: "No — duplicates concept of demo_game/seeds/." If superseded, delete.

**[009 P2] demo_game/scenarios/ — 0% coverage, 278 statements**
Both scenario scripts have never been exercised by the test suite. Either add dry-run smoke tests or delete if superseded by demo_game/runners/ and e2e/scenarios/.

**[010 P2] demo_game top-level heap — 21 files**
The top-level directory is 1.75× the heap threshold. Grouping by responsibility (net/, state/, input/) makes the game structure legible without touching any logic.

**[011 P2] inspect_panel.py:_build_rows — complexity 38**
The highest-complexity function in scope (38, vs. the project limit of 3 depth). Seven data sections in one method; extract each as _character_rows(), _faction_rows(), etc.

**[012 P3] dashboard/ serving mechanism undocumented**
dashboard/index.html is an orphan in the reference graph. The inventory MAP confirms it is "the engine UI," but no tracked code references it and there is no README. Add a comment or README stating who serves it and which port to target.

---

## Could not check

- **Integration tests** — skipped because eval stack containers were running at measurement time.
- **9 e2e orphan scenarios** (scenario_active_conditions, scenario_gossip_chain, scenario_grief_persistence, scenario_murder_mystery, scenario_narrative_chapter, scenario_retrieval_quality, scenario_social_needs, scenario_succession_crisis, scenario_tavern_secret) — reference_orphans.json tracks Python imports only, not pytest discovery or Makefile targets; it is unknown whether these scenarios run in CI.
- **dashboard/ serving path** — no tracked code references index.html so the serving mechanism cannot be traced without running the server.
