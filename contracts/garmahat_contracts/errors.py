"""The single error shape: ``{"error": {"code": "<SNAKE_CASE>", "message": "..."}}``.

A 409 on a task action also carries ``current``: the task as the server sees it,
so the client can show "Already claimed by Van 2" and drop the queued action.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Final

from pydantic import Field

from .common import ContractModel
from .models import Task


class ErrorCode(StrEnum):
    VALIDATION_ERROR = "VALIDATION_ERROR"
    UNAUTHORIZED = "UNAUTHORIZED"
    FORBIDDEN = "FORBIDDEN"
    NOT_FOUND = "NOT_FOUND"
    # 409 conflicts
    ALREADY_CLAIMED = "ALREADY_CLAIMED"
    VERSION_CONFLICT = "VERSION_CONFLICT"
    INVALID_TRANSITION = "INVALID_TRANSITION"
    INSUFFICIENT_STOCK = "INSUFFICIENT_STOCK"
    KIT_EMPTY = "KIT_EMPTY"
    REPLAY_ALREADY_RUNNING = "REPLAY_ALREADY_RUNNING"
    # request body problems
    PAYLOAD_TOO_LARGE = "PAYLOAD_TOO_LARGE"
    UNSUPPORTED_MEDIA_TYPE = "UNSUPPORTED_MEDIA_TYPE"
    IDEMPOTENCY_KEY_REUSED = "IDEMPOTENCY_KEY_REUSED"
    # business rules (422)
    TOO_LATE = "TOO_LATE"
    CHECKLIST_REQUIRED = "CHECKLIST_REQUIRED"
    ITEM_REJECTED = "ITEM_REJECTED"
    CHECK_EXPIRED = "CHECK_EXPIRED"
    FSSAI_REQUIRED = "FSSAI_REQUIRED"
    NOT_VETTED = "NOT_VETTED"
    # other
    NOT_DEMO_STAGE = "NOT_DEMO_STAGE"
    RATE_LIMITED = "RATE_LIMITED"
    INTERNAL = "INTERNAL"


ERROR_STATUS: Final[dict[ErrorCode, int]] = {
    ErrorCode.VALIDATION_ERROR: 422,
    ErrorCode.UNAUTHORIZED: 401,
    ErrorCode.FORBIDDEN: 403,
    ErrorCode.NOT_DEMO_STAGE: 403,
    ErrorCode.NOT_VETTED: 403,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.ALREADY_CLAIMED: 409,
    ErrorCode.VERSION_CONFLICT: 409,
    ErrorCode.INVALID_TRANSITION: 409,
    ErrorCode.INSUFFICIENT_STOCK: 409,
    ErrorCode.KIT_EMPTY: 409,
    ErrorCode.REPLAY_ALREADY_RUNNING: 409,
    ErrorCode.PAYLOAD_TOO_LARGE: 413,
    ErrorCode.UNSUPPORTED_MEDIA_TYPE: 415,
    ErrorCode.IDEMPOTENCY_KEY_REUSED: 422,
    ErrorCode.TOO_LATE: 422,
    ErrorCode.CHECKLIST_REQUIRED: 422,
    ErrorCode.ITEM_REJECTED: 422,
    ErrorCode.CHECK_EXPIRED: 422,
    ErrorCode.FSSAI_REQUIRED: 422,
    ErrorCode.RATE_LIMITED: 429,
    ErrorCode.INTERNAL: 500,
}


class ErrorBody(ContractModel):
    code: ErrorCode
    message: str = Field(description="Human-readable English text. Safe to show; never a stack trace.")
    details: dict[str, Any] | None = Field(
        default=None, description="Optional machine-readable extras, e.g. field errors or `safe_until`."
    )


class ErrorResponse(ContractModel):
    error: ErrorBody


class ConflictResponse(ContractModel):
    """409 on a task action. ``current`` is the task as stored now."""

    error: ErrorBody
    current: Task


def error(code: ErrorCode, message: str, **details: Any) -> tuple[int, ErrorResponse]:
    """Build ``(status, body)`` for an error. Used by the API layer."""
    body = ErrorBody(code=code, message=message, details=details or None)
    return ERROR_STATUS[code], ErrorResponse(error=body)
