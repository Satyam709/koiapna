"""Numbers fixed by the spec, and the state machines the server enforces.

These are shared on purpose: the server rejects an invalid transition with 409,
and the web app uses the same table to decide which buttons to show and how
to replay its offline queue. ``ts/constants.ts`` is generated from this file.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import Final
from zoneinfo import ZoneInfo

from .enums import ItemStatus, ScanEvent, TaskAction, TaskStatus

IST: Final = ZoneInfo("Asia/Kolkata")

# --------------------------------------------------------------------------- spec numbers
CLAIM_WAIT_SECONDS: Final = 180
MAX_CANDIDATES: Final = 3
DEDUP_RADIUS_M: Final = 150
DEDUP_WINDOW_MINUTES: Final = 45
FOOD_MARGIN_MINUTES: Final = 30
COLD_NIGHT_THRESHOLD_C: Final = 7.0
PICKUP_BATCH_MIN_ITEMS: Final = 5
FOLLOWUP_AFTER_MINUTES: Final = 60
REPLAY_SPEED: Final = 20
BUNDLE_MAX_DETOUR_MINUTES: Final = 8
STALE_NEED_FRESH_HOURS: Final = 1
STALE_NEED_OLD_HOURS: Final = 3
IDEMPOTENCY_TTL_HOURS: Final = 24
ITEM_CHECK_TTL_HOURS: Final = 24

# Uploads. API Gateway -> Lambda carries the body base64-encoded inside a 6 MB
# payload limit, so the largest raw file that fits is ~4.4 MB. We cap at 4 MB
# and the web app compresses photos to <= 2 MB before upload.
MAX_UPLOAD_BYTES: Final = 4 * 1024 * 1024
IMAGE_CONTENT_TYPES: Final = ("image/jpeg", "image/png", "image/webp")
AUDIO_CONTENT_TYPES: Final = ("audio/webm", "audio/ogg", "audio/mp4", "audio/mpeg", "audio/wav")

# DUSIB hand-off (citizen's own phone places the call; we never call or message it).
DUSIB_HELPLINE: Final = "14461"
DUSIB_WHATSAPP: Final = "+919871013284"
CHILDLINE: Final = "1098"
POLICE: Final = "112"
AMBULANCE: Final = "102"

# --------------------------------------------------------------------------- task state machine
TASK_TRANSITIONS: Final[dict[TaskStatus, frozenset[TaskStatus]]] = {
    TaskStatus.offered: frozenset({TaskStatus.claimed, TaskStatus.expired, TaskStatus.escalated, TaskStatus.cancelled}),
    TaskStatus.claimed: frozenset({TaskStatus.picked, TaskStatus.offered, TaskStatus.cancelled}),
    TaskStatus.picked: frozenset({TaskStatus.delivered}),
    TaskStatus.escalated: frozenset({TaskStatus.claimed, TaskStatus.cancelled, TaskStatus.expired}),
    TaskStatus.delivered: frozenset(),
    TaskStatus.expired: frozenset(),
    TaskStatus.cancelled: frozenset(),
}

TASK_TERMINAL: Final = frozenset({TaskStatus.delivered, TaskStatus.expired, TaskStatus.cancelled})

# What each API action does to the task status. ``decline`` does not change the
# status: it tells the workflow to ask the next candidate.
TASK_ACTION_EFFECT: Final[dict[TaskAction, tuple[frozenset[TaskStatus], TaskStatus | None]]] = {
    TaskAction.claim: (frozenset({TaskStatus.offered}), TaskStatus.claimed),
    TaskAction.decline: (frozenset({TaskStatus.offered}), None),
    TaskAction.pickup: (frozenset({TaskStatus.claimed}), TaskStatus.picked),
    TaskAction.deliver: (frozenset({TaskStatus.picked}), TaskStatus.delivered),
    TaskAction.release: (frozenset({TaskStatus.claimed}), TaskStatus.offered),
    TaskAction.assign: (frozenset({TaskStatus.offered, TaskStatus.escalated}), TaskStatus.claimed),
    TaskAction.cancel: (
        frozenset({TaskStatus.offered, TaskStatus.claimed, TaskStatus.escalated}),
        TaskStatus.cancelled,
    ),
}


def can_transition(current: TaskStatus, to: TaskStatus) -> bool:
    return to in TASK_TRANSITIONS[current]


def action_allowed(action: TaskAction, current: TaskStatus) -> bool:
    allowed_from, _ = TASK_ACTION_EFFECT[action]
    return current in allowed_from


# --------------------------------------------------------------------------- item chain of custody
ITEM_TRANSITIONS: Final[dict[ItemStatus, frozenset[ItemStatus]]] = {
    ItemStatus.checked: frozenset({ItemStatus.received, ItemStatus.in_transit, ItemStatus.rejected}),
    ItemStatus.received: frozenset({ItemStatus.bundled, ItemStatus.in_transit, ItemStatus.rejected}),
    ItemStatus.bundled: frozenset({ItemStatus.in_transit, ItemStatus.received}),
    ItemStatus.in_transit: frozenset({ItemStatus.received, ItemStatus.delivered}),
    ItemStatus.delivered: frozenset(),
    ItemStatus.rejected: frozenset(),
}

ITEM_TERMINAL: Final = frozenset({ItemStatus.delivered, ItemStatus.rejected})

SCAN_TO_STATUS: Final[dict[ScanEvent, ItemStatus]] = {
    ScanEvent.received: ItemStatus.received,
    ScanEvent.bundled: ItemStatus.bundled,
    ScanEvent.picked: ItemStatus.in_transit,
    ScanEvent.delivered: ItemStatus.delivered,
    ScanEvent.rejected: ItemStatus.rejected,
}


def scan_allowed(current: ItemStatus, event: ScanEvent) -> bool:
    return SCAN_TO_STATUS[event] in ITEM_TRANSITIONS[current]


# --------------------------------------------------------------------------- time
NIGHT_START_IST: Final = time(18, 0)
NIGHT_END_IST: Final = time(8, 0)


def night_window(night_of: date) -> tuple[datetime, datetime]:
    """UTC bounds of the night of ``night_of``: 18:00 IST that day to 08:00 IST the next."""
    start = datetime.combine(night_of, NIGHT_START_IST, tzinfo=IST)
    end = datetime.combine(night_of + timedelta(days=1), NIGHT_END_IST, tzinfo=IST)
    return start.astimezone(UTC), end.astimezone(UTC)


def night_of(at: datetime) -> date:
    """Which night a UTC instant belongs to. Before 08:00 IST counts as the previous night."""
    local = at.astimezone(IST)
    return local.date() - timedelta(days=1) if local.time() < NIGHT_END_IST else local.date()
