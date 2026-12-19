"""The task state machine. Every change is conditional on the version **and** status it was based on.

A change also settles everything the task holds (stock reservation, need
allocation, food portions, van kit, donated items) in the same transaction, so
a crash can't leave stock reserved for a dead task.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from garmahat_contracts.enums import (
    CaseStatus,
    ItemStatus,
    Outcome,
    TaskAction,
    TaskKind,
    TaskStatus,
)
from garmahat_contracts.errors import ErrorCode
from garmahat_contracts.events import CasePayload, EventType, TaskPayload, VolunteerPayload
from garmahat_contracts.models import Case, FoodLot, Need, Receipt, Stop, Task, Volunteer
from garmahat_contracts.rules import TASK_ACTION_EFFECT, TASK_TERMINAL, can_transition

from . import clock, custody, geo, ledger, lots, needs, notify, stepfn, telemetry
from .db import ConditionFailed, Repo, Row, Tx, make_event, retrying
from .refusal import Refusal, TaskConflict

ACTIVE = (TaskStatus.offered, TaskStatus.claimed, TaskStatus.picked, TaskStatus.escalated)


# --------------------------------------------------------------------------- conflicts
def conflict(
    current: Task, volunteer_id: str | None = None, cls: type[TaskConflict] = TaskConflict, *, stale: bool = False
) -> TaskConflict:
    """Say *why* the action lost, so the app can show "Already claimed by Van 2"."""
    if current.volunteer_id and volunteer_id and current.volunteer_id != volunteer_id:
        name = (current.volunteer_name or "another volunteer").split(" (")[0]
        return cls(ErrorCode.ALREADY_CLAIMED, f"Already claimed by {name}.", current)
    if stale:
        return cls(ErrorCode.VERSION_CONFLICT, "This task changed. Check it and try again.", current)
    return cls(ErrorCode.INVALID_TRANSITION, f"This task is {current.status.value}; that isn't possible now.", current)


def load(
    repo: Repo,
    task_id: str,
    allowed: frozenset[TaskStatus],
    version: int | None,
    volunteer_id: str | None = None,
    cls: type[TaskConflict] = TaskConflict,
) -> Row[Task]:
    """The task, or the 409 that explains why this action can't apply to it. ``version=None``: system call."""
    row = repo.get_row(Task, task_id)
    if row.value.status not in allowed:
        raise conflict(row.value, volunteer_id, cls)
    if version is not None and row.value.version != version:
        raise conflict(row.value, volunteer_id, cls, stale=True)
    if volunteer_id and row.value.volunteer_id and row.value.volunteer_id != volunteer_id:
        raise conflict(row.value, volunteer_id, cls)
    return row


def change_in(
    tx: Tx,
    row: Row[Task],
    to: TaskStatus | None = None,
    changes: Mapping[str, Any] | None = None,
    extra: Mapping[str, Any] | None = None,
    *,
    system: bool = False,
) -> Task:
    """``system`` allows the one move users can't make: food that went unsafe on the van (picked -> expired)."""
    task = row.value
    status = to or task.status
    if status is not task.status and not can_transition(task.status, status) and not system:
        raise conflict(task)
    fields = {**(changes or {}), "status": status, "version": task.version + 1, "updated_at": clock.now()}
    tx.update(
        Task,
        task.task_id,
        set_={**fields, **(extra or {})},
        where=[("version", "=", task.version), ("status", "=", task.status.value)],
    )
    return task.model_copy(update=fields)


def transition(repo: Repo, task_id: str, to: TaskStatus, version: int, **changes: Any) -> Task:
    """Bare state change with no side effects: the state machine on its own."""
    row = load(repo, task_id, frozenset(s for s in TaskStatus if can_transition(s, to)), version)
    tx = repo.tx()
    task = change_in(tx, row, to, changes)
    return _commit(tx, repo, task)


def _commit(tx: Tx, repo: Repo, task: Task) -> Task:
    try:
        tx.commit()
    except ConditionFailed:
        raise conflict(repo.get(Task, task.task_id), stale=True) from None
    return task


def _event(tx: Tx, type_: EventType, task: Task, **payload: Any) -> None:
    tx.event(type_, task.task_id, TaskPayload(task=task, **payload))


def _run(action: Callable[[], tuple[Tx, Task]]) -> Task:
    """Commit, re-reading and retrying when a shared record (need, lot) moved. A moved *task* raises in load()."""

    def attempt() -> Task:
        tx, task = action()
        tx.commit()
        return task

    return retrying(attempt)


# --------------------------------------------------------------------------- what a task holds
def free_in(tx: Tx, repo: Repo, row: Row[Task]) -> None:
    """Give back everything an undelivered task holds. Food already on a van can't be re-offered."""
    task = row.value
    picked = task.status is TaskStatus.picked
    need_row = repo.get_row(Need, task.need_id)
    if not row.extra.get("returning"):
        needs.save_in(tx, need_row, alloc={needs.line_of(task): -task.qty})
    if task.kind is TaskKind.items and task.item_type and task.size and task.pickup.site_id:
        ledger.settle_in(tx, task.pickup.site_id, task.item_type, task.size, release=task.qty, task_id=task.task_id)
        release_items_in(tx, repo, task, task.item_codes)
    if task.offer_id:
        lot_row = repo.get_row(FoodLot, task.offer_id)
        back = 0 if picked else task.qty
        needs.save_lot_in(
            tx,
            lot_row,
            {"portions_allocated": lot_row.value.portions_allocated - back},
            open_tasks=(lot_row.extra.get("open_tasks") or 1) - 1,
        )
        offer_id = task.offer_id
        tx.after_commit(lambda: lots.settle(repo, offer_id))


def release_items_in(tx: Tx, repo: Repo, task: Task, codes: list[str]) -> None:
    """Donated items go back on the collection point's shelf, free for another task."""
    for item in custody.rows(repo, codes):
        if item.value.status in (ItemStatus.in_transit, ItemStatus.bundled):
            custody.move_in(
                tx, item, ItemStatus.received, site_id=task.pickup.site_id, site_name=task.pickup.name, keep_task=False
            )
        elif item.value.status is ItemStatus.received:
            tx.update(type(item.value), item.value.item_code, set_={"task_id": None})


# --------------------------------------------------------------------------- workflow steps
def offer(repo: Repo, task_id: str, volunteer: Volunteer, eta_minutes: float, token: str, words: str) -> Task | None:
    """Ask one candidate. None when the task is no longer up for offer."""

    def attempt() -> Task | None:
        row = repo.get_row(Task, task_id)
        task = row.value
        if task.status is not TaskStatus.offered:
            return None
        base = row.extra.get("base_explanation", task.explanation)
        tx = repo.tx()
        after = change_in(
            tx,
            row,
            changes={
                "offered_to": volunteer.volunteer_id,
                "candidates_tried": task.candidates_tried + 1,
                "explanation": f"{base} {words}".strip(),
            },
            extra={
                "wf_token": token,
                "tried": [*(row.extra.get("tried") or []), volunteer.volunteer_id],
                "base_explanation": base,
            },
        )
        _event(tx, EventType.TASK_OFFERED, after, volunteer_id=volunteer.volunteer_id, eta_minutes=eta_minutes)
        tx.commit()
        return after

    return retrying(attempt)


def timeout(repo: Repo, task_id: str, volunteer_id: str) -> None:
    """The candidate didn't answer in time. No-op if the task was claimed at the last second."""

    def attempt() -> None:
        row = repo.get_row(Task, task_id)
        if row.value.status is not TaskStatus.offered or row.value.offered_to != volunteer_id:
            return
        tx = repo.tx()
        after = change_in(tx, row, changes={"offered_to": None}, extra={"wf_token": None})
        _event(tx, EventType.TASK_TIMEOUT, after, volunteer_id=volunteer_id)
        tx.commit()

    retrying(attempt)


def escalate(repo: Repo, task_id: str, reason: str) -> None:
    def attempt() -> None:
        row = repo.get_row(Task, task_id)
        if row.value.status is not TaskStatus.offered:
            return
        tx = repo.tx()
        after = change_in(tx, row, TaskStatus.escalated, {"offered_to": None}, {"wf_token": None, "wf_active": None})
        _event(tx, EventType.TASK_ESCALATED, after, reason=reason)
        tx.after_commit(
            lambda: notify.alert(
                "Garmahat: a task needs you", f"{task_id} ({after.kind.value}, {after.drop.name}): {reason}"
            )
        )
        tx.commit()

    retrying(attempt)


def wake(row: Row[Task], after: Task, result: str) -> None:
    """Tell the task's workflow. Start one only if none is running: a running workflow that is between
    steps (no token yet) re-reads the task by itself, and two workflows would ask two volunteers at once."""
    if row.extra.get("wf_active"):
        stepfn.answer(row.extra.get("wf_token"), result)
    else:
        stepfn.start(after.task_id, after.version)


# --------------------------------------------------------------------------- volunteer actions
def decline(repo: Repo, task_id: str, volunteer_id: str, version: int) -> Task:
    row = load(repo, task_id, TASK_ACTION_EFFECT[TaskAction.decline][0], version, volunteer_id)
    if row.value.offered_to != volunteer_id:
        return row.value  # nobody is waiting for this volunteer's answer
    tx = repo.tx()
    after = change_in(tx, row, changes={"offered_to": None}, extra={"wf_token": None})
    _event(tx, EventType.TASK_DECLINED, after, volunteer_id=volunteer_id)
    _commit(tx, repo, after)
    stepfn.answer(row.extra.get("wf_token"), "declined")
    return after


def pickup(repo: Repo, task_id: str, volunteer_id: str, version: int) -> Task:
    def action() -> tuple[Tx, Task]:
        row = load(repo, task_id, TASK_ACTION_EFFECT[TaskAction.pickup][0], version, volunteer_id)
        task = row.value
        if task.safe_until is not None:
            refuse_if_unsafe(repo, task, geo.minutes_between(geo.point(task.pickup), geo.point(task.drop)))
        tx = repo.tx()
        after = change_in(tx, row, TaskStatus.picked, extra={"pickup_address": None, "wf_token": None})
        _event(tx, EventType.TASK_PICKED, after, volunteer_id=volunteer_id)
        for item in custody.rows(repo, task.item_codes):
            if item.value.status in (ItemStatus.received, ItemStatus.bundled):
                custody.move_in(tx, item, ItemStatus.in_transit, task_id=task_id, volunteer_id=volunteer_id)
        tx.after_commit(lambda: stepfn.answer(row.extra.get("wf_token"), "picked"))
        return tx, after

    return _run(action)


def refuse_if_unsafe(repo: Repo, task: Task, minutes_left_to_drive: float) -> None:
    """Expired food is never carried or handed over: the task expires instead."""
    if task.safe_until is None:
        return
    arrival = clock.now().timestamp() + minutes_left_to_drive * 60
    if arrival <= task.safe_until.timestamp():
        return
    expire(repo, task.task_id, "The food would reach people after it stopped being safe.")
    raise Refusal(
        ErrorCode.TOO_LATE,
        "This food is no longer safe to hand over. Please don't give it out.",
        safe_until=clock.iso(task.safe_until),
    )


def deliver(
    repo: Repo,
    task_id: str,
    volunteer_id: str,
    version: int,
    *,
    outcome: Outcome | None = None,
    delivered_qty: int | None = None,
    proof_key: str | None = None,
) -> Task:
    def action() -> tuple[Tx, Task]:
        row = load(repo, task_id, TASK_ACTION_EFFECT[TaskAction.deliver][0], version, volunteer_id)
        task = row.value
        if task.kind is TaskKind.outreach and outcome is None:
            raise Refusal(ErrorCode.VALIDATION_ERROR, "Please say what happened.", fields={"outcome": "Field required"})
        refuse_if_unsafe(repo, task, 0)
        tx = repo.tx()
        after = change_in(
            tx,
            row,
            TaskStatus.delivered,
            {"outcome": outcome if task.kind is TaskKind.outreach else None, "proof_key": proof_key},
            {"wf_token": None},
        )
        if task.kind is TaskKind.outreach:
            assert outcome is not None
            qty = _close_case_in(tx, repo, after, outcome)
        else:
            qty = task.qty if delivered_qty is None else min(delivered_qty, task.qty)
            qty = _hand_over_in(tx, repo, row, after, qty)
        _event(
            tx,
            EventType.TASK_DELIVERED,
            after,
            volunteer_id=volunteer_id,
            delivered_qty=qty,
            outcome=after.outcome,
            item_type=task.item_type,
        )
        tx.after_commit(lambda: stepfn.answer(row.extra.get("wf_token"), "delivered"))
        return tx, after

    return _run(action)


def _hand_over_in(tx: Tx, repo: Repo, row: Row[Task], after: Task, qty: int) -> int:
    """Items and meals: settle the ledger, the need, the lot and each donated item. Returns what was delivered."""
    task = row.value
    if row.extra.get("returning"):  # the need was cancelled mid-route: this van is bringing stock back
        free_in(tx, repo, row)
        return 0
    need_row = repo.get_row(Need, task.need_id)
    line = needs.line_of(task)
    needs.save_in(tx, need_row, needs.delivered_changes(need_row.value, line, qty), {line: -task.qty})
    if task.offer_id:
        lot_row = repo.get_row(FoodLot, task.offer_id)
        needs.save_lot_in(
            tx,
            lot_row,
            {"portions_delivered": lot_row.value.portions_delivered + qty},
            open_tasks=(lot_row.extra.get("open_tasks") or 1) - 1,
        )
        offer_id = task.offer_id
        tx.after_commit(lambda: lots.settle(repo, offer_id))
    if task.kind is TaskKind.items and task.item_type and task.size and task.pickup.site_id:
        ledger.settle_in(
            tx,
            task.pickup.site_id,
            task.item_type,
            task.size,
            consume=qty,
            release=task.qty - qty,
            task_id=task.task_id,
        )
        loaded = [r for r in custody.rows(repo, task.item_codes) if r.value.status is ItemStatus.in_transit]
        arrived = {i.item_code for i in custody.best_fit([r.value for r in loaded], qty)}
        for item in loaded:
            if item.value.item_code not in arrived:
                continue
            custody.move_in(
                tx,
                item,
                ItemStatus.delivered,
                site_id=task.drop.site_id,
                site_name=task.drop.name,
                task_id=task.task_id,
                volunteer_id=after.volunteer_id,
                proof_key=after.proof_key,
            )
        back = [r.value.item_code for r in loaded if r.value.item_code not in arrived]
        release_items_in(tx, repo, task, back)
    return qty


def _close_case_in(tx: Tx, repo: Repo, task: Task, outcome: Outcome) -> int:
    """Outreach: the kit, the need and the street report close together."""
    need_row = repo.get_row(Need, task.need_id)
    needs.save_in(tx, need_row, needs.delivered_changes(need_row.value, needs.OUTREACH, 1), {needs.OUTREACH: -1})
    helped = outcome is Outcome.declined_helped
    if helped:
        assert task.volunteer_id is not None
        volunteer_id = task.volunteer_id
        stored = repo.get(Task, task.task_id)
        name = (stored.volunteer_name or "This van").split(" (")[0]
        tx.update(
            Volunteer,
            volunteer_id,
            add={"kit.blankets": -1, "kit.meals": -1},
            where=[("kit.blankets", ">=", 1), ("kit.meals", ">=", 1)],
            on_fail=TaskConflict(ErrorCode.KIT_EMPTY, f"{name} has no blankets or meals left in its kit.", stored),
        )

        def kit_changed() -> None:
            volunteer = repo.get(Volunteer, volunteer_id)
            repo.append_event(
                make_event(EventType.VOLUNTEER_UPDATED, volunteer_id, VolunteerPayload(volunteer=volunteer))
            )

        tx.after_commit(kit_changed)
    if task.case_id:
        case = repo.get(Case, task.case_id)
        changes = {"status": CaseStatus.closed, "outcome": outcome, "updated_at": clock.now()}
        tx.update(Case, case.case_id, set_=changes)
        tx.event(EventType.CASE_CLOSED, case.case_id, CasePayload(case=case.model_copy(update=changes)))
        minutes = (clock.now() - case.reported_at).total_seconds() / 60
        tx.after_commit(lambda: telemetry.emit("MinutesToHelp", round(minutes, 1)))
    return 1 if helped else 0


def release(repo: Repo, task_id: str, volunteer_id: str | None, version: int | None, reason: str | None = None) -> Task:
    """Give a claimed task back. It is offered again, to someone else first."""
    row = load(repo, task_id, TASK_ACTION_EFFECT[TaskAction.release][0], version, volunteer_id)
    holder = row.value.volunteer_id
    changes: dict[str, Any] = {
        "volunteer_id": None,
        "volunteer_name": None,
        "offered_to": None,
        "candidates_tried": 0,
    }
    tx = repo.tx()
    after = change_in(tx, row, TaskStatus.offered, changes, {"tried": [holder], "wf_token": None, "wf_active": True})
    _event(tx, EventType.TASK_RELEASED, after, volunteer_id=holder, reason=reason)
    _commit(tx, repo, after)
    wake(row, after, "released")
    return after


# --------------------------------------------------------------------------- coordinator and system
def _end(
    repo: Repo, task_id: str, to: TaskStatus, type_: EventType, allowed: frozenset[TaskStatus],
    version: int | None, reason: str, *, system: bool = False,
) -> Task:  # fmt: skip
    def action() -> tuple[Tx, Task]:
        row = load(repo, task_id, allowed, version)
        tx = repo.tx()
        free_in(tx, repo, row)
        after = change_in(tx, row, to, {"offered_to": None}, {"wf_token": None, "pickup_address": None}, system=system)
        _event(tx, type_, after, reason=reason)
        tx.after_commit(lambda: stepfn.answer(row.extra.get("wf_token"), to.value))
        return tx, after

    return _run(action)


def cancel(repo: Repo, task_id: str, version: int | None, reason: str) -> Task:
    allowed = TASK_ACTION_EFFECT[TaskAction.cancel][0]
    return _end(repo, task_id, TaskStatus.cancelled, EventType.TASK_CANCELLED, allowed, version, reason)


def expire(repo: Repo, task_id: str, reason: str) -> Task:
    """Too late to help anyone. Works from any live state; a no-op once the task has ended."""
    task = repo.get(Task, task_id)
    if task.status in TASK_TERMINAL:
        return task
    return _end(repo, task_id, TaskStatus.expired, EventType.TASK_EXPIRED, frozenset(ACTIVE), None, reason, system=True)


def confirm_receipt(repo: Repo, task_id: str, qty: int, condition_ok: bool, note: str | None) -> Task:
    row = load(repo, task_id, frozenset({TaskStatus.delivered}), None)
    if row.value.kind is TaskKind.outreach or row.value.receipt is not None:
        raise conflict(row.value)
    receipt = Receipt(qty_received=qty, condition_ok=condition_ok, note=note, confirmed_at=clock.now())
    tx = repo.tx()
    after = change_in(tx, row, changes={"receipt": receipt})
    _event(tx, EventType.TASK_RECEIPT_CONFIRMED, after, receipt=receipt)
    return _commit(tx, repo, after)


# --------------------------------------------------------------------------- reads
def live(repo: Repo, *statuses: TaskStatus) -> list[Row[Task]]:
    rows = [r for s in statuses or ACTIVE for r in repo.query_rows(Task, index="by_status", eq=("status", s.value))]
    return sorted(rows, key=lambda r: r.value.task_id)


def kit_stop(volunteer: Volunteer) -> Stop:
    name = f"{volunteer.display_name.split(' (')[0]} kit"
    return Stop(site_id=None, name=name, lat=volunteer.lat, lng=volunteer.lng, address=None)
