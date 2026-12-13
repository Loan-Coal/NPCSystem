"""
Layer: engines
Purpose: ActionService — idempotency-safe dispatcher for the nine action types.
         Wraps each handler call with preflight / finalize / release lifecycle.
Does NOT: perform graph I/O, define HTTP routes, or contain prompt strings.
"""

from __future__ import annotations

from uuid import UUID

from collections.abc import Awaitable, Callable
from typing import Any

from npc_engine.engines.action.models import ActionHandlerMap, ActionRequest, ActionResult
from npc_engine.engines.idempotency.service import IdempotencyServiceProtocol
from npc_engine.utils.errors import (
    ActionRejectedError,
    CurrencyInsufficientFundsError,
    EngineWiringError,
    ItemTransferValidationError,
    NodeNotFoundError,
    QuestTransitionError,
    RelationDeltaExceededError,
    ReputationNotFoundError,
)
from npc_engine.utils.logging import get_logger


_ACTION_PATH = "/v1/action"
_ACTION_METHOD = "ACTION"

_logger = get_logger(__name__)


class ActionService:
    """Dispatch action requests through idempotency lifecycle and type-keyed handlers.

    Args:
        idempotency: Idempotency service for preflight / finalize / release.
        handlers: Map from action ``type`` string to its async handler callable.
    """

    def __init__(
        self,
        idempotency: IdempotencyServiceProtocol,
        handlers: ActionHandlerMap,
    ) -> None:
        """Initialise ActionService with idempotency service and handler map."""
        self._idempotency = idempotency
        self._handlers = handlers

    async def execute(self, request: ActionRequest) -> ActionResult:
        """Dispatch the action with idempotency protection.

        Steps:
        1. Preflight — deduplicate on ``action_id``.
        2. Replay / conflict / in-flight path — return early or raise.
        3. Proceed — run the matched handler.
        4. Finalize — persist result for replay.  Release only on handler error.

        Args:
            request: Validated action request.

        Returns:
            ActionResult from the handler (or replayed from storage).

        Raises:
            ActionRejectedError: On business-rule violations or idempotency conflicts.
            EngineWiringError: When no handler is registered for the action type.
        """
        action_id_str = str(request.action_id)
        body_bytes = request.model_dump_json().encode()

        preflight = await self._idempotency.preflight(
            idempotency_key=action_id_str,
            method=_ACTION_METHOD,
            path=_ACTION_PATH,
            query_string="",
            body_bytes=body_bytes,
        )

        if preflight.decision == "replay":
            import json
            raw = json.loads(preflight.response_body or "{}")
            return ActionResult.model_validate(raw)

        if preflight.decision == "conflict":
            raise ActionRejectedError(
                code="ACTION_ID_REUSED",
                detail=f"action_id {action_id_str} was already used for a different request",
            )

        if preflight.decision == "in_flight":
            raise ActionRejectedError(
                code="ACTION_IN_PROGRESS",
                detail=f"action_id {action_id_str} is currently being processed",
            )

        try:
            action_type = request.action.type
            handler = self._handlers.get(action_type)
            if handler is None:
                raise EngineWiringError(
                    slots=(action_type,),
                    missing=f"a handler for action type '{action_type}' in ActionService.handlers",
                )
            result = await self._map_domain_errors(
                handler, request.action_id, request.player_id, request.action
            )
        except Exception:
            await self._idempotency.release(
                idempotency_key=action_id_str,
                method=_ACTION_METHOD,
                path=_ACTION_PATH,
                request_hash=preflight.request_hash,
            )
            raise

        try:
            await self._idempotency.finalize(
                idempotency_key=action_id_str,
                method=_ACTION_METHOD,
                path=_ACTION_PATH,
                request_hash=preflight.request_hash,
                status_code=200,
                response_body=result.model_dump_json(),
            )
        except Exception as exc:
            _logger.error(
                "action_finalize_failed",
                extra={"action_id": action_id_str, "error": str(exc)},
            )

        return result

    async def _map_domain_errors(
        self,
        handler: Callable[[UUID, str, Any], Awaitable[ActionResult]],
        action_id: UUID,
        player_id: str,
        action: Any,
    ) -> ActionResult:
        """Run handler and translate domain errors to ActionRejectedError.

        Args:
            handler: Async callable matching the ActionHandlerMap signature.
            action_id: Request action id.
            player_id: Acting player id.
            action: Validated action payload.

        Returns:
            ActionResult from the handler.

        Raises:
            ActionRejectedError: On known domain errors.
        """
        action_type = getattr(action, "type", "unknown")
        try:
            return await handler(action_id, player_id, action)
        except (NodeNotFoundError, ReputationNotFoundError) as exc:
            ids = _ids_from_action(action)
            raise ActionRejectedError(
                code="NOT_FOUND",
                detail=f"resource not found for action '{action_type}' on {ids}",
            ) from exc
        except CurrencyInsufficientFundsError as exc:
            ids = _ids_from_action(action)
            raise ActionRejectedError(
                code="INSUFFICIENT_FUNDS",
                detail=f"insufficient funds for player '{player_id}' on {ids}",
            ) from exc
        except ItemTransferValidationError as exc:
            ids = _ids_from_action(action)
            raise ActionRejectedError(
                code="ITEM_NOT_OWNED",
                detail=f"item not owned for action '{action_type}' on {ids}",
            ) from exc
        except RelationDeltaExceededError as exc:
            ids = _ids_from_action(action)
            raise ActionRejectedError(
                code="RELATION_LIMIT_REACHED",
                detail=f"relation delta exceeded for player '{player_id}' on {ids}",
            ) from exc
        except QuestTransitionError as exc:
            ids = _ids_from_action(action)
            raise ActionRejectedError(
                code=exc.code,
                detail=f"quest transition error for player '{player_id}' on {ids}",
                details=exc.unmet_objective_ids,
            ) from exc


def _ids_from_action(action: object) -> str:
    """Extract a human-readable id string from the action for error messages."""
    parts: list[str] = []
    for attr in ("npc_id", "item_id", "faction_id", "quest_id", "location_id"):
        val = getattr(action, attr, None)
        if val is not None:
            parts.append(f"{attr}='{val}'")
    return ", ".join(parts) if parts else "unknown"
