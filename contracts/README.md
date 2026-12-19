# contracts/: the only shared surface

Everything the four of us share lives here. Nobody imports anyone else's code except `garmahat_contracts`. Changing anything in this folder needs a PR approved by every affected owner (team plan §0, rule 1).

| File | What it is | Edit? |
|---|---|---|
| `garmahat_contracts/models.py` | Domain records: `Org, Site, StockLine, Need, Item, FoodLot, Case, Task, Volunteer, Reroute, NightMetrics, Invariants`, and the AI fact/decision models | **Source of truth** |
| `garmahat_contracts/api.py` | REST bodies that aren't records (`CreateItemRequest`, `TaskActionRequest`, `MapState`, ...) | Source of truth |
| `garmahat_contracts/ai.py` | AI Lambda inputs/outputs, Lambda names, `ai_cache_key()` | Source of truth |
| `garmahat_contracts/events.py` | `Event`, `EventType`, payload per type, CloudWatch metric names | Source of truth |
| `garmahat_contracts/errors.py` | `ErrorCode`, HTTP status per code, error bodies | Source of truth |
| `garmahat_contracts/rules.py` | Spec numbers (180 s, 3 candidates, 150 m / 45 min, 30 min, 7 °C...), task and item state machines, night window | Source of truth |
| `garmahat_contracts/enums.py`, `common.py`, `ids.py`, `geo.py` | Enums, id/time types, id + `GM-XXXX` generation, geohash + haversine | Source of truth |
| `fixtures/*.json` | 93 canonical examples; `fixtures.py` maps each file to its model | Yes, each owner for their outputs |
| `fixtures/media/` | Synthetic upload files (`blanket.jpg`, `blank.jpg`, `not_an_image.txt`) | Yes |
| `openapi.yaml` | REST API, OpenAPI 3.1, **generated** with fixtures as examples | **No**: `make -C contracts gen` |
| `ts/api.d.ts`, `ts/constants.ts` | TS types (openapi-typescript) and constants/state machines | **No**: generated |
| `events.md` | Event payloads, Events table keys, metric definitions | Yes (prose) |
| `appsync/schema.graphql` | `publishMapEvent` / `onMapEvent` | Yes, with Jayant + Satyam |

## Use it

```bash
make venv                       # repo root: .venv with garmahat_contracts installed (editable)
make -C contracts test          # 230 tests: every fixture validates, rules, ids, geo, generator freshness
make -C contracts ci            # + ruff, mypy --strict, OpenAPI lint, TS freshness and tsc
make -C contracts gen           # after changing a model or an operation
make mock                       # Prism on http://localhost:4010 serving the fixtures
```

**Python (core, AI, sim, data):** depend on the package (`pip install -e contracts` or `garmahat-contracts @ file:../../contracts` in your `pyproject.toml`).

```python
from garmahat_contracts.models import Task, Need
from garmahat_contracts.ai import TriageRequest, TriageResponse, LAMBDA_NAMES, ai_cache_key
from garmahat_contracts.events import Event, EventType, TaskPayload
from garmahat_contracts.errors import ErrorCode, error
from garmahat_contracts import fixtures, rules, ids

task = fixtures.load("task_offered.json", Task)          # FakeAiClient / tests
resp = TriageResponse.model_validate(lambda_result)        # validate at every boundary
status, body = error(ErrorCode.TOO_LATE, "…", safe_until=…)  # API errors
```

**TypeScript (web):** `import type { components, paths, operations } from "../../contracts/ts/api"` and `import { TASK_ACTIONS, CLAIM_WAIT_SECONDS } from "../../contracts/ts/constants"`. MSW handlers can import fixture JSON directly (`import task from "../../contracts/fixtures/task_offered.json"`).

**Prism:** every operation serves its first fixture example. Pick another with headers: `Prefer: example=item_check_reject`, or an error with `Prefer: code=409, example=error_conflict_already_claimed`. An invalid request gets 422 `VALIDATION_ERROR`. Multipart works (`curl -F image=@contracts/fixtures/media/blanket.jpg localhost:4010/items/check`).

## Conventions (frozen)

- **JSON is snake_case**, exactly the Python field names. Unknown fields are rejected (`extra="forbid"`).
- **Times** are UTC ISO-8601 with `Z`. Naive datetimes are rejected. The UI shows IST. "The night of D" is 18:00 IST on D to 08:00 IST on D+1 (`rules.night_window`, `rules.night_of`).
- **Ids** are `<prefix>_<ULID>` from `ids.new_id(prefix)`: `org_ sit_ ned_ ofr_ tsk_ cas_ vol_ chk_ drf_ dnr_ bnd_ evt_ rpl_`. Seed/fixture ids are readable and stable and match the same pattern: `org_01..03`, `sit_shelter_01..20`, `sit_cp_01..04`, `sit_op_NN` (outreach points), `vol_01..06`. Items use `GM-XXXX` (`ids.new_item_code()`, no 0/O/1/I/L/U; insert with a uniqueness condition and retry).
- **Errors** are always `{"error": {"code", "message", "details"?}}`. Status per code is in `errors.ERROR_STATUS`: validation 422, auth 401/403, missing 404, conflicts 409, too large 413, wrong type 415, business rules 422, throttled 429, internal 500. A **409 on a task action** adds `current` (the stored task).
- **Idempotency:** every POST takes `Idempotency-Key` (8–128 chars). Same key + same body → the stored response with `Idempotent-Replayed: true`; same key + different body → 422 `IDEMPOTENCY_KEY_REUSED`. Keys live 24 h, scoped by method + path.
- **Optimistic concurrency:** tasks carry `version`; every task action sends the version the client saw. Allowed moves are `rules.TASK_ACTION_EFFECT` (TS: `TASK_ACTIONS`).
- **Auth:** Cognito JWT (`Authorization: Bearer`). Public (no token): health, media, item check/create/track, needs summary, sites, food offers, reports + follow-up + DUSIB hand-off, metrics, replay. Each operation's `x-roles` lists the groups allowed.
- **Uploads:** multipart, ≤ **4 MB** (`rules.MAX_UPLOAD_BYTES`), JPEG/PNG/WebP or webm/ogg/mp4/mpeg/wav audio. The web app compresses photos to ≤ 2 MB.
- **Images and audio** move between services as **S3 keys**, never bytes. Key prefix names the bucket role: `raw/...` (raw bucket, deleted after 1 day, never leaves the backend) and `media/...` (blurred photos, TTS audio). Show media with `GET /media?key=media/...` (302 to a 5-minute signed URL; usable as `<img src>`).
- **Privacy in the shapes:** `Case` has only `blurred_image_key`; `Stop.address` is null except for the assigned volunteer; `NotifyTarget` (donor phone/email) is write-only; volunteers have a `phone_alias`, never a number.
- **AI returns facts only** (`ItemFacts`, `TriageFacts`); decisions come from rules in code (`ItemDecision`, `TriageResult`, with `reasons`). An AI failure is never an error: `needs_review`.

## The REST API (41 operations)

| Area | Operations |
|---|---|
| system | `GET /health` · `GET /me` · `POST /uploads/proof` (blurred) · `GET /media?key=` (302) |
| Give warmth | `POST /items/check` (multipart → `check_id, facts, decision`) · `POST /items` (`check_id` + hand-off → `Item` with `GM-` code) · `GET /items/{code}` (item + custody timeline) · `POST /items/{code}/scan` |
| needs | `GET /needs/summary?lat&lng&radius_km` · `GET /needs` · `POST /needs` · `GET /needs/{id}` · `PATCH /needs/{id}` |
| sites | `GET /sites?kind` · `GET /sites/{id}` · `GET /stock?site_id` |
| food | `POST /food-offers` (→ `FoodLot` with `safe_until`, or 422 `TOO_LATE`) · `POST /food-offers/voice` (→ `FoodLotDraft`) · `GET /food-offers/{id}` · `GET /food-offers/{id}/fssai-record` (CSV) |
| street reports | `POST /reports` (multipart, photo optional → `case` + `dusib` + `child_escalation`) · `POST /reports/{id}/followup` · `POST /reports/{id}/dusib-handoff` · `GET /cases` · `GET /cases/{id}` · `POST /cases/{id}/review` |
| tasks | `GET /tasks?volunteer_id&status` · `GET /tasks/{id}` · `POST /tasks/{id}/claim\|decline\|pickup\|deliver\|release` (volunteer) · `.../assign\|cancel` (coordinator) · `.../receipt` (org) |
| volunteers | `GET /volunteers` · `PATCH /volunteers/{id}` (position, shift) |
| console | `GET /map/state` · `GET /metrics/night?night_of` |
| replay | `POST /replay/start` (202, demo stage only) · `GET /replay/{id}` |

Full schemas, examples and error cases: `openapi.yaml` (open it in any OpenAPI viewer, or run `make mock`).

## AI Lambdas (sync invoke, JSON in/out; deployed name `<base>-<stage>`)

| Lambda | Owner | In → out |
|---|---|---|
| `garmahat-ai-item-check` | Aditya | `ItemCheckRequest {image_key}` → `ItemCheckResult {facts?, decision}` |
| `garmahat-ai-triage` | Aditya | `TriageRequest {image_key, lat, lng, at, temp_c, wind_kmh}` → `TriageResponse {blurred_key?, faces_blurred, triage}` |
| `garmahat-ai-blur` | Aditya | `BlurRequest {image_key}` → `BlurResponse {blurred_key, faces_blurred}` (delivery proof photos) |
| `garmahat-ai-dedup` | Venkatesh | `DedupRequest {case_id, blurred_key?, lat, lng, at}` → `DedupResponse {match_case_id?, similarity, verdict}` |
| `garmahat-ai-voice-food` | Venkatesh | `VoiceFoodRequest {audio_key}` → `FoodLotDraft` |
| `garmahat-ai-tts` | Venkatesh | `TtsRequest {text_hi}` → `TtsResponse {audio_key}` |
| `garmahat-ai-report` | Venkatesh | `ReportRequest {metrics}` → `ReportText {text_en, text_hi, used_template}` |

Replay cache keys are `ai_cache_key(kind, request)` = `<kind>/<sha256 of canonical JSON>`. Everyone computes keys with that one function, and follows three rules ([#13](https://github.com/Satyam709/garmahat/issues/13)):

1. **Key = only what the AI is given** (a photo's key or hash). Never case ids, times, weather or positions: they change on every run, so the key would never hit.
2. **Saved answer = only what the AI produced** (facts, a vector, a transcript). Scores, matches and cooking times are worked out fresh, or they go stale.
3. **`AI_MODE=cache` never calls a live AI service.** A miss gives the same fallback as an AI outage.

How to record and replay: [`services/ai/README.md`](../services/ai/README.md#replay-cache-ai_mode).

## Storage (infra/shared.yaml) and environment

Tables are `garmahat-<stage>-<name>`, on-demand. Store each record as `Model.model_dump(mode="json")` (floats as `Decimal`) plus the derived key attributes below. **Omit null attributes** (a GSI key can't be NULL).

| Table | Key | GSIs (PK / SK) | Derived attributes | Stream |
|---|---|---|---|---|
| orgs | `org_id` | | | |
| sites | `site_id` | `by_kind_geohash` (kind / geohash) | | |
| stock | `site_id` / `line` | | `line = "<item_type>#<size>"` | yes |
| needs | `need_id` | `by_status` (status / updated_at), `by_site` (site_id / updated_at) | | yes (re-planner) |
| item-checks | `check_id` | | `image_key`, `ttl` (24 h) | |
| items | `item_code` | `by_holder` (holder_site_id / updated_at) | | |
| food-lots | `offer_id` | `by_status` (status / safe_until) | | |
| cases | `case_id` | `by_gh7` (gh7 / reported_at), `by_status` (status / reported_at) | `gh7 = geohash[:7]` | |
| tasks | `task_id` | `by_volunteer`, `by_offered_to` (… / updated_at), `by_status` (status / deadline) | | yes |
| volunteers | `volunteer_id` | `by_org` (org_id) | | |
| events | `entity_id` / `sk` | `by_night` (night_of / sk) | `sk = "<ts>#<event_id>"`, `night_of` | |
| idempotency | `id` | | `id = "<METHOD> <path>#<key>"`, `ttl` | |
| replays | `replay_id` | | `ttl` | |

Buckets: `garmahat-<stage>-{raw,media,cache}-<account>` (raw expires after 1 day). Stack exports are `garmahat-<stage>-<Output>` (e.g. `garmahat-dev-TasksTable`, `garmahat-dev-MapEventsGraphQLUrl`); see `infra/shared.yaml` Outputs.

Lambda environment variable names (use these, never hard-code names): `STAGE`, `TABLE_ORGS`, `TABLE_SITES`, `TABLE_STOCK`, `TABLE_NEEDS`, `TABLE_ITEM_CHECKS`, `TABLE_ITEMS`, `TABLE_FOOD_LOTS`, `TABLE_CASES`, `TABLE_TASKS`, `TABLE_VOLUNTEERS`, `TABLE_EVENTS`, `TABLE_IDEMPOTENCY`, `TABLE_REPLAYS`, `RAW_BUCKET`, `MEDIA_BUCKET`, `CACHE_BUCKET`, `MAP_EVENTS_URL`, `LOCATION_ROUTE_CALCULATOR`, `LOCATION_PLACE_INDEX`, `SMS_ALLOW_LIST_PARAM`, `AI_MODE` (`live`|`record`|`cache`).

## Changes from the team plan §2 (please review before approving)

The plan's names and numbers are kept. These are the gaps the plan left open and how they were filled:

1. **`POST /items` takes a `check_id`, not `{facts, decision}`.** `POST /items/check` stores its result server-side for 24 h and returns `check_id`. Otherwise any client could post `decision: accept` for a torn blanket.
2. **Upload limit is 4 MB, not 6 MB.** API Gateway hands Lambda the body base64-encoded inside a 6 MB payload limit, so a raw file above ~4.4 MB never reaches our code. The web app compresses to ≤ 2 MB anyway.
3. **Validation errors are 422 `VALIDATION_ERROR`** (the plan didn't say). This matches what Prism returns for an invalid request.
4. **409 on a task action** is `{"error": {...}, "current": Task}`: the plan's `current`, inside the standard error shape. Codes distinguish `ALREADY_CLAIMED` (show "Already claimed by Van 2" from `current.volunteer_name`), `VERSION_CONFLICT`, `INVALID_TRANSITION`, `KIT_EMPTY`.
5. **Any eligible volunteer may claim an `offered` task**, not only the candidate the workflow is asking (`offered_to`). That's what makes the "two volunteers, same bundle" demo real; the conditional write still guarantees one winner.
6. **Endpoints added** because a screen or flow in the plans needs them: `/health`, `/me`, `/uploads/proof`, `/media`, `GET /needs` and `/needs/{id}` (org edit screen), `/sites/{id}`, `/stock`, `GET /food-offers/{id}` (donor's "fed ~58 people"), `/fssai-record`, `/reports/{id}/dusib-handoff` (records the tap), `/cases*` (coordinator queue and duplicate review), `GET /tasks/{id}`, `release`/`assign`/`cancel`/`receipt` task actions (release = plan's `claimed→offered`; assign = the console override; receipt = caretaker confirms), `/volunteers` (assign control, van positions).
7. **One extra AI Lambda, `garmahat-ai-blur`** (Aditya): delivery proof photos must be blurred too (spec 5.1 step 5). It reuses `blur_faces`. `TriageResponse` gains `faces_blurred`; `garmahat-ai-report` takes `{metrics}` and returns `used_template`.
8. **Events** gain `event_id` (ULID, for ordering and de-duplication) and `entity_type`; each type has a typed payload carrying the full entity snapshot (see `events.md`). New types: `ITEM_CREATED`, `ITEM_REJECTED`, `STOCK_CHANGED`, `TASK_ASSIGNED`, `TASK_RELEASED`, `TASK_RECEIPT_CONFIRMED`, `TASK_EXPIRED`, `TASK_CANCELLED`, `FOOD_MATCHED`, `FOOD_DELIVERED`, `FOOD_REJECTED`, `CASE_POSSIBLE_DUPLICATE`, `CASE_OUTREACH_DISPATCHED`, `CASE_FOLLOWUP`, `VOLUNTEER_UPDATED`, `COLD_NIGHT_OFF`, `REPLAY_STARTED`, `REPLAY_FINISHED`. The AppSync mutation carries the same fields.
9. **Fields added to the plan's models** (none removed or renamed): Item `check_id, quantity, condition, drop_site_id, task_id, delivered_to, proof_key, created_at, updated_at`; Need `org_id, case_id, note, meals_fulfilled, created_at` and `NeedLine.fulfilled`; FoodLot `portions_allocated, portions_delivered, pickup_by, status_reason, created_at, updated_at`; Case `note, has_photo, possible_duplicate_of, handed_to_dusib_at, reported_at, updated_at`; Task `case_id, item_codes, item_type, size, safe_until, offered_to, volunteer_name, outcome, proof_key, receipt, created_at, updated_at`; Volunteer `display_name, location_updated_at`; Site `address, opening_hours, data_source`; `ItemFacts.size` and `condition` may be null; `NightMetrics.night_of`; new `Invariants`, `Reroute`, `Stop`, `Kit`, `Receipt`, `DeliveredTo`.
10. **`ScanEvent.rejected`**: a collection point can reject an item at drop-off (terminal `rejected` status already existed).
11. **Metric definitions** are now precise (`events.md`), e.g. `blankets_delivered` counts one kit blanket per `declined_helped` outreach; `meals_rescued` counts only surplus food delivered before `safe_until`.

## Adding or changing something

1. Change the model/operation (`scripts/build_openapi.py` holds the operation list), add or update fixtures and their `MANIFEST` line.
2. `make -C contracts gen && make -C contracts ci`.
3. PR titled `contracts: …`, approved by every affected owner. Mention it in the team chat: generated TS changes break Jayant's build on purpose.
