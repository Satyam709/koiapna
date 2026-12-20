# Data credits and checks

## Shelter data: DUSIB

The shelter names, codes, types and capacities in `dusib_snapshot_*.csv` and `seed/sites.json` come from the **Delhi Urban Shelter Improvement Board (DUSIB) public District wise Night Shelters List** ([delhishelterboard.in](https://www.delhishelterboard.in/)). That list has no occupancy figures, so none are shown.

- It is a **one-time snapshot** taken on the date in the file name. It is not live data.
- Garmahat is **not affiliated with DUSIB** and does not use its branding.
- **Every contact field was removed.** No phone numbers, emails or agency contact names are stored, and the team never contacts the listed numbers.
- The coordinates are ours. DUSIB publishes none, so we geocoded each shelter with Amazon Location (`geocode.py`). Each pin still has to be checked by hand before a demo build (table below).

## Everything else is fictional

The orgs (`org_01`–`org_03`), their Darpan and FSSAI ids (`DEMO-…`), the vans (`vol_01`–`vol_06`), the collection points (`sit_cp_01`–`sit_cp_04`, placed at neighbourhood centres) and the needs (`ned_01`–`ned_10`) are made up for the demo. None of them names or represents a real NGO.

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

**Not checked by hand yet**, so only the `ENV=dev` build accepts them. Pins came from `geocode.py`; eight were
re-queried with a landmark name after the first result was clearly in the wrong place (Kalkaji, Kilokari, Bangla
Sahib, Nizamuddin, Geeta Colony, Safdarjung, Raja Garden). Hanuman Mandir Yamuna Bazar (code 26) kept matching a
different Hanuman Mandir, so it was replaced by code 18 (Regharpura). Before a demo or prod build, open each pin,
write the distance in `pin_checked_m`, and fill in this table.

| Site id | DUSIB code | Checked by | Distance (m) | How checked |
|---|---|---|---|---|
| sit_shelter_01 | 7 | not yet | | geocoded (Amazon Location); geocoder's 'Lahori Gate, Chandni Chowk' (Red Fort end); the shelter may be at the Khari Baoli end, ~1.5 km west: check |
| sit_shelter_02 | 11 | not yet | | geocoded (Amazon Location) |
| sit_shelter_03 | 10 | not yet | | geocoded (Amazon Location) |
| sit_shelter_04 | 5 | not yet | | geocoded (Amazon Location) |
| sit_shelter_05 | 28 | not yet | | geocoded (Amazon Location) |
| sit_shelter_06 | 18 | not yet | | geocoded (Amazon Location) |
| sit_shelter_07 | 22 | not yet | | geocoded (Amazon Location) |
| sit_shelter_08 | 36 | not yet | | geocoded (Amazon Location) |
| sit_shelter_09 | 63 | not yet | | geocoded (Amazon Location) |
| sit_shelter_10 | 250 | not yet | | geocoded (Amazon Location) |
| sit_shelter_11 | 84 | not yet | | geocoded (Amazon Location) |
| sit_shelter_12 | 85 | not yet | | geocoded (Amazon Location) |
| sit_shelter_13 | 88 | not yet | | geocoded (Amazon Location) |
| sit_shelter_14 | 99 | not yet | | geocoded (Amazon Location); Jama Masjid area pin, ~400 m from the mosque: check |
| sit_shelter_15 | 101 | not yet | | geocoded (Amazon Location); same pin as 99: check |
| sit_shelter_16 | 8 | not yet | | geocoded (Amazon Location) |
| sit_shelter_17 | 41 | not yet | | geocoded (Amazon Location) |
| sit_shelter_18 | 9 | not yet | | geocoded (Amazon Location) |
| sit_shelter_19 | 196 | not yet | | geocoded (Amazon Location) |
| sit_shelter_20 | 91 | not yet | | geocoded (Amazon Location) |

## Snapshot column notes

`dusib_snapshot_2026-12-20.csv` is from DUSIB's **District wise Night Shelters List** ("Report Last Updated on
Sun, 20 Dec, 2026 at 03:50:08 am"), not the occupancy report, so it has **no occupancy**: `last_night_occupancy`
is blank and the sites carry `null` (the console shows "—"). 20 permanent shelters (RCC building or porta cabin)
with purpose General, Women or Families; children's, de-addiction, recovery and disability shelters left out.

| Page header | Our column | Meaning |
|---|---|---|
| NS Code | `dusib_code` | DUSIB's shelter code |
| Night Shelter Name | `name` | as published (trailing full stops dropped) |
| Purpose | `shelter_type` | General / Women / Families → `general` / `women` / `family` |
| Capacity | `capacity` | sanctioned capacity |
| Revised Capacity | `revised_capacity` | DUSIB's revised figure; kept for reference, not loaded |
| Distt. Name | `district` | kept for reference, not loaded |
| Type | `structure` | RCC BUILDING or PORTA CABIN; kept for reference, not loaded |
| Report Last Updated | `snapshot_at_ist` | 2026-12-20T03:50:08 IST |

Left out on purpose: Sl. No., Area, Division, Cluster and **Name of Agency** (operators are never named).
