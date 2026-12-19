"""CloudWatch metrics (Embedded Metric Format), derived from events. Definitions: contracts/events.md."""

from __future__ import annotations

import json
import sys
import time

from garmahat_contracts.enums import ItemType, Outcome, TaskKind
from garmahat_contracts.events import (
    METRIC_NAMES,
    METRIC_NAMESPACE,
    Event,
    EventType,
    FoodPayload,
    StockPayload,
    TaskPayload,
)

from . import config


def emit(name: str, value: float) -> None:
    if name not in METRIC_NAMES:
        raise ValueError(f"unknown metric {name}")
    line = {
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [
                {
                    "Namespace": METRIC_NAMESPACE,
                    "Dimensions": [["Stage"]],
                    "Metrics": [{"Name": name, "Unit": "None" if name == "MinutesToHelp" else "Count"}],
                }
            ],
        },
        "Stage": config.stage(),
        name: value,
    }
    sys.stdout.write(json.dumps(line) + "\n")


def metrics_for(evt: Event) -> dict[str, float]:
    payload = evt.typed_payload()
    if isinstance(payload, TaskPayload):
        task = payload.task
        if evt.type is EventType.TASK_REROUTED:
            return {"Reroutes": 1}
        if evt.type is EventType.TASK_ESCALATED:
            return {"TasksEscalated": 1}
        if evt.type is not EventType.TASK_DELIVERED:
            return {}
        qty = payload.delivered_qty or 0
        if task.kind is TaskKind.outreach:
            helped = payload.outcome is Outcome.declined_helped
            return {"DeclinedHelped": 1, "BlanketsDelivered": 1} if helped else {}
        if task.kind is TaskKind.meals:
            late = task.safe_until is not None and evt.ts > task.safe_until
            return {"ExpiredFoodDelivered": 1} if late else {"MealsRescued": qty}
        return {"BlanketsDelivered": qty} if task.item_type is ItemType.blanket else {}
    if isinstance(payload, FoodPayload) and evt.type is EventType.FOOD_EXPIRED:
        return {"MealsExpired": payload.portions or 0}
    if isinstance(payload, StockPayload) and not payload.stock.is_balanced():
        return {"LedgerImbalance": 1}
    if evt.type is EventType.CASE_MERGED:
        return {"DuplicateReports": 1}
    return {}


def record(evt: Event) -> None:
    for name, value in metrics_for(evt).items():
        emit(name, value)
