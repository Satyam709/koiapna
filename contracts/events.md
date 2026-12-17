# Events, live map and metrics

Source of truth: `garmahat_contracts/events.py`. This file explains it.

## The event

Every state change in core writes **one row** to the `Events` table and publishes **the same object** to AppSync (`publishMapEvent`). The custody timeline, the console map, the metrics, the replay invariants and the morning report all read these events.

```json
{
  "event_id": "evt_01JF...",          // ULID: sorts by time
  "entity_id": "tsk_01",              // what the event is about
  "entity_type": "task",              // item | need | task | case | food_lot | stock | volunteer | system
  "ts": "2026-12-17T17:31:00Z",       // UTC
  "type": "TASK_CLAIMED",
  "payload": { "task": { ...full Task after the change... }, "volunteer_id": "vol_02" }
}
```

**Payload rule:** an event about an entity carries the **full snapshot** of that entity after the change, plus a few extras. The console upserts the snapshot by id; it never has to merge partial updates. `Event` rejects a payload that doesn't match its type (`EVENT_SCHEMA`).

`entity_id` is the item code (`GM-7K3P`), or `ned_*`, `tsk_*`, `cas_*`, `ofr_*`, `vol_*`, or `<site_id>#<item_type>#<size>` for stock (`stock_entity_id()`), or `system`.

### Events table (DynamoDB)

| Key | Value |
|---|---|
| PK `entity_id` | as above |
| SK `sk` | `<ts>#<event_id>` (ISO ts, so a query returns the entity's history in order) |
| GSI `by_night` | PK `night_of` (`YYYY-MM-DD`, see `rules.night_of`), SK `sk`: the whole night in order, for metrics and replay |
| attributes | `event_id, entity_type, type, ts, payload` (payload as a map) |

## Types and payloads

| Type | entity_type | Payload | Notes |
|---|---|---|---|
| `ITEM_CHECKED` | item | `ItemCheckedPayload {check_id, item_type, facts, decision}` | `entity_id` = `check_id` (no item code yet) |
| `ITEM_CREATED` | item | `ItemPayload {item, site_id?, site_name?, task_id?, volunteer_id?}` | timeline starts here |
| `ITEM_RECEIVED`, `ITEM_BUNDLED`, `ITEM_PICKED`, `ITEM_DELIVERED`, `ITEM_REJECTED` | item | `ItemPayload` | the custody chain; `site_name` is the text shown to the donor |
| `STOCK_CHANGED` | stock | `StockPayload {stock, op: receive\|reserve\|release\|consume\|adjust, qty, task_id?}` | `stock` is the line **after** the op |
| `NEED_CREATED`, `NEED_CHANGED` | need | `NeedPayload {need, previous?}` | `previous` lets the console show "30 → 10" |
| `TASK_OFFERED` | task | `TaskPayload {task, volunteer_id, eta_minutes}` | `volunteer_id` = candidate asked |
| `TASK_CLAIMED`, `TASK_ASSIGNED` | task | `TaskPayload {task, volunteer_id}` | assigned = coordinator override |
| `TASK_DECLINED`, `TASK_TIMEOUT`, `TASK_RELEASED` | task | `TaskPayload {task, volunteer_id}` | |
| `TASK_ESCALATED`, `TASK_EXPIRED`, `TASK_CANCELLED` | task | `TaskPayload {task, reason}` | |
| `TASK_PICKED` | task | `TaskPayload {task, volunteer_id}` | |
| `TASK_DELIVERED` | task | `TaskPayload {task, volunteer_id, delivered_qty, outcome?, item_type?}` | `outcome` for outreach |
| `TASK_RECEIPT_CONFIRMED` | task | `TaskPayload {task, receipt}` | |
| `TASK_REROUTED` | task | `TaskPayload {task, reroute: Reroute}` | hard part 2 |
| `FOOD_OFFERED`, `FOOD_MATCHED`, `FOOD_DELIVERED`, `FOOD_REJECTED` | food_lot | `FoodPayload {food_lot, reason?}` | |
| `FOOD_EXPIRED` | food_lot | `FoodPayload {food_lot, reason, portions}` | `portions` = undelivered portions |
| `CASE_CREATED`, `CASE_HANDED_TO_DUSIB`, `CASE_OUTREACH_DISPATCHED`, `CASE_FOLLOWUP`, `CASE_CLOSED` | case | `CasePayload {case}` | |
| `CASE_POSSIBLE_DUPLICATE`, `CASE_MERGED` | case | `CasePayload {case, other_case_id, similarity?}` | |
| `VOLUNTEER_UPDATED` | volunteer | `VolunteerPayload {volunteer}` | position, shift, kit |
| `COLD_NIGHT_ON`, `COLD_NIGHT_OFF` | system | `ColdNightPayload {forecast_min_c, threshold_c}` | |
| `REPLAY_STARTED`, `REPLAY_FINISHED` | system | `ReplayPayload {replay_id, status, invariants?}` | |

`fixtures/events_night.json` is a small, valid night of events (a blanket from donation to delivery, a food lot, a street report with outreach, a possible duplicate, an expired lot).

## AppSync

`appsync/schema.graphql`: mutation `publishMapEvent(eventId, type, entityId, entityType, ts, payload: AWSJSON)` (IAM, called by core's `notify.publish_map_event(evt)`), subscription `onMapEvent(type: String)` (Cognito, or API key for the public replay page). Fields are camelCase in GraphQL only; `payload` is the JSON string of the snake_case payload above.

The console loads `GET /map/state` once, then applies events in `ts` order (ties by `event_id`). On reconnect it reloads `/map/state`.

## Night metrics (`NightMetrics`, `GET /metrics/night`)

"The night of D" = 18:00 IST on D to 08:00 IST on D+1 (`rules.night_window`). Every metric is computed only from events in that window.

| Metric | Definition |
|---|---|
| `blankets_delivered` | Σ `delivered_qty` of `TASK_DELIVERED` where `task.kind ∈ {items, pickup_batch}` and `task.item_type == blanket`, **plus** 1 per outreach `TASK_DELIVERED` with `outcome == declined_helped` (one kit blanket) |
| `meals_rescued` | Σ `delivered_qty` of `TASK_DELIVERED` where `task.kind == meals` and `ts ≤ task.safe_until` (surplus food only; van-kit meals are not counted) |
| `meals_expired` | Σ `portions` of `FOOD_EXPIRED` |
| `median_minutes_to_help` | Median over cases with a `CASE_CREATED` in the window and not merged, of minutes from `case.reported_at` to the first outreach `TASK_DELIVERED` with that `case_id`. Cases never helped are excluded. `null` if there are none |
| `duplicate_pct` | `100 × count(CASE_MERGED) / count(CASE_CREATED)`, rounded to 1 decimal; 0 if no cases |
| `reroutes` | `count(TASK_REROUTED)` |
| `declined_helped` | count of outreach `TASK_DELIVERED` with `outcome == declined_helped` |
| `double_claims` | Number of times a `TASK_CLAIMED` or `TASK_ASSIGNED` arrives for a task that is already claimed (no `TASK_RELEASED`, `TASK_TIMEOUT` or `TASK_CANCELLED` in between). **Must be 0** |
| `expired_food_delivered` | count of meals `TASK_DELIVERED` with `ts > task.safe_until`. **Must be 0** |
| `ledger_balanced` | For the last `STOCK_CHANGED` of each stock line: `available + reserved + delivered == received`, none negative |

Replay `Invariants` add `unresolved`: items not `delivered`/`rejected`, cases not `closed`/`merged`, tasks not `delivered`/`expired`/`cancelled` at the end of the run. **Must be 0.**

## CloudWatch (namespace `Garmahat`, dimension `Stage`)

Core and CORE-8 emit with Embedded Metric Format; OPS-5 builds the `garmahat-night` dashboard and alarms from these names (`events.METRIC_NAMES`):

| Metric | Unit | Emitted when |
|---|---|---|
| `BlanketsDelivered` | Count | items `TASK_DELIVERED` (value = blankets), outreach `declined_helped` (1) |
| `MealsRescued` | Count | meals `TASK_DELIVERED` before safe-until |
| `MealsExpired` | Count | `FOOD_EXPIRED` (value = portions) |
| `MinutesToHelp` | None | first outreach delivery for a case (value = minutes); dashboard shows p50 |
| `DuplicateReports` | Count | `CASE_MERGED` |
| `Reroutes` | Count | `TASK_REROUTED` |
| `DeclinedHelped` | Count | outreach delivery with `declined_helped` |
| `DoubleClaims` | Count | a second claim slips through (alarm on > 0) |
| `ExpiredFoodDelivered` | Count | meals delivered after safe-until (alarm on > 0) |
| `LedgerImbalance` | Count | a stock line fails the balance check (alarm on > 0) |
| `TasksEscalated` | Count | `TASK_ESCALATED` |
