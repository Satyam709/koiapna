"""Exceptions -> the one error shape. Nothing else ever builds an error response."""

from __future__ import annotations

from typing import Any

from garmahat_contracts.errors import ERROR_STATUS, ConflictResponse, ErrorBody, ErrorCode, error
from garmahat_contracts.models import Task
from pydantic import ValidationError

from ..db import ConditionFailed, Contention, NotFound
from ..notify import logger


class ApiError(Exception):
    """A business-rule refusal. ``current`` is set for 409s on a task action."""

    def __init__(self, code: ErrorCode, message: str, current: Task | None = None, **details: Any) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.current = current
        self.details = details


def validation_details(exc: ValidationError) -> dict[str, Any]:
    fields: dict[str, str] = {}
    for err in exc.errors(include_url=False, include_context=False, include_input=False):
        fields[".".join(str(p) for p in err["loc"]) or "body"] = err["msg"]
    return fields


def to_response(exc: Exception) -> tuple[int, dict[str, Any]]:
    """``(status, body)`` for any exception. Unknown ones become a bare 500 and are logged."""
    if isinstance(exc, ApiError):
        if exc.current is not None:
            body = ConflictResponse(
                error=ErrorBody(code=exc.code, message=exc.message, details=exc.details or None),
                current=exc.current,
            )
            return ERROR_STATUS[exc.code], body.model_dump(mode="json")
        status, response = error(exc.code, exc.message, **exc.details)
    elif isinstance(exc, ValidationError):
        status, response = error(
            ErrorCode.VALIDATION_ERROR, "Some fields are missing or invalid.", fields=validation_details(exc)
        )
    elif isinstance(exc, NotFound):
        status, response = error(ErrorCode.NOT_FOUND, f"{exc.kind} {exc.key} was not found.")
    elif isinstance(exc, ConditionFailed):
        status, response = error(ErrorCode.VERSION_CONFLICT, "This record changed. Reload it and try again.")
    elif isinstance(exc, Contention):
        status, response = error(ErrorCode.RATE_LIMITED, "Very busy right now. Try again in a moment.")
    else:
        logger.error("unhandled error", exc_info=exc)
        status, response = error(ErrorCode.INTERNAL, "Something went wrong on our side. Please try again.")
    return status, response.model_dump(mode="json")
