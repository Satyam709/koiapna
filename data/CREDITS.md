# Data credits and checks

## Shelter data: DUSIB

The shelter names, codes, types, capacities and occupancy figures in `dusib_snapshot_*.csv` and `seed/sites.json` come from the **Delhi Urban Shelter Improvement Board (DUSIB) public night-shelter occupancy report** ([delhishelterboard.in/occupancy-report](https://www.delhishelterboard.in/occupancy-report/)).

- It is a **one-time snapshot** taken on the date in the file name. It is not live data.
- Garmahat is **not affiliated with DUSIB** and does not use its branding.
- **Every contact field was removed.** No phone numbers, emails or agency contact names are stored, and the team never contacts the listed numbers.
- The coordinates are ours. DUSIB publishes none, so we geocoded each shelter with Amazon Location (`geocode.py`) and checked every pin by hand (table below).

## Everything else is fictional

The orgs (`org_01`–`org_03`), their Darpan and FSSAI ids (`DEMO-…`), the vans (`vol_01`–`vol_06`), the collection points (`sit_cp_01`–`sit_cp_04`, placed at neighbourhood centres) and the needs (`ned_01`–`ned_12`) are made up for the demo. None of them names or represents a real NGO.

## How to take the snapshot (OPS-2 steps)

1. Open the occupancy report in a browser. It sits behind a browser check, so automated fetching fails.
2. Copy 15–20 permanent shelters into `dusib_snapshot_<date>.csv`, using the columns of `dusib_snapshot_TEMPLATE.csv`. Leave out every contact field. `snapshot_at_ist` is the report's date and time.
3. Record what each of the page's column headers means in the notes below, so the occupancy figures can be checked.
4. Set `PLACE_INDEX` (and the AWS keys) in `data/.env` (copy `data/.env.example`), then run `make -C data geocode`. Open each printed link and fill in `pin_checked_m`.
5. `make -C data build`, which uses the newest `dusib_snapshot_2*.csv`, then `make -C data test`. To load DynamoDB: `make -C data seed ENV=dev`, with the `TABLE_*` env vars set.
   - **Row order sets the stable ids** (row 1 = `sit_shelter_01`). Never reorder or delete rows once the seed is loaded; add new shelters at the end.
   - Bad values, duplicate codes, pins outside Delhi and missing coordinates always stop the build.
   - An unchecked pin stops it too, except with `ENV=dev`, which only warns.
6. Fill in the table below.

## Pin checks (each must be within 300 m)

| Site id | DUSIB code | Checked by | Distance (m) | How checked |
|---|---|---|---|---|
| | | | | |

## Snapshot column notes

(To fill: the page's header names and what each number means.)
