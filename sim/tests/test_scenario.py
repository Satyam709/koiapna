from __future__ import annotations

from datetime import timedelta

from garmahat_contracts import fixtures
from garmahat_contracts.geo import haversine_m
from garmahat_contracts.rules import DEDUP_RADIUS_M, DEDUP_WINDOW_MINUTES, IST

from garmahat_sim.replay import pick, roll
from garmahat_sim.scenario import COUNTS, generate, load
from garmahat_sim.stage import seed_records


def test_scenario_counts() -> None:
    assert load().counts() == COUNTS == {
        "donations": 40, "reports": 60, "food_lots": 8, "needs": 12, "collection_points": 4, "vans": 6,
    }  # fmt: skip


def test_committed_file_matches_generator_and_is_deterministic() -> None:
    assert load() == generate(42) == generate(42)
    assert generate(7) != generate(42) and generate(7).counts() == COUNTS


def test_uses_the_fixture_sites_and_vans() -> None:
    sc = load()
    sites = {s["site_id"]: s["kind"] for s in fixtures.load_raw("sites.json")}
    assert {sites[c] for c in sc.collection_points} == {"collection_point"}
    assert {sites[n.site_id] for n in sc.needs} <= {"shelter", "outreach_point"}
    assert sc.vans == [f"vol_{n:02d}" for n in range(1, 7)]


def test_night_crosses_midnight_ist() -> None:
    sc = load()
    start = sc.start.astimezone(IST)
    assert start.date() != (start + timedelta(minutes=sc.duration_min)).date()


def test_repeats_are_inside_the_merge_window() -> None:
    sc = load()
    by_key = {r.key: r for r in sc.reports}
    repeats = [r for r in sc.reports if r.repeat_of]
    assert len(repeats) == 15
    for r in repeats:
        first = by_key[r.repeat_of or ""]
        assert haversine_m(r.lat, r.lng, first.lat, first.lng) <= DEDUP_RADIUS_M
        assert 0 <= r.t - first.t <= DEDUP_WINDOW_MINUTES


def test_exactly_one_food_lot_is_too_late() -> None:
    assert [f.key for f in load().food if f.expect == "too_late"] == ["food_08"]


def test_outreach_vans_carry_enough_kit_for_every_report() -> None:
    sc = load()
    vans = [r for r in seed_records(sc, sc.start) if getattr(r, "volunteer_id", None)]
    kit = sum(v.kit.blankets for v in vans if v.vetted and v.vehicle.value == "van" and v.kit.blankets)
    assert kit >= len(sc.reports)
    assert all(v.on_shift for v in vans)


def test_roll_and_pick_are_deterministic() -> None:
    assert roll(42, "tsk_1", "vol_1") == roll(42, "tsk_1", "vol_1") != roll(43, "tsk_1", "vol_1")
    assert pick({"a": 0.5, "b": 0.5}, 0.1) == "a" and pick({"a": 0.5, "b": 0.5}, 0.9) == "b"


def test_every_report_has_a_street_photo_and_repeats_reuse_their_original() -> None:
    from garmahat_sim.scenario import PHOTO_DIR, PHOTOS

    reports = {r.key: r for r in load().reports}
    assert {r.photo for r in reports.values()} == set(PHOTOS)  # a small set: each photo is recorded once
    assert all((PHOTO_DIR / p).is_file() for p in PHOTOS)
    for r in reports.values():
        if r.repeat_of:
            assert r.photo == reports[r.repeat_of].photo


def test_different_people_never_share_a_photo_inside_the_merge_window() -> None:
    from garmahat_sim.scenario import metres

    for sc in (load(), generate(7)):
        originals = [r for r in sc.reports if r.repeat_of is None]
        for i, a in enumerate(originals):
            for b in originals[i + 1 :]:
                if a.photo == b.photo:
                    assert abs(a.t - b.t) > 45 or metres(a.lat, a.lng, b.lat, b.lng) > 150, (a.key, b.key)
