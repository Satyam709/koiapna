"""Street reports and the coordinator's case queue."""

from __future__ import annotations

from garmahat_contracts.api import CaseReviewRequest, DusibHandoffRequest, FollowupRequest, ReportResponse
from garmahat_contracts.common import Lat, Lng, ShortText
from garmahat_contracts.enums import CaseStatus
from garmahat_contracts.models import Case
from pydantic import BaseModel

from .. import deps, outreach, storage
from . import multipart
from .http import form, json_body, query_as, route


class ReportFields(BaseModel):
    lat: Lat
    lng: Lng
    note: ShortText | None = None


@route("POST", "/reports", status=201)
def create_report() -> ReportResponse:
    parts, current = form(), deps.get()
    fields = ReportFields.model_validate(
        {n: parts[n].data.decode("utf-8", "replace").strip() for n in ("lat", "lng", "note") if n in parts}
    )
    upload = multipart.image(parts, required=False)
    image_key = storage.put_raw("reports", *upload) if upload else None
    case = outreach.report(
        current.repo, current.ai, image_key=image_key, lat=fields.lat, lng=fields.lng, note=fields.note or None
    )
    return ReportResponse(
        case=case, dusib=outreach.dusib_handoff(case), child_escalation=outreach.child_escalation(case)
    )


@route("POST", "/reports/{case_id}/followup")
def follow_up(case_id: str) -> Case:
    return outreach.follow_up(deps.get().repo, case_id, json_body(FollowupRequest).answer)


@route("POST", "/reports/{case_id}/dusib-handoff")
def dusib_handoff(case_id: str) -> Case:
    json_body(DusibHandoffRequest)
    return outreach.mark_handed_to_dusib(deps.get().repo, case_id)


@route("GET", "/cases", roles=("coordinator",))
def list_cases() -> list[Case]:
    status: CaseStatus | None = query_as("status", CaseStatus, None)
    found = [
        c
        for s in ([status] if status else list(CaseStatus))
        for c in deps.get().repo.query(Case, index="by_status", eq=("status", s.value))
    ]
    return sorted(found, key=lambda c: (c.reported_at, c.case_id), reverse=True)


@route("GET", "/cases/{case_id}", roles=("volunteer", "coordinator"))
def get_case(case_id: str) -> Case:
    return deps.get().repo.get(Case, case_id)


@route("POST", "/cases/{case_id}/review", roles=("coordinator",))
def review_case(case_id: str) -> Case:
    body, repo = json_body(CaseReviewRequest), deps.get().repo
    if body.action == "merge":
        assert body.merge_into is not None
        return outreach.merge(repo, case_id, body.merge_into)
    return outreach.keep_separate(repo, case_id)
