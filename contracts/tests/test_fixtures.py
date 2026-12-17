"""Every fixture validates against its model, and every fixture is listed."""

from __future__ import annotations

import json
import re

import pytest

from garmahat_contracts import fixtures
from garmahat_contracts.events import EVENT_SCHEMA, Event, EventType
from garmahat_contracts.models import Org, Site, StockLine, Task, Volunteer

ALL_FILES = sorted(p.name for p in fixtures.FIXTURES_DIR.glob("*.json"))


def test_every_fixture_file_is_in_the_manifest() -> None:
    assert set(ALL_FILES) == set(fixtures.MANIFEST), "add new fixtures to MANIFEST (or delete stale entries)"


@pytest.mark.parametrize("name", sorted(fixtures.MANIFEST))
def test_fixture_validates(name: str) -> None:
    fixtures.validate(name)


@pytest.mark.parametrize("name", ALL_FILES)
def test_fixture_round_trips_unchanged(name: str) -> None:
    """Parsing and re-serialising gives the same JSON: no silent coercion, no missing fields."""
    assert fixtures.dump(name, fixtures.validate(name)) == fixtures.load_raw(name)


def test_stable_seed_ids() -> None:
    sites = {s["site_id"] for s in fixtures.load_raw("sites.json")}
    assert {f"sit_cp_0{i}" for i in range(1, 5)} <= sites
    assert {"sit_shelter_01", "sit_shelter_02", "sit_shelter_03"} <= sites
    assert {o["org_id"] for o in fixtures.load_raw("orgs.json")} == {"org_01", "org_02", "org_03"}
    assert {v["volunteer_id"] for v in fixtures.load_raw("volunteers.json")} == {f"vol_0{i}" for i in range(1, 7)}


def test_references_point_to_known_ids() -> None:
    org_ids = {Org.model_validate(o).org_id for o in fixtures.load_raw("orgs.json")}
    sites = [Site.model_validate(s) for s in fixtures.load_raw("sites.json")]
    site_ids = {s.site_id for s in sites}
    assert all(s.org_id in org_ids for s in sites if s.org_id)
    for v in fixtures.load_raw("volunteers.json"):
        assert Volunteer.model_validate(v).org_id in org_ids
    for line in fixtures.load_raw("stock.json"):
        assert StockLine.model_validate(line).site_id in site_ids
    for t in fixtures.load_raw("tasks.json"):
        task = Task.model_validate(t)
        for stop in (task.pickup, task.drop):
            assert stop.site_id is None or stop.site_id in site_ids


def test_stock_fixtures_are_balanced() -> None:
    for line in fixtures.load_raw("stock.json"):
        assert StockLine.model_validate(line).is_balanced()


def test_unassigned_stops_never_expose_an_address() -> None:
    for t in fixtures.load_raw("tasks.json"):
        task = Task.model_validate(t)
        assert task.pickup.address is None and task.drop.address is None


def test_event_log_is_ordered_and_typed() -> None:
    log = [Event.model_validate(e) for e in fixtures.load_raw("events_night.json")]
    assert [(e.ts, e.event_id) for e in log] == sorted((e.ts, e.event_id) for e in log)
    for e in log:
        e.typed_payload()


def test_every_event_type_has_a_payload_model() -> None:
    assert set(EVENT_SCHEMA) == set(EventType)


def test_no_real_contact_details_in_fixtures() -> None:
    """Only the documented public helplines may appear; emails must be example.com."""
    allowed_numbers = {"14461", "919871013284", "1098", "112", "102"}
    for path in fixtures.FIXTURES_DIR.glob("*.json"):
        text = path.read_text(encoding="utf-8")
        for email in re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", text):
            assert email.endswith("@example.com"), f"{path.name}: {email}"
        for phone in re.findall(r"\+?\d[\d -]{8,}\d", text):
            digits = re.sub(r"\D", "", phone)
            if len(digits) >= 10 and not digits.startswith("2026"):
                assert digits in allowed_numbers or digits.startswith("000"), f"{path.name}: {phone}"


def test_fixtures_are_pretty_printed_utf8() -> None:
    for path in fixtures.FIXTURES_DIR.glob("*.json"):
        text = path.read_text(encoding="utf-8")
        assert text == json.dumps(json.loads(text), indent=2, ensure_ascii=False) + "\n", path.name
