"""A business rule said no. The API turns these into the contract's error body."""

from __future__ import annotations

from typing import Any

from garmahat_contracts.errors import ErrorCode
from garmahat_contracts.models import Task


class Refusal(Exception):
    """``current`` is set for conflicts on a task action (409 carries the stored task)."""

    def __init__(self, code: ErrorCode, message: str, current: Task | None = None, **details: Any) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.current = current
        self.details = details


class TaskConflict(Refusal):
    """The task is not in a state that allows this action."""

    current: Task
