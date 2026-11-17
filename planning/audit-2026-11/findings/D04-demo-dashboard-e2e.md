# D04 findings — demo-dashboard-e2e

**Agent:** D04-demo-dashboard-e2e · **SHA:** 8aca2d23 · **Date:** 2026-11-16

## Top findings

**D04-001 (P1) — 50 demo_game/tests violations must be fixed now.** `make check` already reports
these under `check-test-quality [demo_game/tests]` and states the waiver is removed (T12.1). 40
tests assert nothing (they can only fail by raising), 8 use existence-only `hasattr()`, and 2
compare a constant to its own literal. Rule 5 says a test that cannot fail is not protection.
The check output names all 50 exact locations. These are the cheapest P1 items in this shard:
most fixes are adding one assertion line.

**D04-002 (P1) — demo_game/client.py is 1901 lines**, 2.4× the 800-line hard limit.
`EngineClient` is a 65-method monolith covering dialogue, graph CRUD, quests, economy, social
(pledges/treaties), world state, NPC state, reputation, rumour, investigation, and narrative
chapters. Every new engine feature lands here. The fix is to extract domain sub-clients
(dialogue, graph, quest, economy, social, npc, world) into `demo_game/client/` and keep the
facade under 200 lines. This requires deciding whether callers use composition or re-exports.

**D04-003 (P1) — demo_game/ui/layout/game_window.py is 925 lines**, also over the hard limit.
`__init__` alone is 205 lines wiring 17+ pollers and 19+ panels. The GraphPoller was already
extracted for exactly this reason; applying the same extraction to a `_build_pollers()` and
`_build_panels()` factory pair brings the file within range. `_handle_event` and `_handle_key`
can move to a small `GameWindowEventRouter`.

**D04-004 (P2) — 17 pollers with no BasePoller, ~400 lines of threading boilerplate duplicated.**
`demo_game/pollers/__init__.py` exports 17 classes. Every one of them repeats the same
`__init__` threading setup (lock, stop event, daemon thread), `start()`, `stop()`, and `_run()`
loop. Rule 4 requires abstraction at 2+ implementors — 17 implementors with no base class is a
clear gap. A `BasePoller(ABC)` with abstract `_poll_once()` removes ~25 lines per file.

**D04-005 (P2) — demo_game/ root has 21 direct files** (threshold: 12). The root is a heap:
controllers, UI helpers, networking utilities, entry points, and the seed proxy all sit side by
side with no grouping. Moving them into `core/`, `input/`, and `util/` subdirectories reduces
the root to ~6 files and makes the layer immediately legible.

**D04-006 (P2) — e2e/scenarios/ has 41 flat files** (threshold: 12). The folder has grown by
accretion with no domain grouping. Memory tests, economy tests, dialogue/judge tests, world
tests, and narrative arc tests all live at the same level. Subdirectories by domain would let a
new engineer find the right scenario in one step.

**D04-007 (P2) — Two directories both named "dashboard" serve unrelated purposes.** `dashboard/`
is the game-designer web UI mounted at `/dashboard` by the backend. `evals/dashboard/` is the
eval developer Dash app. The Makefile calls them `dashboard` and `eval-dashboard`. A rename of
`dashboard/` to `designer-dashboard/` resolves the ambiguity at the cost of a mount-path change
(needs owner confirmation).

## What I could not check

- **Integration tests** skipped (eval stack containers running during measurement).
- **9 e2e orphan scenarios** in `reference_orphans.json`: the reference-graph tool tracks Python
  import edges; pytest discovers these by filename pattern. They are not truly orphaned.
- **Hard 800-line gate for client.py and game_window.py**: `make check` shows 108 grandfathered
  R001-SOFT violations with no HARD entries for these files. It is unclear whether they are
  per-file grandfathered at their current counts.
- **bandit / deptry / pip-audit** not installed; no security or dependency scan of `dashboard/js/`.
