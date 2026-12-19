from __future__ import annotations

import csv
import json
import re
from datetime import date
from pathlib import Path

import pytest
from garmahat_contracts.models import Need, Org, Site, StockLine, Volunteer

import build_seed

DATA = Path(__file__).resolve().parents[1]
SAMPLE = Path(__file__).parent / "sample_snapshot.csv"
MODELS = {"orgs": Org, "sites": Site, "stock": StockLine, "volunteers": Volunteer, "needs": Need}

EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE = re.compile(
    r"(?<![\d.])(?:\+?91[\s-]?)?[6-9]\d{9}(?!\d)"  # Indian mobile
    r"|(?<![\d.])0?11[\s-]?\d{8}(?!\d)"  # Delhi landline
    r"|(?<![\d.])1800[\s-]?\d{3}[\s-]?\d{4}(?!\d)"  # toll-free
)


def test_shelters_are_credited_and_geohashed_like_the_fixtures(tmp_path: Path) -> None:
    sites = build_seed.build(SAMPLE, date(2026, 12, 19), tmp_path)["sites"]
    shelters = [s for s in sites if s["kind"] == "shelter"]
    assert {s["data_source"] for s in shelters} == {"dusib_snapshot"}
    assert {s["data_source"] for s in sites if s["kind"] != "shelter"} == {"fictional"}
    assert all(len(s["geohash"]) == 9 for s in sites)


def test_seed_validates_against_contracts(tmp_path: Path) -> None:
    build_seed.build(SAMPLE, date(2026, 12, 19), tmp_path)
    seed = {
        name: [MODELS[name].model_validate(r) for r in json.loads((tmp_path / f"{name}.json").read_text("utf-8"))]
        for name in MODELS
    }

    assert [o.org_id for o in seed["orgs"]] == ["org_01", "org_02", "org_03"]
    assert [v.volunteer_id for v in seed["volunteers"]] == [f"vol_{i:02d}" for i in range(1, 7)]
    site_ids = [s.site_id for s in seed["sites"]]
    assert site_ids == [f"sit_shelter_{i:02d}" for i in range(1, 11)] + [f"sit_cp_{i:02d}" for i in range(1, 5)] + [
        "sit_op_01"
    ]
    assert len(seed["needs"]) == 10  # 8 item + 2 meal needs at shelters; outreach needs come from cases
    assert {n.site_id for n in seed["needs"]} - {None} <= set(site_ids)
    for line in seed["stock"]:
        assert line.available + line.reserved + line.delivered == line.received
    # Food goes only to orgs with an FSSAI number.
    food_orgs = {o.org_id for o in seed["orgs"] if o.fssai_reg_no}
    assert food_orgs == {"org_03"}
    # 21:00 IST on the night is 15:30 UTC.
    assert seed["needs"][0].deadline.isoformat() == "2026-12-19T15:30:00+00:00"
    shelter = seed["sites"][1]
    assert (shelter.shelter_type, shelter.dusib_code, shelter.occupancy_snapshot_at.isoformat()) == (
        "women",
        "SAMPLE-02",
        "2026-12-17T16:30:00+00:00",
    )


def test_unchecked_or_far_pins_refused(tmp_path: Path) -> None:
    rows = list(csv.DictReader(SAMPLE.open(encoding="utf-8")))
    rows[0]["pin_checked_m"] = ""
    rows[1]["pin_checked_m"] = "450"
    bad = tmp_path / "bad.csv"
    with bad.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    with pytest.raises(SystemExit) as e:
        build_seed.build(bad, date(2026, 12, 19), tmp_path / "out")
    assert "SAMPLE-01" in str(e.value)
    assert "SAMPLE-02" in str(e.value)
    build_seed.build(bad, date(2026, 12, 19), tmp_path / "out", allow_unchecked=True)  # dev seed still possible


def test_too_few_shelters_refused(tmp_path: Path) -> None:
    short = tmp_path / "short.csv"
    short.write_text("".join(SAMPLE.read_text("utf-8").splitlines(keepends=True)[:5]), encoding="utf-8")
    with pytest.raises(SystemExit):
        build_seed.build(short, date(2026, 12, 19), tmp_path / "out")


@pytest.mark.parametrize(
    ("text", "expected"),
    [("Men", "men"), ("WOMEN", "women"), ("Family", "family"), ("Families", "family"), ("Pagoda tent", "general")],
)
def test_shelter_type(text: str, expected: str) -> None:
    assert build_seed._shelter_type(text) == expected


@pytest.mark.parametrize("bad", ["call 9000000001", "+919000000001", "011-20000000", "help@example.org"])
def test_scanner_catches_contacts(bad: str) -> None:
    assert EMAIL.search(bad) or PHONE.search(bad)


def test_no_phone_or_email_in_data() -> None:
    hits = []
    for p in DATA.rglob("*"):
        if (
            p.is_file()
            and p.suffix in {".csv", ".json", ".md", ".py"}
            and "__pycache__" not in p.parts
            and p.name != "test_seed.py"
        ):
            for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                if EMAIL.search(line) or PHONE.search(line):
                    hits.append(f"{p.relative_to(DATA)}:{n}")
    assert hits == []


def test_committed_seed_is_valid_if_present() -> None:
    seed_dir = DATA / "seed"
    for name, model in MODELS.items():
        f = seed_dir / f"{name}.json"
        if f.exists():
            for row in json.loads(f.read_text("utf-8")):
                model.model_validate(row)


def _write(tmp_path: Path, rows: list[dict[str, str]], name: str = "s.csv", bom: bool = False) -> Path:
    p = tmp_path / name
    with p.open("w", newline="", encoding="utf-8-sig" if bom else "utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return p


def _sample_rows() -> list[dict[str, str]]:
    return list(csv.DictReader(SAMPLE.open(encoding="utf-8")))


def test_spreadsheet_bom_is_tolerated(tmp_path: Path) -> None:
    dumped = build_seed.build(_write(tmp_path, _sample_rows(), bom=True), date(2026, 12, 19), tmp_path / "out")
    assert dumped["sites"][0]["dusib_code"] == "SAMPLE-01"


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"capacity": "about 100"}, "bad value"),
        ({"lat": ""}, "bad value"),
        ({"snapshot_at_ist": "17/12/2026"}, "bad value"),
        ({"lat": "19.0760", "lng": "72.8777"}, "outside Delhi"),
        ({"dusib_code": "SAMPLE-01"}, "duplicate dusib_code"),
        ({"name": "  "}, "required"),
    ],
)
def test_bad_rows_are_fatal_even_for_dev_seed(tmp_path: Path, change: dict[str, str], message: str) -> None:
    rows = _sample_rows()
    rows[2].update(change)
    with pytest.raises(SystemExit) as e:
        build_seed.build(_write(tmp_path, rows), date(2026, 12, 19), tmp_path / "out", allow_unchecked=True)
    assert message in str(e.value)
    assert "row 3" in str(e.value)


def test_missing_column_named(tmp_path: Path) -> None:
    rows = [{k: v for k, v in r.items() if k != "capacity"} for r in _sample_rows()]
    with pytest.raises(SystemExit) as e:
        build_seed.build(_write(tmp_path, rows), date(2026, 12, 19), tmp_path / "out")
    assert "capacity" in str(e.value)


def test_overfull_shelter_allowed(tmp_path: Path) -> None:
    rows = _sample_rows()
    rows[0].update(capacity="0", last_night_occupancy="210")  # like the AIIMS subway in the research
    dumped = build_seed.build(_write(tmp_path, rows), date(2026, 12, 19), tmp_path / "out")
    assert dumped["sites"][0]["last_night_occupancy"] == 210


def test_blank_occupancy_is_unknown_not_zero(tmp_path: Path) -> None:
    """DUSIB's night-shelter list has capacity but no occupancy: the site carries None, not a made-up number."""
    rows = _sample_rows()
    rows[0].update(last_night_occupancy="")
    dumped = build_seed.build(_write(tmp_path, rows), date(2026, 12, 19), tmp_path / "out")
    site = dumped["sites"][0]
    assert site["last_night_occupancy"] is None and site["occupancy_snapshot_at"] is None
    assert dumped["sites"][1]["last_night_occupancy"] == 12  # rows with a number keep it
