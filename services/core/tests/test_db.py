from __future__ import annotations

import pytest
from conftest import Api, seed
from garmahat_contracts import fixtures
from garmahat_contracts.enums import ItemType, Size
from garmahat_contracts.events import Event, EventType, NeedPayload
from garmahat_contracts.fixtures import ListOf
from garmahat_contracts.models import Case, Need, Site, StockLine, Task, Volunteer

from garmahat_core import clock
from garmahat_core.db import TABLES, ConditionFailed, NotFound, Repo, make_event


@pytest.mark.parametrize("name", sorted(n for n, m in fixtures.MANIFEST.items() if m in TABLES))
def test_put_get_roundtrip(repo: Repo, name: str) -> None:
    record = fixtures.validate(name)
    repo.put(record)
    spec = TABLES[type(record)]
    assert repo.get(type(record), getattr(record, spec.pk)) == record


@pytest.mark.parametrize(
    "name", sorted(n for n, m in fixtures.MANIFEST.items() if isinstance(m, ListOf) and m.model in TABLES)
)
def test_every_list_fixture_roundtrips(repo: Repo, name: str) -> None:
    records = fixtures.validate(name)
    for record in records:
        repo.put(record)
    model = type(records[0])
    assert sorted(repo.scan(model), key=repr) == sorted(records, key=repr)


def test_get_missing_raises(repo: Repo) -> None:
    with pytest.raises(NotFound):
        repo.get(Need, "ned_nope")


def test_put_new_refuses_to_overwrite(repo: Repo) -> None:
    need = fixtures.load("need_items.json", Need)
    repo.put(need, "new")
    with pytest.raises(ConditionFailed):
        repo.put(need, "new")


def test_query_geohash_neighbors(seeded: Repo) -> None:
    """Shelter 01 is in ttnft3; the query from any adjacent cell must still find it, and not distant ones."""
    from garmahat_contracts.geo import geohash_neighbors

    for cell in geohash_neighbors("ttnft3"):
        found = {s.site_id for s in seeded.query_geohash(cell, "shelter")}
        assert "sit_shelter_01" in found
        assert "sit_shelter_03" not in found or cell != "ttnft3"
    assert seeded.query_geohash("ttnghy", "shelter") == []
    assert [s.site_id for s in seeded.query_geohash("ttnghy", "collection_point")] == ["sit_cp_01"]


def test_derived_attributes_stay_out_of_the_model(repo: Repo) -> None:
    case = fixtures.validate("cases.json")[0]
    repo.put(case, secret="x")
    row = repo.get_row(Case, case.case_id)
    assert row.extra == {"gh7": case.geohash[:7], "secret": "x"}
    assert [c.case_id for c in repo.query(Case, index="by_gh7", eq=("gh7", case.geohash[:7]))]


def test_events_read_back_in_order_even_within_one_second(repo: Repo) -> None:
    need = fixtures.load("need_items.json", Need)
    sent = [make_event(EventType.NEED_CHANGED, need.need_id, NeedPayload(need=need), clock.now()) for _ in range(20)]
    for evt in reversed(sent):
        repo.append_event(evt)
    assert [e.event_id for e in repo.query(Event, eq=("entity_id", need.need_id))] == [e.event_id for e in sent]


def test_tx_is_all_or_nothing_and_publishes_only_after_commit(repo: Repo, published: list[Event]) -> None:
    task = fixtures.load("task_offered.json", Task)
    need = fixtures.load("need_items.json", Need)
    repo.put(task)
    tx = repo.tx()
    tx.event(EventType.NEED_CREATED, need.need_id, NeedPayload(need=need))
    tx.put(need)
    tx.update(Task, task.task_id, set_={"qty": 5}, where=[("version", "=", 99)], on_fail=ValueError("stale"))
    with pytest.raises(ValueError, match="stale"):
        tx.commit()
    assert repo.find(Need, need.need_id) is None
    assert repo.get(Task, task.task_id).qty == 30
    assert published == []


def test_update_nested_and_remove(repo: Repo) -> None:
    vol = fixtures.validate("volunteers.json")[0]
    repo.put(vol)
    tx = repo.tx()
    tx.update(
        Volunteer,
        vol.volunteer_id,
        set_={"location_updated_at": None},
        add={"kit.blankets": -1},
        where=[("kit.blankets", ">=", 1)],
    )
    tx.commit()
    after = repo.get(Volunteer, vol.volunteer_id)
    assert (after.kit.blankets, after.kit.meals, after.location_updated_at) == (9, 10, None)


def test_update_never_creates_a_record(repo: Repo) -> None:
    tx = repo.tx()
    tx.update(Volunteer, "vol_ghost", set_={"on_shift": True})
    with pytest.raises(ConditionFailed):
        tx.commit()


def test_api_sites_returns_seeded_sites(api: Api, repo: Repo) -> None:
    seed(repo)
    reply = api("GET", "/sites")
    assert reply.status == 200
    assert [Site.model_validate(s) for s in reply.json] == sorted(
        fixtures.validate("sites.json"), key=lambda s: s.site_id
    )
    shelters = api("GET", "/sites", kind="shelter").json
    assert {s["kind"] for s in shelters} == {"shelter"}
    assert api("GET", "/sites", kind="castle").status == 422


def test_stock_line_key(seeded: Repo) -> None:
    line = seeded.get(StockLine, ("sit_cp_02", "blanket#adult"))
    assert (line.item_type, line.size, line.is_balanced()) == (ItemType.blanket, Size.adult, True)
