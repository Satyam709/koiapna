"""Re-planner: the organisers' hard part 2. A need changes while vans are on the road.

:func:`replan_on_need_change` is the pure plan ("drop 10 here, take 20 there").
:func:`apply` re-reads the need and carries the plan out, one transaction per
task. It works from the stored state, not from the stream record, so a
repeated or late stream event changes nothing.

Ledger: a rerouted quantity keeps its reservation at the original collection
point and is consumed there when the new drop is delivered. Only what nobody
else needs goes back on the shelf.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from garmahat_contracts.enums import TaskKind, TaskStatus
from garmahat_contracts.events import EventType, TaskPayload
from garmahat_contracts.ids import new_id
from garmahat_contracts.models import FoodLot, Item, Need, Reroute, Stop, Task, Volunteer

from . import clock, custody, dispatch, food, geo, ledger, matcher, needs, notify, stepfn, tasks
from .db import ConditionFailed, Repo, Row, Tx, deserialize, parse_row, retrying
from .geo import Point
from .matcher import Eta
from .notify import logger

# Cut the tasks that are easiest to change first.
_ORDER = {TaskStatus.escalated: 0, TaskStatus.offered: 0, TaskStatus.claimed: 1, TaskStatus.picked: 2}
ON_THE_ROAD = (TaskStatus.claimed, TaskStatus.picked)


@dataclass(frozen=True)
class Cut:
    """``qty`` of this task is no longer wanted at its destination."""

    task: Task
    qty: int


def short(name: str) -> str:
    return name.replace(" (fixture)", "")


def excess(new: Need, inflight: Sequence[Task]) -> list[Cut]:
    """Which tasks carry more than the changed need still wants."""
    want = needs.wanted(new)
    cuts: list[Cut] = []
    for line in sorted({needs.line_of(t) for t in inflight}):
        mine = [t for t in inflight if needs.line_of(t) == line]
        over = sum(t.qty for t in mine) - want.get(line, 0)
        for task in sorted(mine, key=lambda t: (_ORDER[t.status], t.task_id)):
            if over <= 0:
                break
            cuts.append(Cut(task, min(task.qty, over)))
            over -= cuts[-1].qty
    return cuts


def _message(task: Task, drop_qty: int, qty: int, to: Stop | None, extra: int | None) -> tuple[str, str]:
    here = short(task.drop.name)
    english = [f"Drop {drop_qty} at {here}."] if drop_qty else [f"Skip {here}."]
    hindi = [f"{here} पर {drop_qty} उतारें।"] if drop_qty else [f"{here} न जाएँ।"]
    if to:
        english.append(f"Take {qty} to {short(to.name)} (+{extra} min).")
        hindi.append(f"बाकी {qty} {short(to.name)} ले जाएँ (+{extra} मिनट)।")
    elif task.kind is TaskKind.items:
        english.append(f"Bring {qty} back to {short(task.pickup.name)}.")
        hindi.append(f"बाकी {qty} {short(task.pickup.name)} वापस लाएँ।")
    else:
        english.append(f"{qty} meals are no longer needed.")
        hindi.append(f"{qty} खाने अब नहीं चाहिए।")
    return " ".join(english), " ".join(hindi)


def replan_on_need_change(
    old: Need,
    new: Need,
    inflight: Sequence[Task],
    *,
    others: Sequence[Need] = (),
    want: Mapping[str, Mapping[str, int]] | None = None,
    positions: Mapping[str, Point] | None = None,
    stops: Mapping[str, Stop] | None = None,
    eta: Eta = geo.estimate_minutes,
    now: datetime | None = None,
) -> list[Reroute]:
    """Where each van on the road should take what ``new`` no longer wants.

    ``others`` are open needs that could use it, ``want`` what each still lacks
    per line, ``positions`` where each volunteer is. One reroute per van.
    """
    now = now or new.updated_at
    left = {n.need_id: dict((want or {}).get(n.need_id, needs.wanted(n))) for n in others}
    plan: list[Reroute] = []
    for cut in excess(new, inflight):
        task = cut.task
        if task.status not in ON_THE_ROAD or task.volunteer_id is None or task.kind is TaskKind.outreach:
            continue  # not moving yet: the surplus just goes back on the shelf
        line, here = needs.line_of(task), geo.point(task.drop)
        van = (positions or {}).get(task.volunteer_id, geo.point(task.pickup))
        drop_qty = task.qty - cut.qty
        options: list[tuple[bool, int, str, int, Need]] = []
        qty = cut.qty
        extra: int | None = None
        best: Need | None = None
        stop: Stop | None = None
        for other in others:
            if other.need_id == new.need_id or left[other.need_id].get(line, 0) <= 0:
                continue
            to_here, there = eta(van, here), geo.point(other)
            whole_trip = to_here + eta(here, there) if drop_qty else eta(van, there)
            if task.safe_until and food.is_too_late(task.safe_until, whole_trip, now):
                continue
            more = max(0, round(whole_trip - to_here))
            options.append((matcher.is_stale(other, now), more - 10 * other.urgency, other.need_id, more, other))
        if options:
            _, _, _, extra, best = min(options, key=lambda o: o[:3])
            qty = min(cut.qty, left[best.need_id][line])
            left[best.need_id][line] -= qty
            stop = (stops or {}).get(best.need_id) or Stop(
                site_id=best.site_id, name="Drop point", lat=best.lat, lng=best.lng, address=None
            )
        english, hindi = _message(task, drop_qty, qty, stop, extra)
        plan.append(
            Reroute(
                task_id=task.task_id,
                volunteer_id=task.volunteer_id,
                from_need_id=new.need_id,
                drop_qty=drop_qty,
                surplus_qty=cut.qty,
                new_need_id=best.need_id if best else None,
                new_drop=stop,
                extra_minutes=extra,
                message_en=english,
                message_hi=hindi,
            )
        )
    return plan


# --------------------------------------------------------------------------- carrying it out
def apply(repo: Repo, need_id: str) -> list[Reroute]:
    """Bring every task in line with the need as it is now; returns the reroutes sent to vans."""
    done: list[Reroute] = []

    def attempt() -> None:
        # One task per round: each commit moves the needs, so the next cut is planned from fresh data.
        while True:
            row = repo.get_row(Need, need_id)
            if not needs.surplus(row):
                return
            inflight = [
                r.value for r in tasks.live(repo) if r.value.need_id == need_id and not r.extra.get("returning")
            ]
            cuts = excess(row.value, inflight)
            if not cuts:
                return
            cut = cuts[0]
            if cut.task.status in ON_THE_ROAD:
                reroute = _plan_one(repo, row, inflight, cut.task.task_id)
                if reroute:
                    _reroute(repo, row, reroute)
                    done.append(reroute)
                    continue
            _trim(repo, row, cut)

    retrying(attempt)
    return done


def _plan_one(repo: Repo, row: Row[Need], inflight: list[Task], task_id: str) -> Reroute | None:
    others = [r for r in needs.active(repo) if r.value.need_id != row.value.need_id and needs.uncovered(r)]
    vans = {v.volunteer_id: geo.point(v) for v in repo.scan(Volunteer)}
    task = next(t for t in inflight if t.task_id == task_id)
    starts = [geo.point(task.drop), vans.get(task.volunteer_id or "", geo.point(task.pickup))]
    plan = replan_on_need_change(
        row.value,
        row.value,
        inflight,
        others=[r.value for r in others],
        want={r.value.need_id: needs.uncovered(r) for r in others},
        positions=vans,
        stops={r.value.need_id: dispatch.drop_stop(repo, r.value) for r in others},
        eta=dispatch.eta_lookup(starts, [geo.point(task.drop), *(geo.point(r.value) for r in others)]),
        now=clock.now(),
    )
    return next((r for r in plan if r.task_id == task_id), None)


def _trim(repo: Repo, need: Row[Need], cut: Cut) -> None:
    """Nobody is driving yet: shrink or cancel the task and put the rest back."""
    task = cut.task
    if cut.qty >= task.qty:
        tasks.cancel(repo, task.task_id, task.version, "The need changed: this is no longer needed.")
        return
    row = tasks.load(repo, task.task_id, frozenset({task.status}), task.version)
    keep = task.qty - cut.qty
    codes, spare = _split_codes(repo, task, keep)
    tx = repo.tx()
    needs.save_in(tx, need, alloc={needs.line_of(task): -cut.qty})
    tasks.change_in(tx, row, changes={"qty": keep, "item_codes": codes})
    _put_back_in(tx, repo, task, cut.qty, spare)
    tx.commit()


def _split_codes(repo: Repo, task: Task, keep: int) -> tuple[list[str], list[str]]:
    """Donated items that stay with the first drop, and the rest."""
    items = [row.value for row in custody.rows(repo, task.item_codes)]
    stay = [item.item_code for item in custody.best_fit(items, keep)]
    return stay, [item.item_code for item in items if item.item_code not in stay]


def _put_back_in(tx: Tx, repo: Repo, task: Task, qty: int, codes: list[str], *, new_tasks: int = 0) -> None:
    """Surplus nobody needs goes back on the shelf (or back to the lot); ``new_tasks`` now also carry from it."""
    if task.kind is TaskKind.items and task.item_type and task.size and task.pickup.site_id:
        ledger.settle_in(tx, task.pickup.site_id, task.item_type, task.size, release=qty, task_id=task.task_id)
        tasks.release_items_in(tx, repo, task, codes)
    elif task.offer_id and (qty or new_tasks):
        lot = repo.get_row(FoodLot, task.offer_id)
        back = 0 if task.status is TaskStatus.picked else qty  # cooked food on a van can't be re-offered
        needs.save_lot_in(
            tx,
            lot,
            {"portions_allocated": lot.value.portions_allocated - back},
            open_tasks=(lot.extra.get("open_tasks") or 0) + new_tasks,
        )


def _reroute(repo: Repo, need: Row[Need], plan: Reroute) -> None:
    row = repo.get_row(Task, plan.task_id)
    task, line = row.value, needs.line_of(row.value)
    target = repo.get_row(Need, plan.new_need_id) if plan.new_need_id else None
    if target is None and plan.drop_qty == 0 and not _must_come_back(task):
        _announce(repo, row, plan)
        end = tasks.expire if task.status is TaskStatus.picked else _cancel
        end(repo, task.task_id, plan.message_en)
        return

    moved = min(plan.surplus_qty, needs.uncovered(target).get(line, 0)) if target else 0
    if target and not moved:
        raise ConditionFailed("the other need was covered meanwhile")
    tx = repo.tx()
    needs.save_in(tx, need, alloc={line: -plan.surplus_qty})
    child: Task | None = None
    if target is None and plan.drop_qty == 0:
        # Loaded, and nobody needs it: the van brings it back. Delivering now refills the shelf.
        after = tasks.change_in(tx, row, changes={"drop": task.pickup}, extra={"returning": True})
    elif target is None:
        codes, rest = _split_codes(repo, task, plan.drop_qty)
        after = tasks.change_in(tx, row, changes={"qty": plan.drop_qty, "item_codes": codes})
        _put_back_in(tx, repo, task, plan.surplus_qty, rest)
    else:
        needs.save_in(tx, target, alloc={line: moved})
        stay, rest = _split_codes(repo, task, plan.drop_qty)
        go, rest = _split_codes(repo, task.model_copy(update={"item_codes": rest}), moved)
        there = {
            "need_id": target.value.need_id,
            "drop": plan.new_drop,
            "qty": moved,
            "item_codes": go,
            "deadline": task.deadline if task.safe_until else target.value.deadline,
            "explanation": plan.message_en,
        }
        if plan.drop_qty == 0:  # the whole load goes somewhere else: same task, new destination
            after = tasks.change_in(tx, row, changes=there)
        else:
            bundle, now = task.bundle_id or new_id("bnd"), clock.now()
            after = tasks.change_in(tx, row, changes={"qty": plan.drop_qty, "item_codes": stay, "bundle_id": bundle})
            fresh = {"task_id": new_id("tsk"), "version": 0, "bundle_id": bundle, "created_at": now, "updated_at": now}
            child = task.model_copy(update={**there, **fresh})
        _put_back_in(tx, repo, task, plan.surplus_qty - moved, rest, new_tasks=1 if child else 0)

    _announce_in(tx, repo, after, plan)
    if child is not None:
        claimed_at = row.extra.get("claimed_at") or clock.iso(clock.now())
        tx.put(child, new=True, extra={"wf_active": True, "claimed_at": claimed_at})
        tx.event(EventType.TASK_ASSIGNED, child.task_id, TaskPayload(task=child, volunteer_id=plan.volunteer_id))
        for code in child.item_codes:
            tx.update(Item, code, set_={"task_id": child.task_id})
        child_id = child.task_id
        tx.after_commit(lambda: stepfn.start(child_id, 0))
    tx.commit()


def _must_come_back(task: Task) -> bool:
    return task.status is TaskStatus.picked and task.kind is TaskKind.items


def _cancel(repo: Repo, task_id: str, reason: str) -> Task:
    return tasks.cancel(repo, task_id, None, reason)


def _announce_in(tx: Tx, repo: Repo, task: Task, plan: Reroute) -> None:
    tx.event(
        EventType.TASK_REROUTED,
        task.task_id,
        TaskPayload(task=task, volunteer_id=plan.volunteer_id, reroute=plan),
    )
    tx.after_commit(lambda: _tell_volunteer(repo, plan))


def _announce(repo: Repo, row: Row[Task], plan: Reroute) -> None:
    tx = repo.tx()
    _announce_in(tx, repo, tasks.change_in(tx, row), plan)
    tx.commit()


def _tell_volunteer(repo: Repo, plan: Reroute) -> None:
    volunteer = repo.find(Volunteer, plan.volunteer_id)
    if volunteer:
        notify.sms(notify.resolve_alias(volunteer.phone_alias), f"Garmahat: {plan.message_en}\n{plan.message_hi}")


def on_need_change(repo: Repo, need_id: str) -> list[Reroute]:
    """A need changed: cut what is no longer wanted, then send what is newly wanted (and freed stock)."""
    reroutes = apply(repo, need_id)
    dispatch.attempt_dispatch(repo, need_id)
    return reroutes


# --------------------------------------------------------------------------- DynamoDB stream
def changed_by_people(old: Mapping[str, Any], new: Mapping[str, Any]) -> bool:
    """Our own bookkeeping (alloc, rev, fulfilled) also hits the stream; only a person's edit moves updated_at."""
    return old.get("updated_at") != new.get("updated_at")


def stream_handler(event: dict[str, Any], context: Any, repo_of: Callable[[], Repo] | None = None) -> dict[str, Any]:
    from . import deps

    repo = repo_of() if repo_of else deps.get().repo
    failures = []
    for record in event["Records"]:
        change = record["dynamodb"]
        try:
            if record["eventName"] != "MODIFY":
                continue
            old, new = deserialize(change["OldImage"]), deserialize(change["NewImage"])
            if changed_by_people(old, new):
                on_need_change(repo, parse_row(Need, new).value.need_id)
        except Exception:
            logger.exception("re-plan failed", extra={"record": record.get("eventID")})
            failures.append({"itemIdentifier": change["SequenceNumber"]})
    return {"batchItemFailures": failures}
