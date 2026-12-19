"""Give warmth: photo check, item codes, scans, tracking, uploads."""

from __future__ import annotations

import re
from datetime import timedelta

from garmahat_contracts.ai import ItemCheckResult
from garmahat_contracts.api import CreateItemRequest, ItemCheckResponse, ItemTracking, ScanRequest, UploadResponse
from garmahat_contracts.enums import Decision, Handoff, ItemStatus, NeedType, ScanEvent
from garmahat_contracts.errors import ErrorCode
from garmahat_contracts.events import Event, EventType, ItemCheckedPayload, ItemPayload
from garmahat_contracts.ids import new_id, new_item_code
from garmahat_contracts.models import Item, ItemDecision, Site, Task
from garmahat_contracts.rules import ITEM_CHECK_TTL_HOURS, SCAN_TO_STATUS, TASK_TERMINAL, scan_allowed

from .. import clock, custody, deps, dispatch, ledger, storage
from ..ai_client import AiUnavailable
from ..db import ConditionFailed, Repo, Row, Tx
from ..refusal import Refusal
from . import multipart
from .auth import require_org, require_volunteer
from .http import Redirect, caller, form, json_body, query, route

UNCHECKED = ItemDecision(
    decision=Decision.needs_review,
    reasons=["the photo could not be checked automatically"],
    message_en="Thank you! We couldn't check the photo just now. A volunteer will look at it when you hand it over.",
    message_hi="धन्यवाद! अभी फ़ोटो की जाँच नहीं हो सकी। सामान देते समय हमारे स्वयंसेवक इसे देख लेंगे।",
)


@route("POST", "/items/check")
def check_item() -> ItemCheckResponse:
    upload = multipart.image(form())
    assert upload is not None
    image_key = storage.put_raw("items", *upload)
    try:
        result = deps.get().ai.item_check(image_key)
    except AiUnavailable:
        result = ItemCheckResult(facts=None, decision=UNCHECKED)
    expires = clock.now() + timedelta(hours=ITEM_CHECK_TTL_HOURS)
    check = ItemCheckResponse(check_id=new_id("chk"), facts=result.facts, decision=result.decision, expires_at=expires)
    tx = deps.get().repo.tx()
    tx.put(check, new=True, extra={"image_key": image_key, "ttl": int(expires.timestamp())})
    tx.event(
        EventType.ITEM_CHECKED,
        check.check_id,
        ItemCheckedPayload(
            check_id=check.check_id,
            item_type=result.facts.item_type if result.facts else None,
            facts=result.facts,
            decision=result.decision.decision,
        ),
    )
    tx.commit()
    return check


@route("POST", "/items", status=201)
def create_item() -> Item:
    body, repo = json_body(CreateItemRequest), deps.get().repo
    check = repo.find(ItemCheckResponse, body.check_id)
    if check is None or check.expires_at <= clock.now():
        raise Refusal(ErrorCode.CHECK_EXPIRED, "That photo check has expired. Please take the photo again.")
    if check.decision.decision is Decision.reject:
        raise Refusal(ErrorCode.ITEM_REJECTED, check.decision.message_en, reasons=check.decision.reasons)
    if body.drop_site_id:
        repo.get(Site, body.drop_site_id)
    now = clock.now()
    for _ in range(10):
        item = Item(
            item_code=new_item_code(),
            check_id=check.check_id,
            item_type=body.item_type,
            size=body.size,
            quantity=body.quantity,
            condition=check.facts.condition if check.facts else None,
            facts=check.facts,
            decision=check.decision,
            donor_ref=new_id("dnr"),
            handoff=body.handoff,
            drop_site_id=body.drop_site_id if body.handoff is Handoff.drop_off else None,
            holder_site_id=None,
            task_id=None,
            status=ItemStatus.checked,
            delivered_to=None,
            proof_key=None,
            created_at=now,
            updated_at=now,
        )
        tx = repo.tx()
        # The address and contact stay out of the model, so no response or event can carry them.
        private = {
            "notify": body.notify.model_dump(mode="json") if body.notify else None,
            "pickup": body.pickup.model_dump(mode="json") if body.pickup else None,
        }
        tx.put(item, new=True, extra=private)
        tx.event(EventType.ITEM_CREATED, item.item_code, ItemPayload(item=item))
        try:
            tx.commit()
            return item
        except ConditionFailed:
            continue  # that GM- code is taken: draw another
    raise RuntimeError("no free item code after 10 tries")


@route("GET", "/items/{item_code}")
def track_item(item_code: str) -> ItemTracking:
    repo = deps.get().repo
    return ItemTracking(item=repo.get(Item, item_code), timeline=repo.query(Event, eq=("entity_id", item_code)))


def _refuse_scan(item: Item, event: ScanEvent, why: str = "") -> Refusal:
    return Refusal(
        ErrorCode.INVALID_TRANSITION,
        why or f"{item.item_code} is {item.status.value}; it can't be scanned as {event.value} now.",
        status=item.status.value,
    )


@route("POST", "/items/{item_code}/scan", roles=("org", "volunteer", "coordinator"))
def scan_item(item_code: str) -> Item:
    body, repo, who = json_body(ScanRequest), deps.get().repo, caller()
    row = repo.get_row(Item, item_code)
    item = row.value
    if body.volunteer_id:
        require_volunteer(who, body.volunteer_id)
    site = repo.get(Site, body.site_id) if body.site_id else None
    if site is not None and who.volunteer_id is None:
        require_org(who, site.org_id)
    if not scan_allowed(item.status, body.event):
        raise _refuse_scan(item, body.event)
    if body.event in (ScanEvent.received, ScanEvent.rejected) and _travelling(repo, item):
        raise _refuse_scan(item, body.event, f"{item.item_code} is on its way with task {item.task_id}.")
    tx = repo.tx()
    moved = custody.move_in(
        tx,
        row,
        SCAN_TO_STATUS[body.event],
        site_id=site.site_id if site else None,
        site_name=site.name if site else None,
        task_id=body.task_id,
        volunteer_id=body.volunteer_id or who.volunteer_id,
        # While a loose item travels, remember whose shelf it is booked on.
        extra={"shelf_site": item.holder_site_id if body.event is ScanEvent.picked else None},
    )
    _stock_in(tx, row, moved, body.event)
    try:
        tx.commit()
    except ConditionFailed:
        raise _refuse_scan(repo.get(Item, item_code), body.event) from None
    if body.event is ScanEvent.received:
        dispatch.dispatch_open_needs(repo, NeedType.items)
    return moved


def _travelling(repo: Repo, item: Item) -> bool:
    task = repo.find(Task, item.task_id) if item.task_id else None
    return task is not None and task.status not in TASK_TERMINAL


def _stock_in(tx: Tx, row: Row[Item], moved: Item, event: ScanEvent) -> None:
    """Keep the ledger in step with loose items. Items on a task are settled by the task itself."""
    item = row.value
    if item.task_id is not None:
        return
    kind, size, qty = item.item_type, item.size, item.quantity
    came_from, here = row.extra.get("shelf_site"), item.holder_site_id
    if event is ScanEvent.received and moved.holder_site_id:
        if item.status is ItemStatus.in_transit and came_from:
            if came_from == moved.holder_site_id:  # back where it started
                ledger.settle_in(tx, came_from, kind, size, release=qty)
                return
            ledger.settle_in(tx, came_from, kind, size, consume=qty)
        if item.status is not ItemStatus.bundled:
            ledger.receive_in(tx, moved.holder_site_id, kind, size, qty)
    elif event is ScanEvent.picked and here:
        ledger.reserve_in(tx, here, kind, size, qty)
    elif event is ScanEvent.delivered and came_from:
        ledger.settle_in(tx, came_from, kind, size, consume=qty)
    elif event is ScanEvent.rejected and here:
        ledger.write_off_in(tx, here, kind, size, qty)


@route("POST", "/uploads/proof", roles=("volunteer",), status=201)
def upload_proof() -> UploadResponse:
    upload = multipart.image(form())
    assert upload is not None
    raw_key = storage.put_raw("proof", *upload)
    try:
        blurred = deps.get().ai.blur(raw_key)
    except AiUnavailable:  # never keep or show a photo whose faces we couldn't blur
        raise Refusal(
            ErrorCode.RATE_LIMITED, "We couldn't process the photo just now. Deliver without it, or try again."
        ) from None
    return UploadResponse(key=blurred.blurred_key, faces_blurred=blurred.faces_blurred)


@route("GET", "/media")
def get_media() -> Redirect:
    key = query("key") or ""
    if not re.fullmatch(r"media/[A-Za-z0-9/_.-]{1,500}", key) or ".." in key:
        raise Refusal(ErrorCode.VALIDATION_ERROR, "That isn't a media key.", fields={"key": "Invalid value"})
    url = storage.signed_media_url(key)
    if url is None:
        raise Refusal(ErrorCode.NOT_FOUND, "That photo or recording was not found.")
    return Redirect(url)
