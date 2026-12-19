"""OPS-2: build data/seed/*.json from the DUSIB shelter snapshot plus fictional demo data.

    python data/build_seed.py data/dusib_snapshot_2026-12-17.csv --night 2026-12-19

The snapshot CSV needs: dusib_code, name, shelter_type, capacity, last_night_occupancy (blank when the
source has none, e.g. DUSIB's shelter list), snapshot_at_ist, lat, lng, pin_checked_m (distance in metres between our pin and the real
place, checked by hand on a map). Rows over 300 m, or not checked, stop the build unless
--allow-unchecked is given for a dev-only seed.

Everything except the shelters is FICTIONAL and comes straight from contracts/fixtures (orgs, collection
and outreach points, vans, stock), so the seed matches what core's tests run on. Only the fixture
shelters are replaced: by the real DUSIB rows, as sit_shelter_01... in snapshot order.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "contracts"))

from garmahat_contracts import fixtures
from garmahat_contracts.geo import geohash_encode
from garmahat_contracts.models import Need, NeedLine, Org, Site, StockLine, Volunteer
from pydantic import BaseModel

IST = timezone(timedelta(hours=5, minutes=30))
MAX_PIN_ERROR_M = 300
MIN_SHELTERS = 10  # the needs below reference sit_shelter_01..10
DELHI_BOX = (28.40, 76.83, 28.89, 77.35)  # min lat, min lng, max lat, max lng of NCT Delhi
_COLUMNS = ("dusib_code", "name", "shelter_type", "capacity", "last_night_occupancy", "snapshot_at_ist", "lat", "lng")


def _shelter_type(text: str) -> str:
    t = text.strip().lower()
    keys = (
        ("women", "women"),
        ("female", "women"),
        ("famil", "family"),
        ("men", "men"),
        ("male", "men"),
    )  # "famil": Families
    for key, value in keys:
        if key in t:
            return value
    return "general"


def shelters(snapshot: Path, allow_unchecked: bool) -> list[Site]:
    """Row order defines the stable ids (row 1 = sit_shelter_01): never reorder a snapshot once seeded."""
    # utf-8-sig: spreadsheet apps often save CSVs with a byte-order mark that would corrupt the first header.
    with snapshot.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        missing = set(_COLUMNS) - set(reader.fieldnames or [])
        if missing:
            sys.exit(f"{snapshot} is missing columns: {', '.join(sorted(missing))}")
        rows = list(reader)
    if len(rows) < MIN_SHELTERS:
        sys.exit(f"{snapshot} has {len(rows)} shelters; need at least {MIN_SHELTERS} (aim for 15-20)")
    errors: list[str] = []  # always fatal: a skipped row would shift every later stable id
    unchecked: list[str] = []  # fatal unless --allow-unchecked (dev seed only)
    sites: list[Site] = []
    seen_codes: set[str] = set()
    for i, r in enumerate(rows, start=1):
        code = (r["dusib_code"] or "").strip()
        where = f"row {i} {code or '(no code)'}"
        if not code or not (r["name"] or "").strip():
            errors.append(f"{where}: dusib_code and name are required")
            continue
        try:
            lat, lng = float(r["lat"]), float(r["lng"])
            snap = datetime.fromisoformat(r["snapshot_at_ist"].strip())
            # DUSIB's shelter list has capacity but no occupancy; the occupancy report has both. Blank = unknown.
            occupancy_raw = (r["last_night_occupancy"] or "").strip()
            occupancy = int(occupancy_raw) if occupancy_raw else None
            site = Site(
                site_id=f"sit_shelter_{i:02d}",
                org_id=None,  # run by real agencies under DUSIB contract: we never name them
                kind="shelter",
                name=r["name"].strip(),
                lat=lat,
                lng=lng,
                geohash=geohash_encode(lat, lng),
                address=None,
                opening_hours=None,
                shelter_type=_shelter_type(r["shelter_type"]),
                dusib_code=code,
                capacity=int(r["capacity"]),
                last_night_occupancy=occupancy,
                occupancy_snapshot_at=(snap if snap.tzinfo else snap.replace(tzinfo=IST)).astimezone(UTC)
                if occupancy is not None
                else None,
                data_source="dusib_snapshot",
            )
        except (ValueError, TypeError, AttributeError) as e:  # pydantic's ValidationError is a ValueError
            errors.append(f"{where}: bad value ({str(e).splitlines()[0]}); lat/lng come from data/geocode.py")
            continue
        if code in seen_codes:
            errors.append(f"{where}: duplicate dusib_code")
        seen_codes.add(code)
        if not (DELHI_BOX[0] <= lat <= DELHI_BOX[2] and DELHI_BOX[1] <= lng <= DELHI_BOX[3]):
            errors.append(f"{where}: pin {lat},{lng} is outside Delhi (geocoder picked another place?)")
        checked = (r.get("pin_checked_m") or "").strip()
        try:
            ok = bool(checked) and 0 <= float(checked) <= MAX_PIN_ERROR_M
        except ValueError:
            ok = False
        if not ok:
            unchecked.append(f"{where}: pin not checked by hand within {MAX_PIN_ERROR_M} m")
        sites.append(site)
    if errors or (unchecked and not allow_unchecked):
        sys.exit("Snapshot not ready:\n  " + "\n  ".join(errors + unchecked))
    for p in unchecked:
        print(f"WARNING (dev seed only): {p}", file=sys.stderr)
    return sites


# --- Fictional demo data: the shared fixtures ----------------------------------------------


def _fixture[M: BaseModel](name: str, model: type[M]) -> list[M]:
    return [model.model_validate(x) for x in fixtures.load_raw(name)]


def fictional() -> tuple[list[Org], list[Site], list[StockLine], list[Volunteer]]:
    """Orgs, non-shelter sites, their stock and the vans, exactly as in contracts/fixtures."""
    sites = [s for s in _fixture("sites.json", Site) if s.kind != "shelter"]
    return _fixture("orgs.json", Org), sites, _fixture("stock.json", StockLine), _fixture("volunteers.json", Volunteer)


# No outreach needs here: the contract ties each one to a street case (case_id), and cases come
# from reports at runtime, not from seed data.


def needs(shelter_sites: list[Site], night: date) -> list[Need]:
    def at(hh: int, mm: int = 0) -> datetime:
        return datetime.combine(night, time(hh, mm), IST).astimezone(UTC)

    by_id = {s.site_id: s for s in shelter_sites}
    out: list[Need] = []
    item_needs = [  # (shelter no., lines, urgency)
        (1, [("blanket", "adult", 40)], 3),
        (2, [("blanket", "adult", 25), ("cap_socks", "child", 10)], 2),
        (3, [("jacket", "child", 15)], 3),
        (4, [("blanket", "adult", 30)], 2),
        (5, [("sweater", "adult", 20)], 1),
        (6, [("blanket", "child", 10), ("jacket", "child", 8)], 2),
        (7, [("blanket", "adult", 20)], 3),
        (8, [("cap_socks", "child", 15)], 1),
    ]
    for n, lines, urgency in item_needs:
        s = by_id[f"sit_shelter_{n:02d}"]
        out.append(
            Need(
                need_id=f"ned_{len(out) + 1:02d}",
                org_id=None,  # real shelters' operators are never named
                type="items",
                site_id=s.site_id,
                case_id=None,
                lat=s.lat,
                lng=s.lng,
                items=[NeedLine(item_type=t, size=z, qty=q) for t, z, q in lines],
                meals=None,
                deadline=at(21),
                urgency=urgency,
                status="open",
                created_at=at(18),
                updated_at=at(18),
            )
        )
    for n, meals in ((9, 100), (10, 60)):
        s = by_id[f"sit_shelter_{n:02d}"]
        out.append(
            Need(
                need_id=f"ned_{len(out) + 1:02d}",
                org_id=None,
                type="meals",
                site_id=s.site_id,
                case_id=None,
                lat=s.lat,
                lng=s.lng,
                items=None,
                meals=meals,
                deadline=at(21, 30),
                urgency=2,
                status="open",
                created_at=at(18),
                updated_at=at(18),
            )
        )
    return out


def build(snapshot: Path, night: date, out_dir: Path, allow_unchecked: bool = False) -> dict[str, list[dict[str, Any]]]:
    shelter_sites = shelters(snapshot, allow_unchecked)
    orgs, other_sites, stock, vans = fictional()
    seed: dict[str, Sequence[BaseModel]] = {
        "orgs": orgs,
        "sites": shelter_sites + other_sites,
        "stock": stock,
        "volunteers": vans,
        "needs": needs(shelter_sites, night),
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    dumped: dict[str, list[dict[str, Any]]] = {}
    for name, models in seed.items():
        dumped[name] = [m.model_dump(mode="json") for m in models]
        (out_dir / f"{name}.json").write_text(
            json.dumps(dumped[name], indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    return dumped


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("snapshot", type=Path)
    ap.add_argument("--night", type=date.fromisoformat, default=datetime.now(IST).date())
    ap.add_argument("--out", type=Path, default=Path(__file__).parent / "seed")
    ap.add_argument("--allow-unchecked", action="store_true", help="dev seed only: allow pins not yet checked by hand")
    a = ap.parse_args()
    counts = {k: len(v) for k, v in build(a.snapshot, a.night, a.out, a.allow_unchecked).items()}
    print(f"wrote {a.out}: {counts}")
