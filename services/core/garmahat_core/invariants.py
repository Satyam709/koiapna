"""The four promises checked after every night (contracts/events.md): 0, 0, balanced, 0."""

from __future__ import annotations

from collections.abc import Iterable

from garmahat_contracts.enums import CaseStatus, TaskKind
from garmahat_contracts.events import Event, EventType, TaskPayload
from garmahat_contracts.models import Case, Invariants, Item, StockLine, Task
from garmahat_contracts.rules import ITEM_TERMINAL, TASK_TERMINAL

from .db import Repo

_TAKEN = (EventType.TASK_CLAIMED, EventType.TASK_ASSIGNED)
_FREED = (EventType.TASK_RELEASED, EventType.TASK_TIMEOUT, EventType.TASK_CANCELLED)


def double_claims(events: Iterable[Event]) -> int:
    """Times a task was taken while someone already held it."""
    held: set[str] = set()
    doubles = 0
    for evt in sorted(events, key=lambda e: (e.ts, e.event_id)):
        if evt.type in _TAKEN:
            doubles += evt.entity_id in held
            held.add(evt.entity_id)
        elif evt.type in _FREED:
            held.discard(evt.entity_id)
    return doubles


def expired_food_delivered(events: Iterable[Event]) -> int:
    late = 0
    for evt in events:
        if evt.type is EventType.TASK_DELIVERED:
            payload = TaskPayload.model_validate(evt.payload)
            safe_until = payload.task.safe_until
            late += payload.task.kind is TaskKind.meals and safe_until is not None and evt.ts > safe_until
    return late


def unresolved(repo: Repo) -> list[str]:
    """Ids of everything that has not ended. Scans whole tables: for demos and tests, not for a request."""
    return [
        *(i.item_code for i in repo.scan(Item) if i.status not in ITEM_TERMINAL),
        *(c.case_id for c in repo.scan(Case) if c.status not in (CaseStatus.closed, CaseStatus.merged)),
        *(t.task_id for t in repo.scan(Task) if t.status not in TASK_TERMINAL),
    ]


def check(repo: Repo) -> Invariants:
    events = repo.scan(Event)
    return Invariants(
        double_claims=double_claims(events),
        expired_food_delivered=expired_food_delivered(events),
        ledger_balanced=all(line.is_balanced() for line in repo.scan(StockLine)),
        unresolved=len(unresolved(repo)),
    )
