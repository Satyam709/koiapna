"""The one source of time, so tests can move it.

Times are whole seconds: ISO strings then sort correctly as DynamoDB keys
("...00Z" vs "...00.5Z" would not). Ordering inside a second comes from the
event id, which is a ULID that always increases within a process.
"""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime

from garmahat_contracts.ids import new_id

_lock = threading.Lock()
_last_ms = 0


def now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def iso(at: datetime) -> str:
    return at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_event_id() -> str:
    """Event ids strictly increase within a process, even inside one millisecond."""
    global _last_ms
    with _lock:
        _last_ms = max(_last_ms + 1, time.time_ns() // 1_000_000)
        return new_id("evt", now_ms=_last_ms)
