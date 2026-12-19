"""Wedding food: offers with a safe-until gate, and Hindi voice drafts."""

from __future__ import annotations

from datetime import timedelta

from garmahat_contracts.ai import FoodLotDraft
from garmahat_contracts.api import CreateFoodOfferRequest
from garmahat_contracts.enums import FoodLotStatus, NeedType
from garmahat_contracts.errors import ErrorCode
from garmahat_contracts.events import EventType, FoodPayload
from garmahat_contracts.ids import new_id
from garmahat_contracts.models import FoodLot

from .. import clock, deps, dispatch, needs, storage
from .. import food as rules
from ..ai_client import AiUnavailable
from ..notify import logger
from ..refusal import Refusal
from . import multipart
from .http import form, json_body, route

DRAFT_FIELDS = ["dishes", "portions", "veg", "cooked_at", "storage"]


@route("POST", "/food-offers", status=201)
def create_food_offer() -> FoodLot:
    body, repo, now = json_body(CreateFoodOfferRequest), deps.get().repo, clock.now()
    if not body.checklist_ok:
        raise Refusal(
            ErrorCode.CHECKLIST_REQUIRED, "Please confirm this is untouched kitchen surplus that was kept covered."
        )
    if body.cooked_at > now + timedelta(minutes=5):
        raise Refusal(
            ErrorCode.VALIDATION_ERROR, "Cooked-at is in the future.", fields={"cooked_at": "Must be in the past"}
        )
    lot = FoodLot(
        offer_id=new_id("ofr"),
        donor_ref=new_id("dnr"),
        lat=body.lat,
        lng=body.lng,
        dishes=body.dishes,
        portions=body.portions,
        veg=body.veg,
        cooked_at=body.cooked_at,
        storage=body.storage,
        safe_until=rules.compute_safe_until(body.cooked_at, body.storage),
        pickup_by=body.pickup_by,
        checklist_ok=True,
        status=FoodLotStatus.open,
        created_at=now,
        updated_at=now,
    )
    rows = [r for r in needs.active(repo) if r.value.type is NeedType.meals]
    _, pickup_minutes, fastest = dispatch.food_plan(repo, lot, rows)
    trip = pickup_minutes + (fastest or 0.0)
    if rules.is_too_late(lot.safe_until, trip, now):
        raise Refusal(
            ErrorCode.TOO_LATE,
            "Thank you! This food can't reach anyone at least 30 minutes before it stops being safe, "
            "so we can't take it tonight.",
            safe_until=clock.iso(lot.safe_until),
            earliest_arrival=clock.iso(now + timedelta(minutes=trip)),
        )
    tx = repo.tx()
    private = {"address": body.address, "notify": body.notify.model_dump(mode="json") if body.notify else None}
    tx.put(lot, new=True, extra=private)
    tx.event(EventType.FOOD_OFFERED, lot.offer_id, FoodPayload(food_lot=lot))
    tx.commit()
    try:
        dispatch.dispatch_lot(repo, lot.offer_id)
    except Exception:
        logger.exception("dispatch failed; the sweep will retry", extra={"offer_id": lot.offer_id})
    return repo.get(FoodLot, lot.offer_id)


@route("POST", "/food-offers/voice")
def food_offer_from_voice() -> FoodLotDraft:
    key = storage.put_raw("voice", *multipart.audio(form()))
    try:
        return deps.get().ai.voice_food(key)
    except AiUnavailable:  # an empty draft: the donor fills in the form instead
        return FoodLotDraft(
            draft_id=new_id("drf"),
            transcript="",
            dishes=[],
            portions=None,
            veg=None,
            cooked_at=None,
            storage=None,
            missing=DRAFT_FIELDS,
            to_confirm=True,
        )


@route("GET", "/food-offers/{offer_id}")
def get_food_offer(offer_id: str) -> FoodLot:
    return deps.get().repo.get(FoodLot, offer_id)
