# D04 — Code Simplicity · shard src-engines

Agent `D04-src-engines` · SHA `8aca2d23` · 2026-11-16

---

## Top findings

**001 · P2 · ContentRatingResolver is fully dead** (`services/content_rating_resolver.py`, 47 lines).
`get_content_rating_resolver()` is defined in `api/dependencies.py:110-116` and has zero callers
anywhere in the codebase. The class's `.resolve()` method has no production callers.
Tests exist for it but test a dead API.
Action: delete the file and remove the 7 lines from `api/dependencies.py`. −54 LOC.

**002 · P2 · EmotionModelProtocol + factory/registry for a one-model system** (`engines/emotion/`).
`_EMOTION_REGISTRY` starts empty, one model (`VadEmotionModel`) is registered immediately, and
`build_emotion_model` retrieves it. There is 1 implementor and 2 callers — below Rule 4's threshold.
`EmotionUpdater` also has a parallel default fallback directly to `VadEmotionModel()` (line 56),
creating a Rule 7 two-path pattern. If no second emotion model is planned for the current phase,
delete `emotion_model_factory.py` and `emotion_model_protocol.py`, inject `VadEmotionModel` at the
call site. −80 LOC. Needs decision before acting.

**003 · P2 · dispatch.py module-level mutable global** (`engines/interaction/dispatch.py:34`).
`_trade_handler: SyncTradeHandlerProtocol = MinimalSyncTradeHandler()` is a module-level global
mutated by `set_trade_handler()`, which is called from both `main.py` and `api/dependencies.py`
at startup. This is an invisible side-effecting startup sequence that bypasses the project's own
"constructor injection only" rule. Replace with a `DispatchService` class. 0 LOC delta.

**005 · P2 · IdempotencyServiceProtocol below DIP threshold, ungated** (`engines/idempotency/service.py:32`).
1 implementor (`IdempotencyService`) and 2 callers (`auth/middleware.py`, `cleanup_scheduler.py`)
— below the 2+/3+ threshold. The protocol is not in `engines/ports/` so `check-dip-threshold`
does not gate it. Measure whether any test mocks use it as a seam (if yes, the threshold is met).
If no, delete and type callers directly against `IdempotencyService`. −15 LOC.

**007 · P2 · tick_scheduler.py:__init__ at 139 lines** (`scheduler/tick_scheduler.py`).
DEC-042 waives the 400-line R001-SOFT advisory for the whole file; it does not waive the
40-line hard function limit that applies to every function. The `__init__` wires 28+ engine slots
in-line. Extract the slot-wiring block into a `_build_engine_slots(...)` factory function.
No logic change needed; targets `__init__` under 40 lines. 0 LOC delta.

---

## Other findings

**004 · P3** — `trade_handler_sync.py` mixes Protocol, stub, and real handler (SRP). Split into 3 files.

**006 · P3** — `TickLeaseRepositoryProtocol` has 1 implementor, 1 caller, both in the same file.
Delete the protocol; use `Optional[TickLeaseRepository]` directly. −10 LOC.

**008 · P3** — `QuestOfferServiceProtocol` defined inside its only consumer (`quest_chain_resolver.py:29`),
1 implementor, 1 caller. Delete the protocol or move it out if a second adapter is expected.

**009 · P3 · medium** — `IdempotencyStoreProtocol` has two apparent implementors but
`Neo4jIdempotencyRepository` wraps `Neo4jIdempotencyStore` — not an independent implementation.
Needs decision: is the wrapper justified or just forwarding?

**010 · P3** — `InputModerationService` and `OutputModerationService` share `BLOCKLISTS` via
import but duplicate the regex-compilation `__init__` pattern. Merge into one `moderation.py`. −15 LOC.

---

## Could not check

- **Integration tests** not run: eval-stack containers were running and `integration_allowed` is false.
- **Demo game exercise paths**: no e2e log in `measurements/` to confirm which code paths `demo_game/game_controller` exercises; dispatch.py and trade-handler coverage could not be traced end-to-end.
- **Redis live paths**: `cache/redis_runtime.py` has 37.93% unit coverage; the uncovered `connect()`/`close()` branches require a live Redis container to exercise.

---

## Clean areas

`engines/llm/protocols.py` — well-designed ISP split across 3 adapters (ollama, mock, openai); passes threshold.
`engines/interaction/trade_handler.py` — pure functions, no protocol overhead.
`engines/idempotency/cleanup_scheduler.py` — simple, 80% coverage, no issues.
`cache/` overall (excluding `redis_runtime.py` coverage) — thin wrappers that do not over-abstract.
