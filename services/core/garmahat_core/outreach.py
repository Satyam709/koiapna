"""Street reports: triage, merge duplicates, hand off to DUSIB, send warmth now.

A report always becomes a case. AI trouble only changes how it is labelled.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from urllib.parse import quote

from garmahat_contracts import rules
from garmahat_contracts.ai import DedupRequest, TriageRequest
from garmahat_contracts.api import ChildEscalation, DusibHandoff
from garmahat_contracts.enums import CaseStatus, DedupVerdict, FollowupAnswer, NeedStatus, NeedType, Risk
from garmahat_contracts.errors import ErrorCode
from garmahat_contracts.events import CasePayload, EventType, NeedPayload
from garmahat_contracts.geo import geohash_encode, geohash_neighbors, haversine_m
from garmahat_contracts.ids import new_id
from garmahat_contracts.models import Case, Need, TriageResult
from garmahat_contracts.rules import DEDUP_RADIUS_M, DEDUP_WINDOW_MINUTES, IST

from . import clock, dispatch, notify, weather
from .ai_client import AiClient, AiUnavailable
from .db import Repo, retrying
from .refusal import Refusal

URGENCY = {Risk.HIGH: 3, Risk.MEDIUM: 2, Risk.LOW: 1}
CLOSED = (CaseStatus.merged, CaseStatus.closed)


# --------------------------------------------------------------------------- triage
def triage_without_ai(temp_c: float, at: datetime, why: str) -> TriageResult:
    """Temperature and hour only, always flagged for review."""
    score, reasons = 0, []
    if temp_c < 5:
        score += 3
        reasons.append(f"+3 temperature {temp_c:.0f}°C (below 5°C)")
    elif temp_c < 10:
        score += 1
        reasons.append(f"+1 temperature {temp_c:.0f}°C (below 10°C)")
    if at.astimezone(IST).hour < 5:
        score += 1
        reasons.append("+1 between midnight and 5 AM")
    reasons.append(why)
    risk = Risk.MEDIUM if score >= 4 else Risk.LOW
    return TriageResult(facts=None, risk=risk, score=score, reasons=reasons, escalate_child=False, needs_review=True)


def _triage(
    ai: AiClient, image_key: str | None, lat: float, lng: float, at: datetime
) -> tuple[TriageResult, str | None]:
    temp_c, wind = weather.current()
    if image_key is None:
        return triage_without_ai(temp_c, at, "no photo: unverified report, needs review"), None
    try:
        result = ai.triage(TriageRequest(image_key=image_key, lat=lat, lng=lng, at=at, temp_c=temp_c, wind_kmh=wind))
        return result.triage, result.blurred_key
    except AiUnavailable:
        return triage_without_ai(temp_c, at, "photo could not be checked automatically: needs review"), None


# --------------------------------------------------------------------------- duplicates
def nearby(repo: Repo, case: Case) -> list[Case]:
    """Open cases within 150 m and 45 min, nearest first. Nothing outside this ever merges."""
    since = clock.iso(case.reported_at - timedelta(minutes=DEDUP_WINDOW_MINUTES))
    found = []
    for cell in geohash_neighbors(case.geohash[:7]):
        for other in repo.query(Case, index="by_gh7", eq=("gh7", cell), sort=("reported_at", ">=", since)):
            meters = haversine_m(case.lat, case.lng, other.lat, other.lng)
            gap = abs((case.reported_at - other.reported_at).total_seconds()) / 60
            if (
                other.case_id != case.case_id
                and other.status not in CLOSED
                and meters <= DEDUP_RADIUS_M
                and gap <= DEDUP_WINDOW_MINUTES
            ):
                found.append((meters, other.case_id, other))
    return [c for _, _, c in sorted(found, key=lambda f: f[:2])]


def _check_duplicate(repo: Repo, ai: AiClient, case: Case) -> Case:
    """Merge only when the AI is sure **and** the pair is inside the window; unsure goes to a person."""
    others = nearby(repo, case)
    if not others:
        return case
    target, similarity, verdict = others[0], None, DedupVerdict.possible
    try:
        answer = ai.dedup(
            DedupRequest(
                case_id=case.case_id,
                blurred_key=case.blurred_image_key,
                lat=case.lat,
                lng=case.lng,
                at=case.reported_at,
            )
        )
        verdict, similarity = answer.verdict, answer.similarity
        match = next((c for c in others if c.case_id == answer.match_case_id), None)
        if verdict is DedupVerdict.merge and match is None:
            verdict = DedupVerdict.possible  # it matched something outside 150 m / 45 min
        target = match or target
    except AiUnavailable:
        pass  # distance and time alone are never enough to merge
    if verdict is DedupVerdict.none:
        return case
    if verdict is DedupVerdict.merge:
        return merge(repo, case.case_id, target.case_id, similarity)
    return _update(
        repo,
        case.case_id,
        {"status": CaseStatus.possible_duplicate, "possible_duplicate_of": target.case_id},
        EventType.CASE_POSSIBLE_DUPLICATE,
        other_case_id=target.case_id,
        similarity=similarity,
    )


def _update(repo: Repo, case_id: str, changes: dict[str, Any], type_: EventType, **payload: Any) -> Case:
    def attempt() -> Case:
        case = repo.get(Case, case_id)
        fields = {**changes, "updated_at": clock.now()}
        after = case.model_copy(update=fields)
        tx = repo.tx()
        tx.update(Case, case_id, set_=fields, where=[("status", "=", case.status.value)])
        tx.event(type_, case_id, CasePayload(case=after, **payload))
        tx.commit()
        return after

    return retrying(attempt)


def merge(repo: Repo, case_id: str, into_id: str, similarity: float | None = None) -> Case:
    def attempt() -> Case:
        case, target = repo.get(Case, case_id), repo.get(Case, into_id)
        while target.merged_into:
            target = repo.get(Case, target.merged_into)
        if case.status in CLOSED:
            return case
        if target.case_id == case_id:
            raise Refusal(ErrorCode.VALIDATION_ERROR, "A report can't be merged into itself.")
        changes = {
            "status": CaseStatus.merged,
            "merged_into": target.case_id,
            "possible_duplicate_of": None,
            "updated_at": clock.now(),
        }
        tx = repo.tx()
        tx.update(Case, case_id, set_=changes, where=[("status", "=", case.status.value)])
        tx.update(
            Case, target.case_id, add={"merged_count": 1 + case.merged_count}, where=[("merged_into", "missing", None)]
        )
        tx.event(
            EventType.CASE_MERGED,
            case_id,
            CasePayload(case=case.model_copy(update=changes), other_case_id=target.case_id, similarity=similarity),
        )
        tx.commit()
        return repo.get(Case, case_id)

    return retrying(attempt)


def keep_separate(repo: Repo, case_id: str) -> Case:
    """Not a duplicate after all: this person gets their own visit."""
    case = repo.get(Case, case_id)
    if case.status is not CaseStatus.possible_duplicate:
        return case
    _update(repo, case_id, {"status": CaseStatus.new, "possible_duplicate_of": None}, EventType.CASE_POSSIBLE_DUPLICATE)
    return send_help(repo, case_id)


# --------------------------------------------------------------------------- intake
def report(repo: Repo, ai: AiClient, *, image_key: str | None, lat: float, lng: float, note: str | None) -> Case:
    at = clock.now()
    triage, blurred_key = _triage(ai, image_key, lat, lng, at)
    case = Case(
        case_id=new_id("cas"),
        lat=lat,
        lng=lng,
        geohash=geohash_encode(lat, lng),
        note=note,
        has_photo=image_key is not None,
        blurred_image_key=blurred_key,
        triage=triage,
        merged_into=None,
        possible_duplicate_of=None,
        merged_count=0,
        status=CaseStatus.new,
        outcome=None,
        followup_answer=None,
        handed_to_dusib_at=None,
        reported_at=at,
        updated_at=at,
    )
    tx = repo.tx()
    tx.put(case, new=True)
    tx.event(EventType.CASE_CREATED, case.case_id, CasePayload(case=case))
    tx.commit()
    if triage.escalate_child:
        notify.alert(
            "Garmahat: a child may be outside", f"{case.case_id} at {lat:.4f}, {lng:.4f}. Call Childline 1098 now."
        )
    case = _check_duplicate(repo, ai, case)
    if case.status is CaseStatus.new:
        case = send_help(repo, case.case_id)
    return case


def send_help(repo: Repo, case_id: str) -> Case:
    """Raise the outreach need (blanket and meal from the nearest vetted van) and dispatch it."""
    case = repo.get(Case, case_id)
    now = clock.now()
    need = Need(
        need_id=new_id("ned"),
        org_id=None,
        type=NeedType.outreach,
        site_id=None,
        case_id=case_id,
        lat=case.lat,
        lng=case.lng,
        items=None,
        meals=None,
        deadline=rules.night_window(rules.night_of(now))[1],  # we keep trying until morning
        urgency=URGENCY[case.triage.risk],
        status=NeedStatus.open,
        note=None,
        created_at=now,
        updated_at=now,
    )
    tx = repo.tx()
    tx.put(need, new=True)
    tx.event(EventType.NEED_CREATED, need.need_id, NeedPayload(need=need))
    tx.commit()
    dispatch.attempt_dispatch(repo, need.need_id)
    return repo.get(Case, case_id)


def mark_handed_to_dusib(repo: Repo, case_id: str) -> Case:
    case = repo.get(Case, case_id)
    if case.handed_to_dusib_at:
        return case
    changes: dict[str, Any] = {"handed_to_dusib_at": clock.now()}
    if case.status is CaseStatus.new:  # our own van may already be on its way; keep showing that
        changes["status"] = CaseStatus.handed_to_dusib
    return _update(repo, case_id, changes, EventType.CASE_HANDED_TO_DUSIB)


def follow_up(repo: Repo, case_id: str, answer: FollowupAnswer) -> Case:
    return _update(repo, case_id, {"followup_answer": answer}, EventType.CASE_FOLLOWUP)


def close_unhelped(repo: Repo, case_id: str) -> Case:
    """Morning came and nobody reached them. Closed with no outcome, so the numbers show it honestly."""
    case = repo.get(Case, case_id)
    return (
        case if case.status in CLOSED else _update(repo, case_id, {"status": CaseStatus.closed}, EventType.CASE_CLOSED)
    )


# --------------------------------------------------------------------------- what the reporter sees
def dusib_handoff(case: Case) -> DusibHandoff:
    text = (
        f"Person out in the cold near {case.lat:.4f}, {case.lng:.4f}, "
        f"reported at {case.reported_at.astimezone(IST):%H:%M} IST. "
        f"Map: https://maps.google.com/?q={case.lat:.4f},{case.lng:.4f}"
    )
    number = rules.DUSIB_WHATSAPP
    return DusibHandoff(
        call="14461",
        whatsapp=number,
        whatsapp_url=f"https://wa.me/{number.lstrip('+')}?text={quote(text)}",
        prefill_text=text,
    )


def child_escalation(case: Case) -> ChildEscalation | None:
    if not case.triage.escalate_child:
        return None
    return ChildEscalation(
        childline="1098",
        police="112",
        message_en=(
            "A child may be out in the cold. Call Childline 1098 now, or police 112 if the child is in danger."
        ),
        message_hi="एक बच्चा ठंड में बाहर हो सकता है। अभी चाइल्डलाइन 1098 पर कॉल करें, ख़तरा हो तो पुलिस 112 पर।",
    )
