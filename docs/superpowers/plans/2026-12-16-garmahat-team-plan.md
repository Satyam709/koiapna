# Garmahat Team Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build Garmahat (the four warmth flows on one need → offer → task engine) in 88 hours. Four people each build and verify their own part against shared contracts, then merge.

**Architecture:** Contracts first. In the first 2.5 hours, all four people freeze the data models, the API and the event shapes in `contracts/`. After that, each person works in their own folder and their own SAM stack, testing against mocks and fixtures of everyone else's parts. Parts meet only through the contracts. Merging happens through PRs that pass each owner's own tests and acceptance checklist.

**Tech Stack:**
- **Backend:** Python 3.12 Lambdas, Pydantic v2 (contracts), pytest + moto, AWS SAM.
- **Frontend:** React 18 + Vite + TypeScript PWA, MSW (mock API), Vitest + Playwright, MapLibre + Amazon Location.
- **Region:** ap-southeast-2.

**Spec:** `docs/superpowers/specs/2026-12-15-garmahat-design.md` (read it first). Evidence: `reports/Garmahat research and feasibility.md`. Decisions: `reports/What changed and why.md`.

> **Timing note:** kickoff slipped, so the contracts call runs **Thu 11:30–14:00 IST**. Shift every Thursday time in this plan and the individual plans by **+3.5 h**. Friday onward is unchanged.

## Global Constraints

- **No product code before Thu Dec 17, 8:00 AM IST.** All code goes in a **new repo `garmahat` created after 8 AM**; this prep repo is never the submission.
- Region `ap-southeast-2` only (changed Dec 19: our AWS account blocks us-east-1). IaC is AWS SAM. Python 3.12 Lambdas. React + Vite + TypeScript PWA hosted on Amplify.
- Store every time as UTC ISO-8601. Display in IST (`Asia/Kolkata`).
- Use only fictional orgs, volunteers and donors. No real NGO names or logos. **Never message or call any real number.** All SMS go to team phones on an allow-list.
- DUSIB shelter data: a credited snapshot only. Never use DUSIB branding.
- Faces are blurred before any image is stored or shown. Raw uploads are deleted after 1 day (S3 lifecycle).
- Address on a pickup request: visible only to the assigned volunteer, deleted after pickup.
- AI returns **facts only**. Decisions (accept or reject, risk level, safe-until) are made by **deterministic rules in code**, and the reasons are shown.
- The public replay uses **cached AI outputs** (no live Bedrock calls from judges' clicks).
- Numbers fixed by the spec:
  - claim wait **180 s**, at most **3** candidates, then escalate;
  - duplicate window **150 m / 45 min**;
  - food margin **30 min** before safe-until;
  - Cold Night threshold **7 °C**;
  - pickup batch when **≥5** cluster or the item is urgent;
  - follow-up after **60 min**;
  - replay speed **20×**;
  - bundling detour **≤8 min**.
- The replay scenario contains: 40 citizen donations, 60 street reports, 8 food lots, 12 needs, 4 collection points, 6 vans.
- Invariants that must always hold:
  - double claims = 0;
  - expired food delivered = 0;
  - ledger `available + reserved + delivered = received` for each site and item;
  - every item and case ends in a terminal state.
- Cut checkpoint **Sat 10:00 IST**. Feature freeze **Sat 16:00 IST**. Submit **Sun 21:00 IST**.

## Review Focus

These five failure modes are what most likely bites a real user. Each one has a test in the task that owns the code.

1. **A retried or double-tapped submit** (donate, report, claim, deliver over a flaky network) must create exactly one record. The API takes an `Idempotency-Key` header. **Test:** CORE-2.
2. **An AI service failing or timing out** (Bedrock, Rekognition or Transcribe throttled) must never block intake. The item goes to `needs_review`; the report is triaged with temperature rules only and flagged `needs_review`. **Test:** AI-1 and AI-2 (fallback), CORE-3 (intake still succeeds).
3. **Offline volunteer actions arriving late or out of order** (deliver synced before pickup). The server enforces the task state machine: an invalid transition returns 409 and the client replays its queue in order. **Test:** CORE-4 (server), WEB-5 (client queue).
4. **Times around midnight and in IST vs UTC.** Safe-until and "tonight" windows use UTC internally; the UI shows IST. A lot cooked at 23:30 IST must expire correctly after midnight. **Test:** CORE-3.
5. **Bad uploads:** larger than 6 MB, not an image, a blank photo, or no person or no item visible. Return a clear 4xx or a "couldn't see an item" decision, never a 500. **Test:** AI-1, AI-2 and CORE-3.

---

## 0. Team, ownership and how we stay independent

| Person | Role | Owns (task ids) | Primary AWS |
|---|---|---|---|
| **Satyam** | Full-stack: core backend and integration lead | `services/core/` CORE-1 to CORE-7; `infra/` OPS-1; integration OPS-6; README and video OPS-7 | API Gateway, Lambda, DynamoDB (+Streams, transactions), Step Functions, Location route matrix, SNS, AppSync publish, SAM shared stack, Cognito |
| **Jayant** | Full-stack: the whole web app | `web/` WEB-1 to WEB-7 (field screens and coordinator console) | Amplify Hosting, Cognito (client), AppSync subscribe, Location maps |
| **Aditya** | AI (vision) | `services/ai/` AI-1 item check, AI-2 street triage and face blur, AI-6 replay AI cache; `data/` OPS-2 DUSIB snapshot and seed; OPS-5 CloudWatch dashboard | Bedrock Nova vision, Rekognition, S3, CloudWatch, Location place index |
| **Venkatesh** | AI (language, voice and agents) | `services/ai/` AI-3 merging duplicates, AI-4 Hindi voice, AI-5 morning report, AI-7 Strands coordinator agent; `services/core/` CORE-8 metrics, schedulers and FSSAI record; `sim/` OPS-3 replay simulator | Bedrock (text, Titan embeddings), S3 Vectors, Transcribe, Polly, Strands Agents, EventBridge Scheduler, SES |

**Five rules that make independent work possible:**
1. **Contracts are the only shared surface.** Nobody imports another person's code except `contracts/`. Changing a contract needs a PR approved by every affected owner.
2. **Everyone tests against fakes of the others:**
   - The core (Satyam) calls AI through `AiClient`, which has a `FakeAiClient` returning `contracts/fixtures/*`.
   - Jayant's web app runs on **MSW mocks** generated from `contracts/openapi.yaml`.
   - Aditya's and Venkatesh's AI functions are pure, with fixture inputs and their own golden evaluation sets.
   - Venkatesh's simulator runs against a **Prism mock** of the OpenAPI file before the real API exists.
   - Venkatesh's CORE-8 metrics read a fixture event log, so they don't need the live engine.
3. **Each area has its own SAM stack** (`garmahat-shared` and `garmahat-core` are Satyam's, `garmahat-ai` is shared by Aditya and Venkatesh, with one Lambda per function so they never edit the same handler), and each person has their own dev deploy. Satyam's shared stack exports table, bucket and API names.
4. **One feature branch per task** (`satyam/CORE-3-intake`, etc.). A PR merges into `main` only when its **merge gate** (below) is green.
5. **Integration happens at fixed times**, not continuously: Thu 20:00, Fri 13:00, Fri 20:00, Sat 10:00, Sat 16:00. Satyam runs the end-to-end check at each one.

### Merge gate (every PR, every person)
- [ ] The owner's tests pass locally and in CI (`make test` in their folder).
- [ ] Lint and type checks are clean: `ruff check`, `ruff format --check`, `mypy --strict` on `contracts/` and the engine modules for Python; `tsc --noEmit` and `eslint` for TypeScript.
- [ ] The task's **acceptance criteria are all ticked in the PR description**, with **evidence**: test output, a screenshot or GIF, a curl transcript, or an eval report.
- [ ] No secrets, no real phone numbers, no un-blurred faces in fixtures or screenshots.
- [ ] One other teammate reviews. A contract change needs every affected owner.
- [ ] Deployed to the owner's dev stack, and the smoke command in the task passes.

### Quality bar (applies to everyone)
- **Coverage:**
  - pure logic (rules, matcher, ledger, claims, merging duplicates, safe-until): ≥ 85% line coverage;
  - handlers: at least one happy-path test and one error-path test each.
- **Errors:**
  - Every API error is JSON `{ "error": { "code": "<SNAKE_CASE>", "message": "<human text>" } }` with a correct 4xx or 5xx status.
  - No stack traces reach the client.
- **Logs:** structured JSON (`aws_lambda_powertools.Logger`) with `requestId` and entity ids. No images, addresses or phone numbers in logs.
- **Latency:**
  - API p90 under 1.5 s, excluding AI calls;
  - item check and street report end to end under 8 s p90;
  - map events reach the console in under 2 s.
- **UI:**
  - works at 360 px width;
  - Hindi and English labels on the field screens;
  - every async action shows a loading and an error state;
  - Lighthouse PWA and Accessibility scores ≥ 85 on the citizen screen.

---

## 1. Repo layout (`garmahat`, created Thu 8 AM)

```
garmahat/
  contracts/                       # ALL (frozen Thu 10:30; changes by PR + affected owners)
    garmahat_contracts/models.py   # Pydantic v2 models + enums (source of truth)
    openapi.yaml                   # REST API
    events.md                      # Events table types + AppSync MapEvent payloads
    appsync/schema.graphql         # MapEvent publish/subscribe
    fixtures/                      # canonical JSON examples for every model + AI response
    ts/                            # generated TS types (openapi-typescript) – do not edit
  services/core/   (Satyam; metrics.py, schedulers.py, fssai_record.py = Venkatesh)     garmahat_core/{api/, ledger.py, claims.py, matcher.py, replanner.py,
                                   food.py, outreach.py, tasks.py, notify.py, metrics.py, ai_client.py}
                                   statemachine/task_workflow.asl.json, template.yaml, tests/
  services/ai/     (Aditya: item_check, item_rules, triage, risk_rules, blur, cache | Venkatesh: dedup, voice, report_writer, agent/)
                                   garmahat_ai/{item_check.py, item_rules.py, triage.py, risk_rules.py,
                                   blur.py, cache.py, dedup.py, voice.py, report_writer.py, agent/}, handlers/,
                                   eval/{golden/, run_eval.py}, template.yaml, tests/
  web/             (Jayant)  src/{citizen, food, report, collection, org, volunteer,
                                   console/, lib/api.ts, lib/offlineQueue.ts, mocks/}, e2e/
  infra/           (Satyam)        shared.yaml (tables, buckets, Cognito, AppSync, Location, alarms), Makefile, ci.yml
  data/            (Aditya)        dusib_snapshot_2026-12-17.csv, seed/*.json, geocode.py, CREDITS.md
  sim/             (Venkatesh)        scenario_cold_night.json, replay.py, ai_cache/
  docs/            (Satyam)        architecture.png, README sections, writeup.md
```

---

## 2. Task 0: Contracts (ALL FOUR, Thu 08:00–10:30 IST, on a call)

**Files:** create everything under `contracts/`. Satyam drives the keyboard. Satyam writes 2.1 and 2.2, Jayant reviews 2.2 for the UI, Aditya and Venkatesh write 2.4, and everyone writes the fixtures for their own outputs.

### 2.1 Models (`contracts/garmahat_contracts/models.py`)

Pydantic v2. All ids are prefixed ULIDs (`itm_`, `ned_`, `ofr_`, `tsk_`, `cas_`, `sit_`, `org_`, `vol_`). Times are `datetime` in UTC.

| Model | Key fields (exact names) |
|---|---|
| `Org` | `org_id, name, type: OrgType{outreach, shelter_operator, collection, food_recovery}, darpan_id, fssai_reg_no: str\|None, verified: bool` |
| `Site` | `site_id, org_id\|None, kind: SiteKind{shelter, collection_point, van_kit, outreach_point}, name, lat, lng, geohash, shelter_type: {men, women, family, general}\|None, dusib_code\|None, capacity\|None, last_night_occupancy\|None, occupancy_snapshot_at\|None` |
| `StockLine` | `site_id, item_type: ItemType{blanket, jacket, sweater, cap_socks}, size: Size{adult, child}, available, reserved, delivered, received` (ints ≥ 0) |
| `Need` | `need_id, type: NeedType{items, meals, outreach}, site_id\|None, lat, lng, items: list[NeedLine]\|None, meals: int\|None, deadline, urgency: 1–3, status: NeedStatus{open, partially_fulfilled, fulfilled, expired, cancelled}, updated_at` |
| `ItemFacts` (AI out) | `item_type: ItemType\|"not_warm_item"\|"unclear", size, condition: {new, good, worn, torn}, stains: bool, quantity: int, confidence: float` |
| `ItemDecision` | `decision: {accept, wash_first, reject, needs_review}, reasons: list[str], message_en, message_hi` |
| `Item` | `item_code (GM-XXXX), item_type, size, facts: ItemFacts, decision, donor_ref, holder_site_id\|None, status: ItemStatus{checked, received, bundled, in_transit, delivered, rejected}, handoff: {drop_off, pickup}` |
| `FoodLot` | `offer_id, donor_ref, lat, lng, dishes: list[str], portions, veg: bool, cooked_at, storage: {hot_held, room_temp, chilled}, safe_until, checklist_ok: bool, status: {open, matched, delivered, expired_unclaimed, rejected}` |
| `TriageFacts` (AI out) | `person_visible: bool, count, posture: {lying, sitting, standing, unclear}, covering: {none, thin, blanket, unclear}, apparent_age_group: {child, adult, elderly, unclear}, confidence` |
| `TriageResult` | `facts: TriageFacts\|None, risk: {HIGH, MEDIUM, LOW}, score: int, reasons: list[str], escalate_child: bool, needs_review: bool` |
| `Case` (street report) | `case_id, lat, lng, geohash, blurred_image_key, triage: TriageResult, merged_into\|None, merged_count, status: CaseStatus{new, possible_duplicate, merged, handed_to_dusib, outreach_dispatched, closed}, outcome: {accepted_shelter, declined_helped, not_found, medical}\|None, followup_answer: {yes, no, unknown}\|None` |
| `Task` | `task_id, kind: {items, meals, outreach, pickup_batch}, need_id, offer_id\|None, pickup: Stop, drop: Stop, qty, deadline, status: TaskStatus{offered, claimed, picked, delivered, expired, escalated, cancelled}, volunteer_id\|None, candidates_tried: int, version: int, explanation: str, bundle_id\|None` |
| `Volunteer` | `volunteer_id, org_id, vetted: bool, vehicle: {bike, van}, capacity, lat, lng, on_shift, phone_alias, kit: {blankets: int, meals: int}` |
| `Event` | `entity_id, ts, type: EventType, payload: dict` (append-only) |
| `NightMetrics` | `blankets_delivered, meals_rescued, meals_expired, median_minutes_to_help, duplicate_pct, reroutes, declined_helped, double_claims, expired_food_delivered, ledger_balanced: bool` |

**Allowed task transitions** (the server enforces these and returns 409 otherwise):
`offered→claimed|expired|escalated|cancelled`, `claimed→picked|offered(release)|cancelled`, `picked→delivered`, and `escalated→claimed` (coordinator override).

### 2.2 REST API (`contracts/openapi.yaml`)

Every POST accepts an `Idempotency-Key` header.

| Method and path | Caller | Body → Response |
|---|---|---|
| `POST /items/check` | citizen | `multipart image` → `{facts: ItemFacts, decision: ItemDecision}` |
| `POST /items` | citizen | `{facts, decision, handoff, site_id?, pickup_slot?, address?}` → `Item` (with `item_code`) |
| `POST /items/{code}/scan` | collection pt / volunteer | `{site_id, event: received\|bundled\|picked\|delivered}` → `Item` |
| `GET /items/{code}` | citizen | → `Item` plus a custody timeline `list[Event]` |
| `GET /needs/summary?lat&lng&radius_km` | citizen | → `{lines: [{item_type,size,qty}], updated_at}` |
| `POST /needs`, `PATCH /needs/{id}` | org | `Need` → `Need` |
| `POST /food-offers` | food donor | `FoodLot` minus computed fields → `FoodLot` (with `safe_until`) or `422 TOO_LATE` |
| `POST /food-offers/voice` | food donor | `multipart audio` → `FoodLotDraft` (fields to confirm) |
| `POST /reports` | reporter | `multipart image + lat,lng,note` → `{case: Case, dusib: {call: "14461", whatsapp: "+919871013284", prefill_text}}` |
| `POST /reports/{id}/followup` | reporter / volunteer | `{answer}` → `Case` |
| `GET /tasks?volunteer_id` | volunteer | → `list[Task]` |
| `POST /tasks/{id}/{claim\|decline\|pickup\|deliver}` | volunteer | `{volunteer_id, version, proof_key?, outcome?}` → `Task` or `409 CONFLICT {current: Task}` |
| `GET /map/state` | console | → `{sites, needs, cases, tasks, volunteers}` |
| `GET /metrics/night?date` | console | → `NightMetrics` |
| `GET /sites?kind` | all | → `list[Site]` |
| `POST /replay/start` | console (public, no login, `demo` stage only) | `{speed: 20}` → `{replay_id}`. Starts the OPS-3 simulator Lambda with `AI_MODE=cache` after resetting the `demo` stage's tables. |
| `GET /replay/{id}` | console | → `{status: running\|done\|failed, invariants: {...}}` |

### 2.3 Events and live map (`contracts/events.md`, `contracts/appsync/schema.graphql`)
- `EventType`:
  - item events: `ITEM_CHECKED, ITEM_RECEIVED, ITEM_BUNDLED, ITEM_PICKED, ITEM_DELIVERED`;
  - need events: `NEED_CREATED, NEED_CHANGED`;
  - task events: `TASK_OFFERED, TASK_CLAIMED, TASK_DECLINED, TASK_TIMEOUT, TASK_ESCALATED, TASK_PICKED, TASK_DELIVERED, TASK_REROUTED`;
  - food events: `FOOD_OFFERED, FOOD_EXPIRED`;
  - case events: `CASE_CREATED, CASE_MERGED, CASE_HANDED_TO_DUSIB, CASE_CLOSED`;
  - other: `COLD_NIGHT_ON`.
- AppSync: the mutation `publishMapEvent(type: String!, entityId: ID!, payload: AWSJSON!)` and the subscription `onMapEvent`. NONE data source, IAM auth for publishers, Cognito/API key for subscribers.
- Core writes **every** state change to the Events table **and** publishes it to AppSync through `notify.publish_map_event(evt: Event) -> None`.

### 2.4 AI Lambda contracts (Aditya and Venkatesh provide; core (Satyam) consumes via `AiClient`)

All are synchronous Lambda invokes with JSON in and out. Images are passed as S3 keys.

| Function (Lambda name) | Input | Output |
|---|---|---|
| `garmahat-ai-item-check` | `{image_key}` | `{facts: ItemFacts\|None, decision: ItemDecision}` |
| `garmahat-ai-triage` | `{image_key, lat, lng, at, temp_c, wind_kmh}` | `{blurred_key, triage: TriageResult}` |
| `garmahat-ai-dedup` | `{case_id, blurred_key, lat, lng, at}` (dedup computes and stores its own embedding, so triage and dedup don't depend on each other) | `{match_case_id\|None, similarity, verdict: {merge, possible, none}}` |
| `garmahat-ai-voice-food` | `{audio_key}` | `FoodLotDraft` |
| `garmahat-ai-tts` | `{text_hi}` | `{audio_key}` |
| `garmahat-ai-report` | `NightMetrics` | `{text_en, text_hi}` (every number checked) |

### 2.5 Fixtures
`contracts/fixtures/` holds at least 1 valid example per model, plus one of each decision, risk level and verdict, and one of each error. **Fake clients, MSW mocks and Prism all serve these exact files.** Fixtures use the **same stable ids as the seed data**: `sit_shelter_01`…`sit_shelter_20`, `sit_cp_01`…`sit_cp_04`, `org_01`…`org_03`, `vol_01`…`vol_06`. So code written against fixtures works unchanged on the real seed.

**Acceptance (Task 0):**
- [ ] `pytest contracts/` passes: every fixture validates against its Pydantic model.
- [ ] `npx @redocly/cli lint contracts/openapi.yaml` is clean.
- [ ] `npx openapi-typescript contracts/openapi.yaml -o contracts/ts/api.d.ts` generates the TS types.
- [ ] `npx @stoplight/prism-cli mock contracts/openapi.yaml` serves every endpoint.
- [ ] All four people approve the PR. **Contracts are frozen from 10:30.**

---

## 3. Individual plans (task details live here)

Each person's file is the **source of truth** for their tasks. It covers:
- what to build and how;
- tests and acceptance criteria;
- quality metrics;
- who blocks them, and whom they block.

| Person | File | Tasks |
|---|---|---|
| Satyam | [`docs/team/satyam.md`](../../team/satyam.md) | OPS-1, CORE-1 to CORE-7, OPS-6, OPS-7 |
| Jayant | [`docs/team/jayant.md`](../../team/jayant.md) | WEB-1 to WEB-7 |
| Aditya | [`docs/team/aditya.md`](../../team/aditya.md) | AI-1, AI-2, OPS-2, AI-6, OPS-5 |
| Venkatesh | [`docs/team/venkatesh.md`](../../team/venkatesh.md) | OPS-3, AI-3, AI-4, CORE-8, AI-7, AI-5 |

### Cross-team dependency map (who waits on whom)
| Producer → consumer | What | Needed by | Fallback until then |
|---|---|---|---|
| Satyam → everyone | Shared stack outputs (OPS-1) | Thu 15:30 | local moto, own dev buckets, MSW |
| Aditya → Satyam | Item-check Lambda (AI-1) | Thu 18:30 | `FakeAiClient` |
| Aditya → Satyam | Triage-and-blur Lambda (AI-2) | Fri 01:30 | `FakeAiClient` |
| Satyam → Jayant | Live intake API (CORE-2, CORE-3) | Fri 01:30 | MSW, Prism |
| Venkatesh → Aditya | Replay scenario file (OPS-3) | Fri 08:00 | 5 hand-made inputs |
| Aditya → all | Seed data with stable ids (OPS-2) | Fri 12:00 | fixtures with the same ids |
| Satyam → Venkatesh | Events written on every state change | Fri 12:00 | fixture event log |
| Venkatesh → Satyam | Dedup Lambda (AI-3) | Fri 13:00 | distance and time only |
| Venkatesh → Satyam, Jayant | Voice and TTS Lambdas (AI-4) | Fri 18:00 | text-only SMS, mock draft |
| Satyam → Jayant, Venkatesh | Claims and workflow live (CORE-4 to CORE-6) | Fri 20:00 | MSW 409 handler, Prism |
| Venkatesh → Aditya | Final metric names | Fri 20:00 | names in `events.md` |
| Venkatesh → Jayant | Metrics endpoint and replay start (CORE-8, OPS-3) | Sat 08:00 / 11:00 | fixtures, fake event feed |
| Aditya → Jayant, Satyam | Replay AI cache (AI-6) | Sat 11:00 | — (MUST for the public demo) |
| Everyone → Satyam | Recordings for the video | Sun 12:00 | — |

## 4. Who does what on Sunday

| Person | Sunday job |
|---|---|
| Satyam | Video edit, README, writeup, submission form; record the Step Functions graph and claim-conflict segments; fix core P0 bugs only |
| Jayant | Record the screen flows (citizen, volunteer, console replay) in en and hi; take the final screenshots; fix web P0 bugs only |
| Aditya | Record the AI vision segments (item check, blur, triage reasons) and the CloudWatch invariants dashboard |
| Venkatesh | Record the Hindi voice, morning report and coordinator agent segments; run the final replay twice and post the invariants |

Everyone: **no new features after Sat 16:00.** Only P0 fixes, through PRs with the merge gate.

---

## 5. Pre-event practice (before Dec 17, 8 AM; for reference)

| Person | Practise in a throwaway sandbox (then delete) |
|---|---|
| **All** | Student verification on AWS Builder Center, registration and check-in. Read the spec and this plan. Install Python 3.12, Node 20, SAM CLI, Docker. |
| Satyam | DynamoDB `TransactWriteItems` with conditions; a Step Functions `waitForTaskToken` round trip; Location `CalculateRouteMatrix`; moto for DynamoDB and Step Functions; SAM multi-stack exports; AppSync NONE-resolver publish; ask on Discord about the DUSIB data snapshot and pre-event design docs |
| Jayant | `vite-plugin-pwa`; MSW; `@zxing/browser` QR scan; `MediaRecorder`; `idb` offline queue; MapLibre with an Amazon Location style; AppSync subscriptions from the browser; Amplify Hosting deploy |
| Aditya | Bedrock Nova vision with JSON-schema output; Rekognition `DetectFaces` plus a Pillow blur; Amazon Location place index geocoding; a CloudWatch dashboard in SAM |
| Venkatesh | Titan multimodal embeddings into S3 Vectors and a query; Transcribe `hi-IN` batch; Polly `Kajal` neural; Bedrock text with JSON output; a hello-world Strands agent with read-only tools; Prism mock server |

---

## 6. If someone gets blocked

- **AI not ready:** the core keeps `FakeAiClient` in the integration env, and the demo still runs on cached fixtures. Aditya's and Venkatesh's PRs swap each function to `LambdaAiClient` when it's green.
- **Core API not ready:** Jayant keeps working on MSW or Prism. The UI is merged with a feature flag `VITE_API=mock|live`. Venkatesh's simulator stays on Prism.
- **Shared stack late:** everyone deploys with local tables (moto, DynamoDB Local) until OPS-1 lands. Table names come from env vars, never hard-coded.
- **Core falls behind** (the biggest risk, since it's one person): Venkatesh takes CORE-5 (the matcher is pure Python with no AWS). Jayant takes the AppSync publishing in CORE-3 if needed.
- **Web falls behind:** Satyam takes the WEB-7 mismatch and hotspot layers after CORE-7, and WEB-6 polish drops to the citizen and volunteer screens only.
- **AI falls behind:** Aditya and Venkatesh cover for each other. The fallback order is AI-1 → AI-2 → AI-6 (MUST), then the rest.
