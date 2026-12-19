"""Volunteer tasks, coordinator overrides, volunteers and the live map."""

from __future__ import annotations

from datetime import timedelta

from garmahat_contracts.api import (
    AssignRequest,
    CancelRequest,
    MapState,
    ReceiptRequest,
    TaskActionRequest,
    VolunteerPatch,
)
from garmahat_contracts.enums import CaseStatus, TaskStatus
from garmahat_contracts.events import EventType, VolunteerPayload
from garmahat_contracts.models import Case, FoodLot, Need, Site, StockLine, Task, Volunteer

from .. import claims, clock, config, deps, lots, needs
from .. import tasks as engine
from ..db import Row, make_event
from ..notify import logger
from .auth import Caller, require_org, require_volunteer
from .http import caller, json_body, query, query_as, route


def visible(row: Row[Task], who: Caller) -> Task:
    """The pickup address is stored apart from the task and shown only to the volunteer who holds it."""
    address = row.extra.get("pickup_address")
    if address and who.volunteer_id and who.volunteer_id == row.value.volunteer_id:
        return row.value.model_copy(update={"pickup": row.value.pickup.model_copy(update={"address": address})})
    return row.value


def _fresh(task: Task) -> Task:
    return visible(deps.get().repo.get_row(Task, task.task_id), caller())


@route("GET", "/tasks", roles=("volunteer", "coordinator"))
def list_tasks() -> list[Task]:
    """Offered to, or held by, a volunteer. Volunteers also see other tasks still up for grabs."""
    repo, who = deps.get().repo, caller()
    status: TaskStatus | None = query_as("status", TaskStatus, None)
    volunteer_id = query("volunteer_id") or (None if who.is_coordinator else who.volunteer_id)
    if volunteer_id is None:
        rows = engine.live(repo, *([status] if status else list(TaskStatus)))
    else:
        require_volunteer(who, volunteer_id)
        mine = repo.query_rows(Task, index="by_volunteer", eq=("volunteer_id", volunteer_id))
        asked = repo.query_rows(Task, index="by_offered_to", eq=("offered_to", volunteer_id))
        rows = list({r.value.task_id: r for r in (*asked, *mine)}.values())
    rows = [r for r in rows if status is None or r.value.status is status]
    rows.sort(key=lambda r: (r.value.deadline, r.value.task_id))
    return [visible(r, who) for r in rows]


@route("GET", "/tasks/{task_id}", roles=("volunteer", "coordinator", "org"))
def get_task(task_id: str) -> Task:
    return visible(deps.get().repo.get_row(Task, task_id), caller())


def _action() -> TaskActionRequest:
    body = json_body(TaskActionRequest)
    require_volunteer(caller(), body.volunteer_id)
    if body.lat is not None and body.lng is not None:  # where the van is, for the map and the re-planner
        try:
            _move(body.volunteer_id, VolunteerPatch(lat=body.lat, lng=body.lng))
        except Exception:
            logger.exception("position not saved")
    return body


@route("POST", "/tasks/{task_id}/claim", roles=("volunteer",))
def claim_task(task_id: str) -> Task:
    body = _action()
    return _fresh(claims.claim(deps.get().repo, task_id, body.volunteer_id, body.version))


@route("POST", "/tasks/{task_id}/decline", roles=("volunteer",))
def decline_task(task_id: str) -> Task:
    body = _action()
    return engine.decline(deps.get().repo, task_id, body.volunteer_id, body.version)


@route("POST", "/tasks/{task_id}/pickup", roles=("volunteer",))
def pickup_task(task_id: str) -> Task:
    body = _action()
    return engine.pickup(deps.get().repo, task_id, body.volunteer_id, body.version)


@route("POST", "/tasks/{task_id}/deliver", roles=("volunteer",))
def deliver_task(task_id: str) -> Task:
    body = _action()
    return engine.deliver(
        deps.get().repo,
        task_id,
        body.volunteer_id,
        body.version,
        outcome=body.outcome,
        delivered_qty=body.delivered_qty,
        proof_key=body.proof_key,
    )


@route("POST", "/tasks/{task_id}/release", roles=("volunteer",))
def release_task(task_id: str) -> Task:
    body = _action()
    return engine.release(deps.get().repo, task_id, body.volunteer_id, body.version)


@route("POST", "/tasks/{task_id}/assign", roles=("coordinator",))
def assign_task(task_id: str) -> Task:
    body = json_body(AssignRequest)
    return claims.assign(deps.get().repo, task_id, body.volunteer_id, body.version)


@route("POST", "/tasks/{task_id}/cancel", roles=("coordinator",))
def cancel_task(task_id: str) -> Task:
    body = json_body(CancelRequest)
    return engine.cancel(deps.get().repo, task_id, body.version, body.reason)


@route("POST", "/tasks/{task_id}/receipt", roles=("org",))
def confirm_receipt(task_id: str) -> Task:
    body, repo = json_body(ReceiptRequest), deps.get().repo
    require_org(caller(), repo.get(Need, repo.get(Task, task_id).need_id).org_id)
    return engine.confirm_receipt(repo, task_id, body.qty_received, body.condition_ok, body.note)


# --------------------------------------------------------------------------- volunteers
@route("GET", "/volunteers", roles=("coordinator",))
def list_volunteers() -> list[Volunteer]:
    org_id = query("org_id")
    on_shift: bool | None = query_as("on_shift", bool, None)
    return [
        v
        for v in deps.get().repo.scan(Volunteer)
        if (org_id is None or v.org_id == org_id) and (on_shift is None or v.on_shift is on_shift)
    ]


def _move(volunteer_id: str, patch: VolunteerPatch) -> Volunteer:
    repo = deps.get().repo
    changes = patch.model_dump(exclude_none=True)
    if patch.lat is not None:
        changes["location_updated_at"] = clock.now()
    after = repo.get(Volunteer, volunteer_id).model_copy(update=changes)
    tx = repo.tx()
    tx.update(Volunteer, volunteer_id, set_=changes or {"on_shift": after.on_shift})
    tx.add_event(make_event(EventType.VOLUNTEER_UPDATED, volunteer_id, VolunteerPayload(volunteer=after)))
    tx.commit()
    return after


@route("PATCH", "/volunteers/{volunteer_id}", roles=("volunteer", "coordinator"))
def update_volunteer(volunteer_id: str) -> Volunteer:
    require_volunteer(caller(), volunteer_id)
    return _move(volunteer_id, json_body(VolunteerPatch))


# --------------------------------------------------------------------------- console
def _cold_night() -> bool:
    name = config.env("COLD_NIGHT_PARAM")
    if not name:
        return False
    try:
        value: str = config.client("ssm", read_timeout=3).get_parameter(Name=name)["Parameter"]["Value"]
        return value == "on"
    except Exception:
        logger.exception("cold-night flag unreadable")
        return False


@route("GET", "/map/state", roles=("coordinator",))
def map_state() -> MapState:
    repo, since = deps.get().repo, clock.now() - timedelta(hours=14)
    open_cases = [s for s in CaseStatus if s not in (CaseStatus.closed, CaseStatus.merged)]
    return MapState(
        sites=repo.scan(Site),
        stock=repo.scan(StockLine),
        needs=[r.value for r in needs.active(repo)],
        food_lots=[lot for s in lots.OPEN for lot in repo.query(FoodLot, index="by_status", eq=("status", s.value))],
        cases=[
            c
            for s in open_cases
            for c in repo.query(
                Case, index="by_status", eq=("status", s.value), sort=("reported_at", ">=", clock.iso(since))
            )
        ],
        tasks=[r.value for r in engine.live(repo)],
        volunteers=[v for v in repo.scan(Volunteer) if v.on_shift],
        cold_night=_cold_night(),
        generated_at=clock.now(),
    )
