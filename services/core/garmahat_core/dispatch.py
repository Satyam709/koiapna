"""Turns open needs into tasks: matcher plan -> one transaction per task -> workflow.

Creating a task reserves everything it will carry **in the same transaction**:
stock (``available >= n``), the need's uncovered quantity, and the food lot's
portions. Losing any of those races re-plans from fresh data.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

from garmahat_contracts.enums import (
    CaseStatus,
    FoodLotStatus,
    ItemStatus,
    NeedType,
    Risk,
    TaskKind,
    TaskStatus,
)
from garmahat_contracts.events import CasePayload, EventType, FoodPayload
from garmahat_contracts.ids import new_id
from garmahat_contracts.models import Case, FoodLot, Item, Need, Org, Site, StockLine, Stop, Task, Volunteer

from . import clock, custody, food, geo, ledger, lots, matcher, needs, stepfn, tasks
from .db import ConditionFailed, Repo, Row, Tx, retrying, stock_line_key
from .geo import Point
from .matcher import Allocation, Eta
from .notify import logger

ITEMS_PER_TASK = 25  # donated items tracked per task; keeps the transaction under DynamoDB's 100 writes
OUTREACH_TARGET_MINUTES = {Risk.HIGH: 60, Risk.MEDIUM: 90, Risk.LOW: 120}


def eta_lookup(origins: Sequence[Point], dests: Sequence[Point]) -> Eta:
    """One route-matrix call, then lookups. Unknown pairs fall back to the estimate."""
    starts, ends = list(dict.fromkeys(origins)), list(dict.fromkeys(dests))
    grid = geo.route_matrix(starts, ends)
    table = {(a, b): grid[i][j] for i, a in enumerate(starts) for j, b in enumerate(ends)}
    return lambda a, b: table[(a, b)] if (a, b) in table else geo.estimate_minutes(a, b)


def fssai_orgs(repo: Repo) -> set[str]:
    return {o.org_id for o in repo.scan(Org) if o.fssai_reg_no}


def on_shift(repo: Repo) -> list[Volunteer]:
    return [v for v in repo.scan(Volunteer) if v.on_shift]


def max_load(volunteers: Sequence[Volunteer]) -> int:
    return max((v.capacity for v in volunteers if v.capacity > 0), default=120)


def site_stop(site: Site) -> Stop:
    return Stop(site_id=site.site_id, name=site.name, lat=site.lat, lng=site.lng, address=None)


def drop_stop(repo: Repo, need: Need) -> Stop:
    site = repo.find(Site, need.site_id) if need.site_id else None
    if site:
        return site_stop(site)
    name = f"Street report {need.case_id}" if need.case_id else "Drop point"
    return Stop(site_id=None, name=name, lat=need.lat, lng=need.lng, address=None)


def new_task(need: Need, kind: TaskKind, qty: int, pickup: Stop, drop: Stop, deadline: datetime, **fields: Any) -> Task:
    now = clock.now()
    blank: dict[str, Any] = dict.fromkeys(
        (
            "offer_id", "case_id", "item_type", "size", "safe_until", "offered_to", "volunteer_id",
            "volunteer_name", "bundle_id", "outcome", "proof_key", "receipt",
        )
    )  # fmt: skip
    return Task(
        **{
            **blank,
            "task_id": new_id("tsk"),
            "kind": kind,
            "need_id": need.need_id,
            "item_codes": [],
            "pickup": pickup,
            "drop": drop,
            "qty": qty,
            "deadline": deadline,
            "status": TaskStatus.offered,
            "candidates_tried": 0,
            "version": 0,
            "explanation": "",
            "created_at": now,
            "updated_at": now,
            **fields,
        }
    )


def _commit_new(tx: Tx, task: Task, **extra: Any) -> Task:
    tx.put(task, new=True, extra={"wf_active": True, "base_explanation": task.explanation, **extra})
    tx.after_commit(lambda: stepfn.start(task.task_id, 0))
    tx.commit()
    return task


# --------------------------------------------------------------------------- items
def _items_on_shelf(repo: Repo, allocation: Allocation) -> list[Item]:
    """Citizen items at the pickup point that can travel with this task, oldest first."""
    waiting = [
        item
        for item in repo.query(Item, index="by_holder", eq=("holder_site_id", allocation.source_id))
        if (item.item_type, item.size) == (allocation.item_type, allocation.size)
        and item.status is ItemStatus.received
        and item.task_id is None
    ]
    return custody.best_fit(waiting[:ITEMS_PER_TASK], allocation.qty)


def _create_items_task(repo: Repo, row: Row[Need], allocation: Allocation, sites: dict[str, Site]) -> Task:
    assert allocation.item_type and allocation.size
    items = _items_on_shelf(repo, allocation)
    task = new_task(
        row.value,
        TaskKind.items,
        allocation.qty,
        site_stop(sites[allocation.source_id]),
        drop_stop(repo, row.value),
        row.value.deadline,
        item_type=allocation.item_type,
        size=allocation.size,
        item_codes=[i.item_code for i in items],
        explanation=allocation.explanation,
    )
    tx = repo.tx()
    needs.save_in(tx, row, alloc={needs.line_of(task): task.qty})
    ledger.reserve_in(tx, allocation.source_id, allocation.item_type, allocation.size, task.qty, task.task_id)
    for item in items:
        tx.update(
            Item,
            item.item_code,
            set_={"task_id": task.task_id},
            where=[("task_id", "missing", None), ("status", "=", ItemStatus.received.value)],
        )
    return _commit_new(tx, task)


# --------------------------------------------------------------------------- meals
def food_plan(repo: Repo, lot: FoodLot, rows: Sequence[Row[Need]]) -> tuple[list[Allocation], float, float | None]:
    """``(plan, minutes for the nearest van to reach the kitchen, fastest drive to any meal need)``."""
    orgs = fssai_orgs(repo)
    vans = [v for v in on_shift(repo) if v.org_id in orgs]
    meal_needs = [r for r in rows if r.value.type is NeedType.meals]
    kitchen = geo.point(lot)
    to_kitchen = geo.route_matrix([geo.point(v) for v in vans], [kitchen])
    pickup_minutes = min((row[0] for row in to_kitchen), default=0.0)
    eta = eta_lookup([kitchen], [geo.point(r.value) for r in meal_needs])
    open_rows = [r for r in meal_needs if needs.uncovered(r)]
    plan = matcher.match_meals(
        lot,
        [r.value for r in open_rows],
        clock.now(),
        eta=eta,
        want={r.value.need_id: needs.uncovered(r).get(needs.MEALS, 0) for r in open_rows},
        names={s.site_id: s.name for s in repo.scan(Site)},
        pickup_minutes=pickup_minutes,
        max_load=max_load(vans),
    )
    fastest = min((eta(kitchen, geo.point(r.value)) for r in open_rows), default=None)
    return plan, pickup_minutes, fastest


def _create_meals_task(repo: Repo, need: Row[Need], lot: Row[FoodLot], allocation: Allocation) -> Task:
    safe_until = lot.value.safe_until
    kitchen = Stop(site_id=None, name="Kitchen pickup", lat=lot.value.lat, lng=lot.value.lng, address=None)
    task = new_task(
        need.value,
        TaskKind.meals,
        allocation.qty,
        kitchen,
        drop_stop(repo, need.value),
        min(need.value.deadline, food.latest_arrival(safe_until)),
        offer_id=lot.value.offer_id,
        safe_until=safe_until,
        explanation=allocation.explanation,
    )
    tx = repo.tx()
    needs.save_in(tx, need, alloc={needs.MEALS: task.qty})
    changes = {
        "portions_allocated": lot.value.portions_allocated + task.qty,
        "status": FoodLotStatus.matched,
        "updated_at": clock.now(),
    }
    after = needs.save_lot_in(tx, lot, changes, open_tasks=(lot.extra.get("open_tasks") or 0) + 1)
    tx.event(EventType.FOOD_MATCHED, after.offer_id, FoodPayload(food_lot=after))
    return _commit_new(tx, task, pickup_address=lot.extra.get("address"))


def dispatch_lot(repo: Repo, offer_id: str) -> list[Task]:
    created: list[Task] = []

    def attempt() -> None:
        while True:
            lot = repo.get_row(FoodLot, offer_id)
            if lot.value.status not in lots.OPEN or lot.value.portions <= lot.value.portions_allocated:
                return
            rows = needs.active(repo)
            plan, _, _ = food_plan(repo, lot.value, rows)
            if not plan:
                return
            need = next(r for r in rows if r.value.need_id == plan[0].need_id)
            created.append(_create_meals_task(repo, need, lot, plan[0]))

    retrying(attempt)
    return created


# --------------------------------------------------------------------------- outreach
def _dispatch_outreach(repo: Repo, row: Row[Need]) -> list[Task]:
    need = row.value
    if not needs.uncovered(row) or need.case_id is None:
        return []
    case = repo.get(Case, need.case_id)
    minutes = OUTREACH_TARGET_MINUTES[case.triage.risk]
    drop = drop_stop(repo, need)
    task = new_task(
        need,
        TaskKind.outreach,
        1,
        drop.model_copy(update={"name": "Nearest van kit"}),  # becomes the van's position once claimed
        drop,
        min(clock.now() + timedelta(minutes=minutes), need.deadline),
        case_id=case.case_id,
    )
    tx = repo.tx()
    needs.save_in(tx, row, alloc={needs.OUTREACH: 1})
    changes = {"status": CaseStatus.outreach_dispatched, "updated_at": clock.now()}
    tx.update(Case, case.case_id, set_=changes, where=[("status", "=", case.status.value)])
    if case.status is not CaseStatus.outreach_dispatched:
        tx.event(
            EventType.CASE_OUTREACH_DISPATCHED,
            case.case_id,
            CasePayload(case=case.model_copy(update=changes)),
        )
    return [_commit_new(tx, task)]


# --------------------------------------------------------------------------- entry points
def dispatch_need(repo: Repo, need_id: str) -> list[Task]:
    """Create tasks for whatever part of this need is not covered yet. Safe to call any number of times."""
    created: list[Task] = []

    def attempt() -> None:
        row = repo.get_row(Need, need_id)
        if not needs.uncovered(row) or row.value.deadline <= clock.now():
            return
        if row.value.type is NeedType.outreach:
            created.extend(_dispatch_outreach(repo, row))
            return
        if row.value.type is NeedType.meals:
            open_lots = [
                lot
                for status in lots.OPEN
                for lot in repo.query(FoodLot, index="by_status", eq=("status", status.value))
            ]
            for lot in sorted(open_lots, key=lambda x: (x.safe_until, x.offer_id)):
                created.extend(dispatch_lot(repo, lot.offer_id))
            return
        sites = {s.site_id: s for s in repo.scan(Site)}
        stock = repo.scan(StockLine)
        sources = [geo.point(sites[s.site_id]) for s in stock if s.available and s.site_id in sites]
        plan = matcher.match_items(
            row.value,
            stock,
            list(sites.values()),
            now=clock.now(),
            eta=eta_lookup(sources, [geo.point(row.value)]),
            want=needs.uncovered(row),
            max_load=max_load(on_shift(repo)),
        )
        for allocation in plan:
            # The plan is only as good as the data it came from: each task must still fit what is uncovered now.
            assert allocation.item_type and allocation.size
            line = stock_line_key(allocation.item_type, allocation.size)
            if needs.uncovered(row).get(line, 0) < allocation.qty:
                raise ConditionFailed("another dispatcher covered this need first")
            try:
                created.append(_create_items_task(repo, row, allocation, sites))
                row = repo.get_row(Need, need_id)
            except ledger.InsufficientStock as exc:  # another need took it first: plan again
                raise ConditionFailed("stock moved") from exc

    retrying(attempt)
    return created


def dispatch_open_needs(repo: Repo, *types: NeedType) -> list[Task]:
    """Everything still uncovered, most deserving need first."""
    now = clock.now()
    rows = [r.value for r in needs.active(repo) if needs.uncovered(r) and (not types or r.value.type in types)]
    out: list[Task] = []
    for need in sorted(rows, key=lambda n: matcher.need_order(n, now)):
        out.extend(attempt_dispatch(repo, need.need_id))
    return out


def attempt_dispatch(repo: Repo, need_id: str) -> list[Task]:
    """Dispatch that never fails its caller: intake must succeed, and the sweep tries again in a minute."""
    try:
        return dispatch_need(repo, need_id)
    except Exception:
        logger.exception("dispatch failed; the sweep will retry", extra={"need_id": need_id})
        return []


def busy_volunteers(repo: Repo) -> set[str]:
    live = [r.value for r in tasks.live(repo, TaskStatus.offered, TaskStatus.claimed, TaskStatus.picked)]
    return {v for t in live for v in (t.volunteer_id, t.offered_to) if v}
