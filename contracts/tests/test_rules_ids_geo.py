from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from garmahat_contracts import ai, api, ids, rules
from garmahat_contracts.enums import ItemStatus, ScanEvent, TaskAction, TaskStatus
from garmahat_contracts.events import Event
from garmahat_contracts.geo import geohash_decode, geohash_encode, geohash_neighbors, haversine_m
from garmahat_contracts.models import Need

IST = timezone(timedelta(hours=5, minutes=30))


# --------------------------------------------------------------------------- task state machine
@pytest.mark.parametrize(
    ("current", "to"),
    [
        ("offered", "claimed"),
        ("offered", "expired"),
        ("offered", "escalated"),
        ("offered", "cancelled"),
        ("claimed", "picked"),
        ("claimed", "offered"),
        ("claimed", "cancelled"),
        ("picked", "delivered"),
        ("escalated", "claimed"),
    ],
)
def test_allowed_transitions_from_team_plan(current: str, to: str) -> None:
    assert rules.can_transition(TaskStatus(current), TaskStatus(to))


@pytest.mark.parametrize(
    ("current", "to"),
    [
        ("offered", "delivered"),
        ("offered", "picked"),
        ("claimed", "delivered"),
        ("delivered", "offered"),
        ("picked", "claimed"),
    ],
)
def test_forbidden_transitions(current: str, to: str) -> None:
    assert not rules.can_transition(TaskStatus(current), TaskStatus(to))


def test_terminal_states_have_no_exits() -> None:
    for status in rules.TASK_TERMINAL:
        assert rules.TASK_TRANSITIONS[status] == frozenset()


def test_every_action_target_is_a_legal_transition() -> None:
    for action, (sources, target) in rules.TASK_ACTION_EFFECT.items():
        for source in sources:
            assert target is None or rules.can_transition(source, target), (action, source, target)


def test_deliver_before_pickup_is_rejected() -> None:
    assert not rules.action_allowed(TaskAction.deliver, TaskStatus.claimed)
    assert rules.action_allowed(TaskAction.deliver, TaskStatus.picked)


def test_item_scans() -> None:
    assert rules.scan_allowed(ItemStatus.checked, ScanEvent.received)
    assert rules.scan_allowed(ItemStatus.in_transit, ScanEvent.delivered)
    assert not rules.scan_allowed(ItemStatus.delivered, ScanEvent.received)
    assert not rules.scan_allowed(ItemStatus.checked, ScanEvent.delivered)


# --------------------------------------------------------------------------- time
def test_night_window_is_18_to_08_ist() -> None:
    start, end = rules.night_window(date(2026, 12, 17))
    assert start == datetime(2026, 12, 17, 12, 30, tzinfo=UTC)
    assert end == datetime(2026, 12, 18, 2, 30, tzinfo=UTC)


def test_after_midnight_ist_belongs_to_previous_night() -> None:
    assert rules.night_of(datetime(2026, 12, 18, 1, 30, tzinfo=IST)) == date(2026, 12, 17)
    assert rules.night_of(datetime(2026, 12, 17, 23, 30, tzinfo=IST)) == date(2026, 12, 17)
    assert rules.night_of(datetime(2026, 12, 18, 9, 0, tzinfo=IST)) == date(2026, 12, 18)


def test_datetimes_are_normalised_to_utc_and_naive_rejected() -> None:
    raw = {
        "need_id": "ned_x1",
        "org_id": "org_01",
        "type": "meals",
        "site_id": None,
        "case_id": None,
        "lat": 28.6,
        "lng": 77.2,
        "items": None,
        "meals": 10,
        "deadline": "2026-12-17T23:30:00+05:30",
        "urgency": 2,
        "status": "open",
        "created_at": "2026-12-17T18:00:00Z",
        "updated_at": "2026-12-17T18:00:00Z",
    }
    need = Need.model_validate(raw)
    assert need.model_dump(mode="json")["deadline"] == "2026-12-17T18:00:00Z"
    with pytest.raises(ValidationError):
        Need.model_validate({**raw, "deadline": "2026-12-17T23:30:00"})


# --------------------------------------------------------------------------- ids
def test_new_id_matches_pattern_and_sorts_by_time() -> None:
    a = ids.new_id("tsk", now_ms=1_000)
    b = ids.new_id("tsk", now_ms=2_000)
    assert re.fullmatch(r"tsk_[0-9A-Z]{26}", a)
    assert a < b


def test_item_code_format() -> None:
    for _ in range(200):
        code = ids.new_item_code()
        assert re.fullmatch(r"GM-[A-Z0-9]{4}", code)
        assert not set(code[3:]) & set("01ILOU")


def test_ids_with_wrong_prefix_are_rejected() -> None:
    with pytest.raises(ValidationError):
        api.AssignRequest.model_validate({"volunteer_id": "tsk_01", "version": 0})


# --------------------------------------------------------------------------- request validation
def test_drop_off_requires_site() -> None:
    with pytest.raises(ValidationError):
        api.CreateItemRequest.model_validate(
            {"check_id": "chk_1a", "item_type": "blanket", "size": "adult", "handoff": "drop_off"}
        )


def test_empty_patch_is_rejected() -> None:
    with pytest.raises(ValidationError):
        api.PatchNeedRequest.model_validate({})


def test_unknown_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        api.FollowupRequest.model_validate({"answer": "yes", "extra": 1})


def test_event_payload_must_match_type() -> None:
    with pytest.raises(ValidationError):
        Event.model_validate(
            {
                "event_id": "evt_x1",
                "entity_id": "tsk_01",
                "entity_type": "task",
                "ts": "2026-12-17T18:00:00Z",
                "type": "TASK_CLAIMED",
                "payload": {"not": "a task"},
            }
        )


def test_ai_cache_key_is_stable_and_order_independent() -> None:
    a = ai.ai_cache_key("triage", {"lat": 1, "lng": 2})
    b = ai.ai_cache_key("triage", {"lng": 2, "lat": 1})
    assert a == b and a.startswith("triage/")
    req = ai.ItemCheckRequest(image_key="raw/x.jpg")
    assert ai.ai_cache_key("item_check", req) == ai.ai_cache_key("item_check", {"image_key": "raw/x.jpg"})


# --------------------------------------------------------------------------- geo
def test_geohash_known_value() -> None:
    # India Gate, Delhi
    assert geohash_encode(28.6129, 77.2295, 7) == "ttnfv2u"
    lat, lng = geohash_decode("ttnfv2u")
    assert haversine_m(lat, lng, 28.6129, 77.2295) < 100


def test_geohash_neighbors() -> None:
    cells = geohash_neighbors("ttnfv2u")
    assert len(cells) == 9 and "ttnfv2u" in cells
    assert all(len(c) == 7 for c in cells)


def test_haversine_150m() -> None:
    # ~0.00135 degrees of latitude is ~150 m
    assert 140 < haversine_m(28.6, 77.2, 28.60135, 77.2) < 160
