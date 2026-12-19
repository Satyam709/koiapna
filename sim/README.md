# sim: replay a cold night (OPS-3, Venkatesh)

Plays a fictional night through the API and checks the four invariants:
`double_claims=0 expired_food_delivered=0 ledger_balanced=True unresolved=0`.

**Scenario** (`scenario_cold_night.json`, seed 42): 40 citizen donations, 60 street reports (15 repeats
within 150 m / 45 min), 8 food lots (one too late to be safe), 12 needs, the 4 fixture collection points
and 6 fixture vans; 22:30 to 01:30 IST. Needs are derived from the donations (about 125% of each item
type and size) so every donated item can end `delivered`. `generate(seed, "mini")` is a 40-minute slice.

**Engine** (`replay.py`): each scenario minute, donations (check, create, scan-in), needs, food offers and
reports go in; every van's bot accepts (70%), declines (20%) or ignores (10%) its offers, declines when
it cannot take one (kit, FSSAI, vetting), retries once on a version conflict, then picks up and delivers;
the desk assigns escalated tasks. Scripted: two vans claim one task at once (exactly one wins), and a
shelter halves its need while the van is on the road.

## Run
```sh
make -C sim test     # lint, types, scenario tests, the mini night in memory (what CI runs)
make -C sim night    # the full 3-hour night in memory (slow)
```
In memory = core's real API handler, engine and LocalWorkflow on moto, with a virtual clock.

## On the demo stage
`POST /replay/start` (core API, public, demo stage only) starts `garmahat-core-replay-demo`, which
empties the stage's tables, seeds the fixtures, plays the night over HTTP with the seeded test logins
at `speed` (core's `TimeScale` must match: 20), and writes progress and invariants for
`GET /replay/{replay_id}`. Config comes from env, so moving stages is a config change:
`REPLAY_API_URL`, `REPLAY_CLIENT_ID`, `STAGE` (password from `/garmahat/<stage>/test-user-password`).
It refuses to run unless `STAGE=demo`. Never run it on dev: it resets the tables.

## Found while building it
- A multi-unit donation (one code, quantity 3) is never attached to a task that takes fewer units
  (`custody.best_fit` cannot split a code), so it stays `received` after its stock is delivered and
  counts as unresolved. The scenario uses one item per donation; core should split or allow partial codes.
