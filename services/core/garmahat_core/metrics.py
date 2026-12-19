"""CORE-8: the night's numbers from the Events log (definitions: contracts/events.md).

Pure functions over events, so ``GET /metrics/night``, the morning report and the replay all
compute the same thing. Double claims and expired food reuse ``invariants`` so the two never
disagree.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime
from statistics import median

from garmahat_contracts.enums import ItemType, Outcome, TaskKind
from garmahat_contracts.events import CasePayload, Event, EventType, FoodPayload, StockPayload, TaskPayload
from garmahat_contracts.models import NightMetrics
from garmahat_contracts.rules import night_window

from . import invariants
from .db import Repo

_BLANKET_TASKS = (TaskKind.items, TaskKind.pickup_batch)


def events_for_night(repo: Repo, night_of: date) -> list[Event]:
    """The whole night in order, from the Events table's ``by_night`` index."""
    return repo.query(Event, index="by_night", eq=("night_of", night_of.isoformat()))


def night_metrics(events: Iterable[Event], night_of: date) -> NightMetrics:
    start, end = night_window(night_of)
    night = sorted((e for e in events if start <= e.ts < end), key=lambda e: (e.ts, e.event_id))

    blankets = meals_rescued = meals_expired = 0
    created = merged = reroutes = declined_helped = 0
    reported_at: dict[str, datetime] = {}
    merged_cases: set[str] = set()
    first_help: dict[str, datetime] = {}
    last_stock: dict[str, StockPayload] = {}

    for evt in night:
        match evt.type:
            case EventType.TASK_DELIVERED:
                p = TaskPayload.model_validate(evt.payload)
                task, qty = p.task, p.delivered_qty or 0
                item_type = task.item_type or p.item_type
                if task.kind in _BLANKET_TASKS and item_type is ItemType.blanket:
                    blankets += qty
                elif task.kind is TaskKind.meals and task.safe_until is not None and evt.ts <= task.safe_until:
                    meals_rescued += qty
                elif task.kind is TaskKind.outreach:
                    if p.outcome is Outcome.declined_helped:
                        declined_helped += 1
                        blankets += 1  # one kit blanket
                    if task.case_id is not None:
                        first_help.setdefault(task.case_id, evt.ts)
            case EventType.FOOD_EXPIRED:
                meals_expired += FoodPayload.model_validate(evt.payload).portions or 0
            case EventType.CASE_CREATED:
                created += 1
                reported_at[evt.entity_id] = CasePayload.model_validate(evt.payload).case.reported_at
            case EventType.CASE_MERGED:
                merged += 1
                merged_cases.add(evt.entity_id)
            case EventType.TASK_REROUTED:
                reroutes += 1
            case EventType.STOCK_CHANGED:
                last_stock[evt.entity_id] = StockPayload.model_validate(evt.payload)
            case _:
                pass

    waits = [
        (first_help[cid] - reported).total_seconds() / 60
        for cid, reported in reported_at.items()
        if cid in first_help and cid not in merged_cases
    ]
    return NightMetrics(
        night_of=night_of,
        blankets_delivered=blankets,
        meals_rescued=meals_rescued,
        meals_expired=meals_expired,
        median_minutes_to_help=round(median(waits), 1) if waits else None,
        duplicate_pct=round(100 * merged / created, 1) if created else 0.0,
        reroutes=reroutes,
        declined_helped=declined_helped,
        double_claims=invariants.double_claims(night),
        expired_food_delivered=invariants.expired_food_delivered(night),
        ledger_balanced=all(p.stock.is_balanced() for p in last_stock.values()),
    )
