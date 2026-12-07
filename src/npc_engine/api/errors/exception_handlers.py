"""
Layer: api
Purpose: Canonical ErrorEnvelope exception handlers and their registration on the app.
Does NOT: define routes, middleware, or business logic; only maps exceptions to ErrorEnvelope responses.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from starlette.responses import JSONResponse

from .error_envelope import ErrorBody, ErrorDetail, ErrorEnvelope
from .llm_error_codes import llm_error_code
from npc_engine.utils.errors import (
    ActionRejectedError,
    ContentRatingViolationError,
    GraphUnavailableError,
    LLMRequestError,
    LLMTimeoutError,
)
from npc_engine.utils.logging import get_logger

_handler_logger = get_logger(__name__)

# Retryable: the request was fine, the infrastructure was not (R3.2, DEC-381).
GRAPH_UNAVAILABLE_STATUS: int = 503
LLM_ERROR_STATUS: int = 503

_LLM_ERROR_MESSAGES: dict[str, str] = {
    "llm_unavailable": "the language model is unavailable",
    "llm_timeout": "the language model timed out",
    "llm_invalid_output": "the language model returned an invalid reply",
    "llm_output_blocked": "the reply was blocked by the content rating",
}


async def _validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Convert FastAPI RequestValidationError to a canonical ErrorEnvelope (422).

    Args:
        request: Incoming FastAPI request.
        exc: The validation exception raised by FastAPI.

    Returns:
        JSONResponse with ErrorEnvelope shape and HTTP 422 status.
    """
    details = [
        ErrorDetail(field=".".join(str(s) for s in e["loc"]), reason=e["msg"])
        for e in exc.errors()
    ]
    return JSONResponse(
        status_code=422,
        content=ErrorEnvelope(
            error=ErrorBody(
                code="validation_error",
                message="request validation failed",
                details=details,
            )
        ).model_dump(),
    )


def _parse_dict_detail(detail: dict[str, Any]) -> tuple[str, str, list[ErrorDetail]] | None:
    """Extract code, message, and details from a known dict-shaped HTTPException detail.

    Returns None when the dict does not match either recognised shape, so the
    caller falls back to today's behaviour.
    """
    code: str | None = None
    if isinstance(detail.get("code"), str):
        code = detail["code"]
    elif isinstance(detail.get("error"), str):
        code = detail["error"]
    if code is None:
        return None

    message: str = str(detail.get("message", ""))
    raw = detail.get("detail")
    details: list[ErrorDetail]
    if raw is None:
        details = []
    elif isinstance(raw, str):
        details = [ErrorDetail(reason=raw)]
    elif isinstance(raw, list):
        details = [ErrorDetail(reason=str(item)) for item in raw]
    else:
        details = [ErrorDetail(reason=str(raw))]
    return code, message, details


async def _http_error_handler(request: Request, exc: HTTPException) -> JSONResponse:
    """Convert FastAPI HTTPException to a canonical ErrorEnvelope.

    Dict-shaped details carrying a 'code' or 'error' string key are promoted to
    first-class error codes rather than stringified (DEC-383).

    Args:
        request: Incoming FastAPI request.
        exc: The HTTP exception raised by route handlers or middleware.

    Returns:
        JSONResponse with ErrorEnvelope shape and the exception's status code.
    """
    parsed = _parse_dict_detail(exc.detail) if isinstance(exc.detail, dict) else None
    if parsed is not None:
        code, message, details = parsed
        body = ErrorBody(code=code, message=message, details=details)
    else:
        body = ErrorBody(
            code=f"http_{exc.status_code}",
            message=str(exc.detail) if exc.detail else "error",
        )
    return JSONResponse(
        status_code=exc.status_code,
        content=ErrorEnvelope(error=body).model_dump(),
    )


async def _internal_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """Convert unhandled exceptions to a canonical ErrorEnvelope (500).

    Never leaks stack traces or internal details to the caller.

    Args:
        request: Incoming FastAPI request.
        exc: The unhandled exception.

    Returns:
        JSONResponse with ErrorEnvelope shape and HTTP 500 status.
    """
    _handler_logger.error("unhandled_exception", extra={"exc": str(exc)})
    return JSONResponse(
        status_code=500,
        content=ErrorEnvelope(
            error=ErrorBody(code="internal_error", message="internal error")
        ).model_dump(),
    )


async def _action_rejected_handler(request: Request, exc: ActionRejectedError) -> JSONResponse:
    """Convert ActionRejectedError to a canonical ErrorEnvelope (404 or 409).

    NOT_FOUND and QUEST_NOT_FOUND map to 404; every other code maps to 409.

    Args:
        request: Incoming FastAPI request.
        exc: ActionRejectedError from ActionService.

    Returns:
        JSONResponse with ErrorEnvelope shape.
    """
    status = 404 if exc.code in ("NOT_FOUND", "QUEST_NOT_FOUND") else 409
    details = [ErrorDetail(reason=d) for d in exc.details]
    return JSONResponse(
        status_code=status,
        content=ErrorEnvelope(
            error=ErrorBody(code=exc.code, message=exc.detail, details=details)
        ).model_dump(),
    )


async def _content_rating_violation_handler(request: Request, exc: ContentRatingViolationError) -> JSONResponse:
    """Convert ContentRatingViolationError to a canonical ErrorEnvelope (422).

    Args:
        request: Incoming FastAPI request.
        exc: The content rating violation raised by the dialogue handler.

    Returns:
        JSONResponse with ErrorEnvelope shape and HTTP 422 status.
    """
    return JSONResponse(
        status_code=422,
        content=ErrorEnvelope(
            error=ErrorBody(code="content_rating_violation", message=str(exc))
        ).model_dump(),
    )


async def _llm_error_handler(request: Request, exc: LLMTimeoutError | LLMRequestError) -> JSONResponse:
    """Convert LLMTimeoutError and LLMRequestError to a canonical ErrorEnvelope (503).

    503 so the client can distinguish "retry the LLM call later" from a request bug.
    The message is fixed per code; str(exc) is never echoed to avoid leaking model
    internals (same reasoning as _graph_unavailable_handler).

    Args:
        request: Incoming FastAPI request.
        exc: LLM timeout or request error raised by an engine.

    Returns:
        JSONResponse with ErrorEnvelope shape and HTTP 503 status.
    """
    code = llm_error_code(exc)
    _handler_logger.error("llm_error", extra={"code": code, "exc": str(exc)})
    return JSONResponse(
        status_code=LLM_ERROR_STATUS,
        content=ErrorEnvelope(
            error=ErrorBody(code=code, message=_LLM_ERROR_MESSAGES[code])
        ).model_dump(),
    )


async def _graph_unavailable_handler(request: Request, exc: GraphUnavailableError) -> JSONResponse:
    """Convert GraphUnavailableError to a canonical ErrorEnvelope (503).

    503 rather than 500 so a client can tell "retry in a moment" from "your
    request is broken" — the Unreal DemoGame relies on that distinction (R3.2).

    The message is fixed rather than str(exc): the error renders its uri and
    cause, and echoing a domain error's __str__ leaks the internal bolt endpoint
    (L1-02 / SEV-16). The full detail goes to the server log instead.

    Args:
        request: Incoming FastAPI request.
        exc: The graph outage raised at the Neo4j driver boundary.

    Returns:
        JSONResponse with ErrorEnvelope shape and HTTP 503 status.
    """
    _handler_logger.error("graph_unavailable", extra={"exc": str(exc)})
    return JSONResponse(
        status_code=GRAPH_UNAVAILABLE_STATUS,
        content=ErrorEnvelope(
            error=ErrorBody(code="graph_unavailable", message="graph database unavailable")
        ).model_dump(),
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Register the canonical ErrorEnvelope exception handlers on the app.

    Registered before middleware so they apply to all errors.

    Args:
        app: The FastAPI application to attach handlers to.
    """
    app.add_exception_handler(RequestValidationError, _validation_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(HTTPException, _http_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(ActionRejectedError, _action_rejected_handler)  # type: ignore[arg-type]
    app.add_exception_handler(ContentRatingViolationError, _content_rating_violation_handler)  # type: ignore[arg-type]
    app.add_exception_handler(GraphUnavailableError, _graph_unavailable_handler)  # type: ignore[arg-type]
    app.add_exception_handler(LLMTimeoutError, _llm_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(LLMRequestError, _llm_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, _internal_error_handler)
