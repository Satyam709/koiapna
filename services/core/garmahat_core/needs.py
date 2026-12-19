"""Needs and how much of each is already covered.

``alloc`` (a derived attribute) counts what tasks are carrying right now, per
line, so two dispatchers can never send the same 30 blankets twice. Every
change to a need checks ``rev``; a writer that lost the race re-reads and retries.

``updated_at`` moves only when people change the need: the matcher uses it as
the need's age, and our own bookkeeping must not make a stale need look fresh.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from garmahat_contracts.enums import NeedStatus, NeedType
from garmahat_contracts.events import EventType, NeedPayload
from garmahat_contracts.models import FoodLot, Need, Task

from .db import Cond, Repo, Row, Tx, stock_line_key

MEALS = "meals"
OUTREACH = "outreach"
ACTIVE = (NeedStatus.open, NeedStatus.partially_fulfilled)


def line_of(task: Task) -> str:
    """Which line of its need a task serves."""
    if task.need_id and task.item_type and task.size:
        return stock_line_key(task.item_type, task.size)
    return MEALS if task.offer_id else OUTREACH


def wanted(need: Need) -> dict[str, int]:
    """Line -> quantity still to be delivered. Empty once the need is closed."""
    if need.status not in ACTIVE:
        return {}
    if need.type is NeedType.items:
        out: dict[str, int] = {}
        for line in need.items or []:
            key = stock_line_key(line.item_type, line.size)
            out[key] = out.get(key, 0) + max(0, line.qty - line.fulfilled)
        return out
    if need.type is NeedType.meals:
        return {MEALS: max(0, (need.meals or 0) - need.meals_fulfilled)}
    return {OUTREACH: 1}


def allocated(row: Row[Need]) -> dict[str, int]:
    return dict(row.extra.get("alloc") or {})


def uncovered(row: Row[Need]) -> dict[str, int]:
    """Wanted and not yet on its way."""
    moving = allocated(row)
    return {k: n - moving.get(k, 0) for k, n in wanted(row.value).items() if n > moving.get(k, 0)}


def surplus(row: Row[Need]) -> dict[str, int]:
    """On its way but no longer wanted (the need was cut or closed)."""
    want = wanted(row.value)
    return {k: n - want.get(k, 0) for k, n in allocated(row).items() if n > want.get(k, 0)}


def _rev_guard(row: Row[Any]) -> tuple[list[Cond], int]:
    rev = row.extra.get("rev")
    return ([("rev", "missing", None)] if rev is None else [("rev", "=", rev)]), (rev or 0) + 1


def save_in(
    tx: Tx, row: Row[Need], changes: Mapping[str, Any] | None = None, alloc: Mapping[str, int] | None = None
) -> Need:
    """Update the need if nobody changed it since it was read; emits NEED_CHANGED for visible changes."""
    where, rev = _rev_guard(row)
    set_: dict[str, Any] = {**(changes or {}), "rev": rev}
    if alloc:
        moving = allocated(row)
        for key, n in alloc.items():
            moving[key] = moving.get(key, 0) + n
            if moving[key] < 0:
                raise ValueError(f"allocation of {key} went negative")
        set_["alloc"] = {k: n for k, n in moving.items() if n}
    tx.update(Need, row.value.need_id, set_=set_, where=where)
    after = row.value.model_copy(update=dict(changes or {}))
    if changes:
        tx.event(EventType.NEED_CHANGED, after.need_id, NeedPayload(need=after, previous=row.value))
    return after


def status_for(need: Need) -> NeedStatus:
    """Open, partially fulfilled or fulfilled, from what has been delivered."""
    if need.type is NeedType.items:
        done = sum(min(line.fulfilled, line.qty) for line in need.items or [])
        total = sum(line.qty for line in need.items or [])
    else:
        done, total = min(need.meals_fulfilled, need.meals or 0), need.meals or 0
    if done >= total:
        return NeedStatus.fulfilled
    return NeedStatus.partially_fulfilled if done else NeedStatus.open


def delivered_changes(need: Need, line: str, n: int) -> dict[str, Any]:
    """The need's fields after ``n`` more arrived on ``line``."""
    if n == 0:
        return {}
    changes: dict[str, Any] = {}
    if need.type is NeedType.items:
        items, left = [], n
        lines = need.items or []
        for i, entry in enumerate(lines):
            take = 0
            if stock_line_key(entry.item_type, entry.size) == line:
                last = not any(stock_line_key(e.item_type, e.size) == line for e in lines[i + 1 :])
                take = left if last else min(left, max(0, entry.qty - entry.fulfilled))
                left -= take
            items.append(entry.model_copy(update={"fulfilled": entry.fulfilled + take}))
        changes["items"] = items
    elif need.type is NeedType.meals:
        changes["meals_fulfilled"] = need.meals_fulfilled + n
    if need.status in ACTIVE:
        changes["status"] = (
            NeedStatus.fulfilled if need.type is NeedType.outreach else status_for(need.model_copy(update=changes))
        )
    return changes


def save_lot_in(tx: Tx, row: Row[FoodLot], changes: Mapping[str, Any], **extra: Any) -> FoodLot:
    """Same optimistic lock for food lots."""
    where, rev = _rev_guard(row)
    tx.update(FoodLot, row.value.offer_id, set_={**changes, **extra, "rev": rev}, where=where)
    return row.value.model_copy(update=dict(changes))


def active(repo: Repo) -> list[Row[Need]]:
    rows = [r for s in ACTIVE for r in repo.query_rows(Need, index="by_status", eq=("status", s.value))]
    return sorted(rows, key=lambda r: r.value.need_id)
