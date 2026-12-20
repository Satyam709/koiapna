# Data credits and checks

## Shelter data: DUSIB

The shelter names, codes, types and capacities in `dusib_snapshot_*.csv` and `seed/sites.json` come from the **Delhi Urban Shelter Improvement Board (DUSIB) public District wise Night Shelters List** ([delhishelterboard.in](https://www.delhishelterboard.in/)). That list has no occupancy figures, so none are shown.

- It is a **one-time snapshot** taken on the date in the file name. It is not live data.
- Garmahat is **not affiliated with DUSIB** and does not use its branding.
- **Every contact field was removed.** No phone numbers, emails or agency contact names are stored, and the team never contacts the listed numbers.
- The coordinates come from **DUSIB itself**: each shelter's page (`delhishelterboard.in/occupancy-report/ns-detail.php?nsid=<code>`) has a "Location of Night Shelter on Google Map" pin. Many pages have latitude and longitude swapped (lat = 77.x); we swap them back. Each pin was compared with the shelter's name and district (table below).

## Everything else is fictional

The orgs (`org_01`–`org_03`), their Darpan and FSSAI ids (`DEMO-…`), the vans (`vol_01`–`vol_06`), the collection points (`sit_cp_01`–`sit_cp_04`, placed at neighbourhood centres) and the needs (`ned_01`–`ned_10`) are made up for the demo. None of them names or represents a real NGO.

## How to take the snapshot (OPS-2 steps)

1. Open the occupancy report in a browser. It sits behind a browser check, so automated fetching fails.
2. Copy 15–20 permanent shelters into `dusib_snapshot_<date>.csv`, using the columns of `dusib_snapshot_TEMPLATE.csv`. Leave out every contact field. `snapshot_at_ist` is the report's date and time.
3. Record what each of the page's column headers means in the notes below, so the occupancy figures can be checked.
4. Set `PLACE_INDEX` (and the AWS keys) in `data/.env` (copy `data/.env.example`), then run `make -C data geocode`. Open each printed link and fill in `pin_checked_m`. Better: take the pin from the shelter's DUSIB page (`ns-detail.php?nsid=<code>`, see the pin table) and compare it with the name.
5. `make -C data build`, which uses the newest `dusib_snapshot_2*.csv`, then `make -C data test`. To load DynamoDB: `make -C data seed ENV=dev`, with the `TABLE_*` env vars set.
   - **Row order sets the stable ids** (row 1 = `sit_shelter_01`). Never reorder or delete rows once the seed is loaded; add new shelters at the end.
   - Bad values, duplicate codes, pins outside Delhi and missing coordinates always stop the build.
   - An unchecked pin stops it too, except with `ENV=dev`, which only warns.
6. Fill in the table below.

## Pin checks (each must be within 300 m)

Every pin is **DUSIB's own published location** for that shelter (its `ns-detail.php` page), so the distance is
0 m. Each was compared with the shelter's name and district and with our earlier Amazon Location geocode:
- 17 agreed with the name (for example Nizamuddin Basti at the dargah, Jama Masjid at Meena Bazaar). Lahori Gate's
  first geocode was the Red Fort gate, 2 km east of DUSIB's pin at the Khari Baoli end.
- 3 shelters were **replaced** (same row positions; nothing had been seeded yet), because they could not be
  checked: Shahzada Bagh (code 5, DUSIB's pin is 6.4 km away in another district), Phool Mandi Building, Mori Gate
  (code 22, DUSIB's pin is in West Delhi, and code 630 at the same building has the same wrong pin) and Geeta
  Colony Ground Floor (code 196, no pin on any of its four pages). Their places went to code 34 (L-Block Pratap
  Nagar), code 136 (Mori Gate Gole Chakar) and code 130 (Geeta Colony, Shamsan Ghat), all Active on DUSIB.

Checked from DUSIB's pages and maps on 20 Dec 2026, not on site.

| Site id | DUSIB code | Checked by | Distance (m) | How checked |
|---|---|---|---|---|
| sit_shelter_01 | 7 | Claude, for Venkatesh | 0 | DUSIB page pin; Khari Baoli end of Old Delhi; our first geocode was the Red Fort gate, 2 km east |
| sit_shelter_02 | 11 | Claude, for Venkatesh | 0 | DUSIB page pin |
| sit_shelter_03 | 10 | Claude, for Venkatesh | 0 | DUSIB page pin (lat/lng swapped on the page, fixed); at the dargah |
| sit_shelter_04 | 34 | Claude, for Venkatesh | 0 | DUSIB page pin (lat/lng swapped on the page, fixed); replaces code 5 |
| sit_shelter_05 | 28 | Claude, for Venkatesh | 0 | DUSIB page pin (lat/lng swapped on the page, fixed) |
| sit_shelter_06 | 18 | Claude, for Venkatesh | 0 | DUSIB page pin |
| sit_shelter_07 | 136 | Claude, for Venkatesh | 0 | DUSIB page pin; replaces code 22 |
| sit_shelter_08 | 36 | Claude, for Venkatesh | 0 | DUSIB page pin |
| sit_shelter_09 | 63 | Claude, for Venkatesh | 0 | DUSIB page pin (lat/lng swapped on the page, fixed) |
| sit_shelter_10 | 250 | Claude, for Venkatesh | 0 | DUSIB page pin |
| sit_shelter_11 | 84 | Claude, for Venkatesh | 0 | DUSIB page pin; at the gurudwara |
| sit_shelter_12 | 85 | Claude, for Venkatesh | 0 | DUSIB page pin; at the gurudwara |
| sit_shelter_13 | 88 | Claude, for Venkatesh | 0 | DUSIB page pin (lat/lng swapped on the page, fixed) |
| sit_shelter_14 | 99 | Claude, for Venkatesh | 0 | DUSIB page pin (lat/lng swapped on the page, fixed); Meena Bazaar, east of the mosque |
| sit_shelter_15 | 101 | Claude, for Venkatesh | 0 | DUSIB page pin (lat/lng swapped on the page, fixed); Meena Bazaar, east of the mosque |
| sit_shelter_16 | 8 | Claude, for Venkatesh | 0 | DUSIB page pin |
| sit_shelter_17 | 41 | Claude, for Venkatesh | 0 | DUSIB page pin (lat/lng swapped on the page, fixed) |
| sit_shelter_18 | 9 | Claude, for Venkatesh | 0 | DUSIB page pin (lat/lng swapped on the page, fixed) |
| sit_shelter_19 | 130 | Claude, for Venkatesh | 0 | DUSIB page pin; replaces code 196 |
| sit_shelter_20 | 91 | Claude, for Venkatesh | 0 | DUSIB page pin |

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
| Capacity | `capacity` | the shelter's capacity: **this is the number we load** |
| Revised Capacity | `revised_capacity` | 40% of Capacity for almost every shelter; kept for reference, not loaded (see below) |
| Distt. Name | `district` | kept for reference, not loaded |
| Type | `structure` | RCC BUILDING or PORTA CABIN; kept for reference, not loaded |
| Report Last Updated | `snapshot_at_ist` | 2026-12-20T03:50:08 IST |

Left out on purpose: Sl. No., Area, Division, Cluster and **Name of Agency** (operators are never named).

**Which capacity.** DUSIB does not define "Revised Capacity" anywhere we could find. Each shelter's own DUSIB page
(`ns-detail.php`) shows a single **"Capacity"** equal to the list's Capacity column (Lahori Gate: 350, not 140;
checked for codes 7, 50, 34, 136 and 130). So we load Capacity. Switch to `revised_capacity` only if DUSIB says it is the current limit.
