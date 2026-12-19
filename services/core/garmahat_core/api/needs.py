"""Needs: "most needed now", posting and changing needs."""

from __future__ import annotations

from typing import Any

from garmahat_contracts.api import CreateNeedRequest, NeedsSummary, PatchNeedRequest, SummaryLine
from garmahat_contracts.common import Lat, Lng
from garmahat_contracts.enums import ItemType, NeedStatus, NeedType, Size
from garmahat_contracts.errors import ErrorCode
from garmahat_contracts.events import EventType, NeedPayload
from garmahat_contracts.geo import haversine_m
from garmahat_contracts.ids import new_id
from garmahat_contracts.models import Case, Need, NeedLine, Site

from .. import clock, config, deps, dispatch, replanner
from .. import needs as engine
from ..db import retrying, stock_line_key
from ..refusal import Refusal
from .auth import require_org
from .http import caller, json_body, query, query_as, route


@route("GET", "/needs/summary")
def needs_summary() -> NeedsSummary:
    lat: float | None = query_as("lat", Lat, None)
    lng: float | None = query_as("lng", Lng, None)
    radius: float = query_as("radius_km", float, 8.0)
    if lat is None or lng is None or not 0 < radius <= 50:
        raise Refusal(
            ErrorCode.VALIDATION_ERROR, "Give lat, lng and a radius of at most 50 km.", fields={"lat,lng": "Required"}
        )
    totals: dict[str, int] = {}
    for row in engine.active(deps.get().repo):
        need = row.value
        if need.type is NeedType.outreach or need.deadline <= clock.now():
            continue
        if haversine_m(lat, lng, need.lat, need.lng) <= radius * 1000:
            for line, qty in engine.wanted(need).items():
                totals[line] = totals.get(line, 0) + qty
    meals = totals.pop(engine.MEALS, 0)
    lines = [
        SummaryLine(item_type=ItemType(k.split("#")[0]), size=Size(k.split("#")[1]), qty=n)
        for k, n in sorted(totals.items(), key=lambda kv: (-kv[1], kv[0]))
        if n > 0
    ]
    return NeedsSummary(lines=lines, meals=meals, radius_km=radius, updated_at=clock.now())


@route("GET", "/needs", roles=("org", "coordinator"))
def list_needs() -> list[Need]:
    repo, who = deps.get().repo, caller()
    site_id, org_id = query("site_id"), query("org_id")
    status: NeedStatus | None = query_as("status", NeedStatus, None)
    kind: NeedType | None = query_as("type", NeedType, None)
    if site_id:
        found = repo.query(Need, index="by_site", eq=("site_id", site_id))
    else:
        found = [
            n
            for s in ([status] if status else list(NeedStatus))
            for n in repo.query(Need, index="by_status", eq=("status", s.value))
        ]
    return sorted(
        (
            n
            for n in found
            if (status is None or n.status is status)
            and (kind is None or n.type is kind)
            and (org_id is None or n.org_id == org_id)
            and (who.is_coordinator or n.org_id == who.org_id)
        ),
        key=lambda n: (n.deadline, n.need_id),
    )


@route("POST", "/needs", roles=("org", "coordinator"), status=201)
def create_need() -> Need:
    body, repo, who = json_body(CreateNeedRequest), deps.get().repo, caller()
    now = clock.now()
    if body.deadline <= now:
        raise Refusal(
            ErrorCode.VALIDATION_ERROR, "The deadline has already passed.", fields={"deadline": "Must be in the future"}
        )
    if body.type is NeedType.outreach and not who.is_coordinator:
        raise Refusal(ErrorCode.FORBIDDEN, "Only the night desk can raise an outreach need.")
    site = repo.get(Site, body.site_id) if body.site_id else None
    if site is not None:
        require_org(who, site.org_id)
    if body.case_id:
        repo.get(Case, body.case_id)
    need = Need(
        need_id=new_id("ned"),
        org_id=site.org_id if site else who.org_id,
        type=body.type,
        site_id=body.site_id,
        case_id=body.case_id,
        lat=site.lat if site else body.lat,
        lng=site.lng if site else body.lng,
        items=_lines(body.items) if body.type is NeedType.items else None,
        meals=body.meals if body.type is NeedType.meals else None,
        deadline=body.deadline,
        urgency=body.urgency,
        status=NeedStatus.open,
        note=body.note,
        created_at=now,
        updated_at=now,
    )
    tx = repo.tx()
    tx.put(need, new=True)
    tx.event(EventType.NEED_CREATED, need.need_id, NeedPayload(need=need))
    tx.commit()
    dispatch.attempt_dispatch(repo, need.need_id)
    return repo.get(Need, need.need_id)


def _lines(lines: Any, before: list[NeedLine] | None = None) -> list[NeedLine]:
    """One line per item and size (duplicates add up), keeping what was already delivered."""
    done = {stock_line_key(x.item_type, x.size): x.fulfilled for x in before or []}
    merged: dict[str, NeedLine] = {}
    for line in lines:
        key = stock_line_key(line.item_type, line.size)
        qty = line.qty + (merged[key].qty if key in merged else 0)
        merged[key] = NeedLine(item_type=line.item_type, size=line.size, qty=qty, fulfilled=done.get(key, 0))
    return list(merged.values())


@route("GET", "/needs/{need_id}", roles=("org", "coordinator"))
def get_need(need_id: str) -> Need:
    need = deps.get().repo.get(Need, need_id)
    require_org(caller(), need.org_id)
    return need


@route("PATCH", "/needs/{need_id}", roles=("org", "coordinator"))
def update_need(need_id: str) -> Need:
    body, repo, who = json_body(PatchNeedRequest), deps.get().repo, caller()

    def attempt() -> Need:
        row = repo.get_row(Need, need_id)
        need = row.value
        require_org(who, need.org_id)
        if need.status not in (*engine.ACTIVE, NeedStatus.fulfilled):
            raise Refusal(ErrorCode.INVALID_TRANSITION, f"This need is {need.status.value} and can't be changed.")
        changes: dict[str, Any] = {
            k: getattr(body, k) for k in ("deadline", "urgency", "note") if getattr(body, k) is not None
        }
        if (body.items and need.type is not NeedType.items) or (body.meals and need.type is not NeedType.meals):
            raise Refusal(
                ErrorCode.VALIDATION_ERROR,
                f"This is a need for {need.type.value}.",
                fields={"items" if body.items else "meals": f"Not allowed on a {need.type.value} need"},
            )
        if body.items:
            changes["items"] = _lines(body.items, need.items)
        if body.meals:
            changes["meals"] = body.meals
        if body.status:
            changes["status"] = NeedStatus(body.status)
        elif need.type is not NeedType.outreach:
            changes["status"] = engine.status_for(need.model_copy(update=changes))
        changes["updated_at"] = clock.now()
        tx = repo.tx()
        after = engine.save_in(tx, row, changes)
        tx.commit()
        return after

    after = retrying(attempt)
    if not config.env("REPLAN_BY_STREAM"):  # deployed: the Needs table stream does this
        replanner.on_need_change(repo, need_id)
    return after
