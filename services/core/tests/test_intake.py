"""CORE-3: items, reports and food, with the AI behind FakeAiClient."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from conftest import COLLECTION, COORDINATOR, SHELTER, Api, Clock, events, media, van
from garmahat_contracts import fixtures
from garmahat_contracts.enums import NeedType, Storage
from garmahat_contracts.events import Event, EventType
from garmahat_contracts.models import Case, Item, Need, StockLine

from garmahat_core import config, food
from garmahat_core.ai_client import FakeAiClient
from garmahat_core.db import Repo

JPEG = (media("blanket.jpg"), "image/jpeg")


def check(api: Api) -> str:
    reply = api("POST", "/items/check", {}, files={"image": JPEG})
    assert reply.status == 200, reply.text
    return str(reply.json["check_id"])


def donate(api: Api, **over: Any) -> dict[str, Any]:
    body = {
        "check_id": check(api),
        "item_type": "blanket",
        "size": "adult",
        "handoff": "drop_off",
        "drop_site_id": "sit_cp_02",
        **over,
    }
    reply = api("POST", "/items", body)
    assert reply.status == 201, reply.text
    return dict(reply.json)


# --------------------------------------------------------------------------- item check
def test_item_check_upload_rejects_over_4mb(api: Api) -> None:
    reply = api("POST", "/items/check", {}, files={"image": (b"\xff\xd8\xff" + bytes(4 * 1024 * 1024), "image/jpeg")})
    assert (reply.status, reply.json["error"]["code"]) == (413, "PAYLOAD_TOO_LARGE")


def test_item_check_non_image(api: Api) -> None:
    reply = api("POST", "/items/check", {}, files={"image": (media("not_an_image.txt"), "image/jpeg")})
    assert (reply.status, reply.json["error"]["code"]) == (415, "UNSUPPORTED_MEDIA_TYPE")


def test_item_check_without_photo(api: Api) -> None:
    assert api("POST", "/items/check", {}, files={}).status == 422


def test_item_check_returns_the_fixture_decision(api: Api) -> None:
    reply = api("POST", "/items/check", {}, files={"image": JPEG})
    assert reply.json["decision"] == fixtures.load_raw("ai_item_check_accept.json")["decision"]


def test_item_check_ai_timeout_is_needs_review(api: Api, ai: FakeAiClient) -> None:
    ai.failing.add("item_check")
    reply = api("POST", "/items/check", {}, files={"image": JPEG})
    assert (reply.status, reply.json["decision"]["decision"], reply.json["facts"]) == (200, "needs_review", None)


# --------------------------------------------------------------------------- items
def test_item_created_with_code_format(api: Api, seeded: Repo) -> None:
    item = donate(api)
    assert re.fullmatch(r"GM-[A-Z0-9]{4}", item["item_code"])
    assert events(seeded, item["item_code"]) == [EventType.ITEM_CREATED]


def test_same_key_returns_same_response(api: Api, seeded: Repo) -> None:
    body = {
        "check_id": check(api), "item_type": "blanket", "size": "adult",
        "handoff": "drop_off", "drop_site_id": "sit_cp_02",
    }  # fmt: skip
    first = api("POST", "/items", body, key="tap-00000001")
    second = api("POST", "/items", body, key="tap-00000001")
    assert (first.status, second.status) == (201, 201)
    assert first.text == second.text
    assert second.headers["Idempotent-Replayed"] == "true"
    assert len(seeded.scan(Item)) == 1
    reused = api("POST", "/items", {**body, "size": "child"}, key="tap-00000001")
    assert (reused.status, reused.json["error"]["code"]) == (422, "IDEMPOTENCY_KEY_REUSED")


def test_rejected_check_cannot_become_an_item(api: Api, ai: FakeAiClient, seeded: Repo) -> None:
    ai.answers["item_check"] = "ai_item_check_reject.json"
    body = {"check_id": check(api), "item_type": "blanket", "size": "adult", "handoff": "drop_off"}
    reply = api("POST", "/items", {**body, "drop_site_id": "sit_cp_02"})
    assert (reply.status, reply.json["error"]["code"]) == (422, "ITEM_REJECTED")


def test_expired_check(api: Api, seeded: Repo, now: Clock) -> None:
    check_id = check(api)
    now.advance(hours=25)
    body = {"check_id": check_id, "item_type": "blanket", "size": "adult", "handoff": "drop_off"}
    reply = api("POST", "/items", {**body, "drop_site_id": "sit_cp_02"})
    assert (reply.status, reply.json["error"]["code"]) == (422, "CHECK_EXPIRED")


def test_home_address_never_leaves_the_server(api: Api, seeded: Repo, published: list[Event]) -> None:
    pickup = fixtures.load_raw("create_item_request_pickup.json")["pickup"]
    notify = {"channel": "email", "to": "donor@example.org"}
    item = donate(api, handoff="pickup", drop_site_id=None, pickup=pickup, notify=notify)
    tracking = api("GET", f"/items/{item['item_code']}").text
    everything = tracking + str(item) + "".join(e.model_dump_json() for e in published)
    assert "Fictional flat" not in everything
    assert "donor@example.org" not in everything


def test_scan_chain_and_ledger(api: Api, seeded: Repo) -> None:
    code = donate(api, quantity=2)["item_code"]
    key = ("sit_cp_02", "blanket#adult")
    before = seeded.get(StockLine, key)
    scan = f"/items/{code}/scan"
    received = api("POST", scan, {"event": "received", "site_id": "sit_cp_02"}, auth=COLLECTION)
    assert (received.status, received.json["status"]) == (200, "received")
    assert seeded.get(StockLine, key).available == before.available + 2
    again = api("POST", scan, {"event": "received", "site_id": "sit_cp_02"}, auth=COLLECTION)
    assert (again.status, again.json["error"]["code"]) == (409, "INVALID_TRANSITION")
    assert api("POST", scan, {"event": "picked"}, auth=van(1)).json["status"] == "in_transit"
    assert api("POST", scan, {"event": "delivered"}, auth=van(1)).json["status"] == "delivered"
    after = seeded.get(StockLine, key)
    assert after.is_balanced()
    assert (after.available, after.delivered) == (before.available, before.delivered + 2)
    timeline = [e["type"] for e in api("GET", f"/items/{code}").json["timeline"]]
    assert timeline == ["ITEM_CREATED", "ITEM_RECEIVED", "ITEM_PICKED", "ITEM_DELIVERED"]


def test_item_moved_between_collection_points_keeps_both_ledgers_balanced(api: Api, seeded: Repo) -> None:
    scan = f"/items/{donate(api)['item_code']}/scan"
    api("POST", scan, {"event": "received", "site_id": "sit_cp_02"}, auth=COLLECTION)
    api("POST", scan, {"event": "picked"}, auth=van(1))
    api("POST", scan, {"event": "received", "site_id": "sit_cp_01"}, auth=COLLECTION)
    assert seeded.get(StockLine, ("sit_cp_01", "blanket#adult")).available == 63
    assert all(line.is_balanced() for line in seeded.scan(StockLine))


def test_unusable_item_is_written_off(api: Api, seeded: Repo) -> None:
    scan = f"/items/{donate(api)['item_code']}/scan"
    api("POST", scan, {"event": "received", "site_id": "sit_cp_02"}, auth=COLLECTION)
    assert (
        api("POST", scan, {"event": "rejected", "site_id": "sit_cp_02"}, auth=COLLECTION).json["status"] == "rejected"
    )
    line = seeded.get(StockLine, ("sit_cp_02", "blanket#adult"))
    assert (line.available, line.received, line.is_balanced()) == (48, 100, True)


def test_org_cannot_scan_at_another_orgs_site(api: Api, seeded: Repo) -> None:
    scan = f"/items/{donate(api)['item_code']}/scan"
    assert api("POST", scan, {"event": "received", "site_id": "sit_cp_02"}, auth=SHELTER).status == 403


# --------------------------------------------------------------------------- street reports
def report(api: Api, lat: float = 28.5689, lng: float = 77.2069, photo: bool = True, **fields: Any) -> Any:
    files = {"image": JPEG} if photo else {}
    reply = api("POST", "/reports", {"lat": lat, "lng": lng, **fields}, files=files)
    assert reply.status == 201, reply.text
    return reply.json


def test_report_returns_dusib_handoff(api: Api, seeded: Repo, now: Clock) -> None:
    body = report(api, note="Under the stairs")
    assert body["dusib"]["call"] == "14461"
    assert "28.5689" in body["dusib"]["prefill_text"]
    assert "23:00 IST" in body["dusib"]["prefill_text"]
    assert body["case"]["blurred_image_key"].startswith("media/")
    assert body["case"]["status"] == "outreach_dispatched"


def test_report_ai_timeout_still_creates_case(api: Api, ai: FakeAiClient, seeded: Repo, now: Clock) -> None:
    ai.failing.update({"triage", "dedup"})
    case = report(api)["case"]
    assert case["triage"]["needs_review"] is True
    assert case["triage"]["facts"] is None
    assert case["blurred_image_key"] is None
    assert seeded.get(Case, case["case_id"]).status.value == "outreach_dispatched"


def test_report_without_photo_is_unverified_but_still_gets_help(api: Api, seeded: Repo, now: Clock) -> None:
    case = report(api, photo=False)["case"]
    assert (case["has_photo"], case["triage"]["needs_review"]) == (False, True)
    assert case["status"] == "outreach_dispatched"


def test_child_report_shows_childline(api: Api, ai: FakeAiClient, seeded: Repo) -> None:
    ai.answers["triage"] = "ai_triage_child.json"
    assert report(api)["child_escalation"]["childline"] == "1098"


@pytest.mark.parametrize("fields", [{"lat": 91, "lng": 77}, {"lat": "x", "lng": 77}, {"lng": 77}])
def test_report_bad_position(api: Api, fields: dict[str, Any]) -> None:
    assert api("POST", "/reports", fields, files={}).status == 422


def test_unsure_duplicate_waits_for_review_then_gets_help(api: Api, ai: FakeAiClient, seeded: Repo, now: Clock) -> None:
    first = report(api)["case"]
    ai.failing.add("dedup")  # distance and time alone are never enough to merge
    now.advance(minutes=5)
    second = report(api, lat=28.5691)["case"]
    assert (second["status"], second["possible_duplicate_of"]) == ("possible_duplicate", first["case_id"])
    reply = api("POST", f"/cases/{second['case_id']}/review", {"action": "keep_separate"}, auth=COORDINATOR)
    assert reply.json["status"] == "outreach_dispatched"


def test_merge_counts_on_the_first_case(api: Api, ai: FakeAiClient, seeded: Repo, now: Clock) -> None:
    first = report(api)["case"]
    ai.failing.add("dedup")
    second = report(api)["case"]
    body = {"action": "merge", "merge_into": first["case_id"]}
    assert api("POST", f"/cases/{second['case_id']}/review", body, auth=COORDINATOR).json["status"] == "merged"
    assert seeded.get(Case, first["case_id"]).merged_count == 1


@pytest.mark.parametrize("move", [{"minutes": 46}, {"lat": 28.5705}])
def test_outside_150m_or_45min_is_never_a_duplicate(
    api: Api, ai: FakeAiClient, seeded: Repo, now: Clock, move: dict[str, float]
) -> None:
    report(api)
    ai.answers["dedup"] = "ai_dedup_merge.json"
    now.advance(minutes=move.get("minutes", 0))
    assert report(api, lat=move.get("lat", 28.5689))["case"]["status"] == "outreach_dispatched"


def test_ai_cannot_merge_with_a_case_outside_the_window(api: Api, ai: FakeAiClient, seeded: Repo, now: Clock) -> None:
    report(api)
    ai.answers["dedup"] = "ai_dedup_merge.json"  # says merge with cas_01, which is not nearby
    assert report(api)["case"]["status"] == "possible_duplicate"


def test_dusib_handoff_and_followup(api: Api, seeded: Repo, now: Clock) -> None:
    case_id = report(api)["case"]["case_id"]
    handed = api("POST", f"/reports/{case_id}/dusib-handoff", {"channel": "call"}).json
    assert (handed["handed_to_dusib_at"], handed["status"]) == ("2026-12-17T17:30:00Z", "outreach_dispatched")
    assert api("POST", f"/reports/{case_id}/followup", {"answer": "yes"}).json["followup_answer"] == "yes"
    assert api("POST", "/reports/cas_nope/followup", {"answer": "yes"}).status == 404


# --------------------------------------------------------------------------- food
def offer(api: Api, **over: Any) -> Any:
    return api("POST", "/food-offers", {**fixtures.load_raw("create_food_offer_request.json"), **over})


def test_safe_until_crosses_midnight_utc() -> None:
    """23:30 IST is 18:00 UTC. The 12 h chilled window ends after midnight UTC, on the next UTC day."""
    cooked = datetime.fromisoformat("2026-12-17T23:30:00+05:30")
    assert food.compute_safe_until(cooked, Storage.room_temp) == datetime(2026, 12, 17, 20, 0, tzinfo=UTC)
    assert food.compute_safe_until(cooked, Storage.chilled) == datetime(2026, 12, 18, 6, 0, tzinfo=UTC)


def test_too_late_margin_is_exactly_30_minutes() -> None:
    safe = datetime(2026, 12, 17, 20, 0, tzinfo=UTC)
    assert not food.is_too_late(safe, 10, safe - timedelta(minutes=40))
    assert food.is_too_late(safe, 10, safe - timedelta(minutes=39, seconds=59))


def test_food_too_late_returns_422(api: Api, seeded: Repo, now: Clock) -> None:
    reply = offer(api, cooked_at="2026-12-17T15:50:00Z")  # safe until 17:50, it is 17:30
    assert (reply.status, reply.json["error"]["code"]) == (422, "TOO_LATE")
    assert reply.json["error"]["details"]["safe_until"] == "2026-12-17T17:50:00Z"


def test_food_refused_when_every_need_is_too_far(api: Api, seeded: Repo, now: Clock) -> None:
    need = next(n for n in fixtures.validate("needs.json") if n.type is NeedType.meals)
    seeded.put(need.model_copy(update={"lat": 29.4, "lng": 77.9, "deadline": now.at + timedelta(hours=5)}))
    assert offer(api, cooked_at="2026-12-17T17:00:00Z").json["error"]["code"] == "TOO_LATE"


def test_food_needs_the_checklist(api: Api, seeded: Repo, now: Clock) -> None:
    reply = offer(api, cooked_at="2026-12-17T17:00:00Z", checklist_ok=False)
    assert reply.json["error"]["code"] == "CHECKLIST_REQUIRED"


def test_food_offer_created(api: Api, seeded: Repo, now: Clock) -> None:
    reply = offer(api, cooked_at="2026-12-17T17:00:00Z")
    assert (reply.status, reply.json["safe_until"]) == (201, "2026-12-17T19:00:00Z")
    assert api("GET", f"/food-offers/{reply.json['offer_id']}").json == reply.json


def test_voice_draft_and_its_fallback(api: Api, ai: FakeAiClient) -> None:
    files = {"audio": (b"OggS" + bytes(100), "audio/ogg")}
    assert api("POST", "/food-offers/voice", {}, files=files).json["to_confirm"] is True
    ai.failing.add("voice_food")
    assert api("POST", "/food-offers/voice", {}, files=files).json["missing"]
    assert api("POST", "/food-offers/voice", {}, files={"audio": (b"x", "text/plain")}).status == 415


# --------------------------------------------------------------------------- needs
def test_needs_summary(api: Api, seeded: Repo, now: Clock) -> None:
    for need in fixtures.validate("needs.json"):
        seeded.put(need.model_copy(update={"deadline": now.at + timedelta(hours=3)}))
    body = api("GET", "/needs/summary", lat=28.57, lng=77.23).json
    assert body["lines"][0]["item_type"] == "blanket"
    assert body["meals"] > 0
    assert api("GET", "/needs/summary", lat=28.57).status == 422


def test_create_need_is_scoped_to_the_org(api: Api, seeded: Repo, now: Clock) -> None:
    body = {
        "type": "items", "site_id": "sit_shelter_01", "deadline": "2026-12-17T20:00:00Z",
        "items": [{"item_type": "blanket", "size": "adult", "qty": 5}],
    }  # fmt: skip
    assert api("POST", "/needs", body, auth=COLLECTION).status == 403
    need = api("POST", "/needs", body, auth=SHELTER)
    assert need.status == 201
    assert api("POST", "/needs", {**body, "deadline": "2026-12-17T10:00:00Z"}, auth=SHELTER).status == 422
    assert [n["need_id"] for n in api("GET", "/needs", auth=SHELTER).json] == [need.json["need_id"]]
    assert api("GET", "/needs", auth=COLLECTION).json == []
    assert seeded.get(Need, need.json["need_id"]).org_id == "org_02"


# --------------------------------------------------------------------------- media
def test_media_redirects_only_to_media_keys(api: Api) -> None:
    config.client("s3").put_object(Bucket="t-media", Key="media/cases/a.jpg", Body=b"x")
    reply = api("GET", "/media", params={"key": "media/cases/a.jpg"})
    assert reply.status == 302
    assert "t-media" in reply.headers["Location"]
    assert api("GET", "/media", params={"key": "media/cases/none.jpg"}).status == 404
    for bad in ("raw/reports/a.jpg", "media/../raw/a.jpg", ""):
        assert api("GET", "/media", params={"key": bad}).status == 422


def test_proof_upload_returns_only_the_blurred_copy(api: Api, ai: FakeAiClient) -> None:
    assert api("POST", "/uploads/proof", {}, files={"image": JPEG}, auth=van(1)).json["key"].startswith("media/")
    ai.failing.add("blur")
    assert api("POST", "/uploads/proof", {}, files={"image": JPEG}, auth=van(1)).status == 429
