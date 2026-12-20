"""OPS-2: fill lat/lng in the DUSIB snapshot with an Amazon Location place index.

    PLACE_INDEX=garmahat-places python data/geocode.py data/dusib_snapshot_2026-12-17.csv

Only rows with an empty lat/lng are looked up; the CSV is rewritten in place. For each row it
prints an OpenStreetMap link: open it, compare with the shelter's real location, and write the
distance you measured in `pin_checked_m` (or fix lat/lng by hand). build_seed.py refuses pins
over 300 m or unchecked.
"""

from __future__ import annotations

import csv
import os
import sys
from pathlib import Path

import boto3

DELHI = [77.2090, 28.6139]  # lng, lat (Amazon Location order)


def main(path: Path) -> None:
    loc = boto3.client("location")
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fields, rows = list(reader.fieldnames or []), list(reader)
    for r in rows:
        if not r.get("lat") or not r.get("lng"):
            res = loc.search_place_index_for_text(
                IndexName=os.environ["PLACE_INDEX"],
                Text=f"{r['name']}, Delhi, India",
                BiasPosition=DELHI,
                FilterCountries=["IND"],
                MaxResults=1,
            )["Results"]
            if not res:
                print(f"NOT FOUND  {r['dusib_code']}  {r['name']}: set lat/lng by hand")
                continue
            lng, lat = res[0]["Place"]["Geometry"]["Point"]
            r["lat"], r["lng"] = f"{lat:.6f}", f"{lng:.6f}"
            r["pin_checked_m"] = ""  # a new pin always needs a fresh hand check
        print(
            f"CHECK  {r['dusib_code']}  {r['name']}  https://www.openstreetmap.org/?mlat={r['lat']}&mlon={r['lng']}#map=17/{r['lat']}/{r['lng']}"
        )
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(Path(sys.argv[1]))
