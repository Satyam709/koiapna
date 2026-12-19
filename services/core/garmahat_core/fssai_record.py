"""CORE-8: food donation record in the style of Schedule 2, FSSAI Surplus Food Regulations 2019.

One CSV row per delivery of a food lot: donor, recipient, date, items, quantity, time (IST), as in
the example under ``GET /food-offers/{offer_id}/fssai-record`` in the OpenAPI file.
"""

from __future__ import annotations

import csv
import io

from garmahat_contracts.enums import TaskKind
from garmahat_contracts.events import Event, EventType, TaskPayload
from garmahat_contracts.models import FoodLot, Task
from garmahat_contracts.rules import IST

from .db import Repo

COLUMNS = ["donor", "recipient", "date", "items", "quantity", "time"]


def rows(lot: FoodLot, deliveries: list[Event]) -> list[dict[str, str]]:
    out = []
    for evt in sorted(deliveries, key=lambda e: (e.ts, e.event_id)):
        p = TaskPayload.model_validate(evt.payload)
        if evt.type is not EventType.TASK_DELIVERED or p.task.kind is not TaskKind.meals:
            continue
        if p.task.offer_id != lot.offer_id:
            continue
        local = evt.ts.astimezone(IST)
        out.append(
            {
                "donor": lot.donor_ref,
                "recipient": p.task.drop.name,
                "date": local.date().isoformat(),
                "items": "; ".join(lot.dishes),
                "quantity": str(p.delivered_qty if p.delivered_qty is not None else p.task.qty),
                "time": local.strftime("%H:%M"),
            }
        )
    return out


def to_csv(records: list[dict[str, str]]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
    return buf.getvalue()


def record_csv(repo: Repo, offer_id: str) -> str:
    """Raises NotFound for an unknown lot. Scans tasks: one lot has a handful of them."""
    lot = repo.get(FoodLot, offer_id)
    deliveries = [
        evt
        for task in repo.scan(Task)
        if task.offer_id == offer_id and task.kind is TaskKind.meals
        for evt in repo.query(Event, eq=("entity_id", task.task_id))
        if evt.type is EventType.TASK_DELIVERED
    ]
    return to_csv(rows(lot, deliveries))
