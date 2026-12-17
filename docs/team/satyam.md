# Satyam: core backend, shared infra, integration and story lead

> **Timing note:** kickoff slipped, so the contracts call runs **Thu 11:30–14:00 IST**.
> - Shift every **Thursday** time below by **+3.5 h**.
> - **Friday onward is unchanged.**
> - Thursday work that isn't finished can spill into Fri 08:00–10:00, but don't let it eat a Friday MUST.

**Read first:**
- the spec (`docs/superpowers/specs/2026-12-15-garmahat-design.md`);
- in the team plan (`docs/superpowers/plans/2026-12-16-garmahat-team-plan.md`): **Global Constraints**, **Review Focus**, **§0 merge gate and quality bar**, and **§2 Contracts**.

Everything in this file assumes those.
## Your job
You build the **engine everyone else plugs into**:
- the REST API;
- intake for items, street reports and food;
- the stock ledger, and claims that make a double claim impossible;
- the matcher;
- the Step Functions task workflow;
- the re-planner.

You also stand up the shared AWS stack and CI, run every integration checkpoint, and own the final README, writeup and video.

## Your tasks at a glance
| Order | Task | Priority | Window (IST) | Blocked by | Blocks |
|---|---|---|---|---|---|
| 0 | Contracts call (you drive the keyboard; you write models §2.1 and REST §2.2) | MUST | Thu 11:30–14:00 | all four approving | everyone |
| 1 | OPS-1 repo, CI, shared stack | MUST | Thu 14:00–15:30 | contracts | everyone's dev deploys (Aditya: buckets; Venkatesh: tables, scheduler; Jayant: Cognito, AppSync, Amplify) |
| 2 | CORE-1 stack skeleton and data access | MUST | Thu 15:30–17:30 | OPS-1 | CORE-2… |
| 3 | CORE-2 idempotency and errors | MUST | Thu 17:30–19:00 | CORE-1 | Jayant live mode (every POST) |
| 4 | CORE-3 intake (items, reports, food) | MUST | Thu 19:00–Fri 01:30 | CORE-2. Live AI: Aditya AI-1, AI-2 (use `FakeAiClient` until then) | Jayant WEB-2, WEB-3, WEB-4 live; Venkatesh OPS-3 real mode; Aditya AI-6 |
| 5 | CORE-4 ledger, reservations, claims | MUST | Fri 08:00–12:00 | CORE-3 | CORE-6; Jayant WEB-4 scan, WEB-5 claims; Venkatesh OPS-3 double-claim script |
| 6 | CORE-5 matcher | MUST | Fri 12:00–15:00 | CORE-4 | CORE-6 |
| 7 | CORE-6 Step Functions task workflow | MUST | Fri 15:00–20:00 | CORE-4, CORE-5. SHOULD: Venkatesh AI-4 TTS (text-only SMS until then) | Jayant WEB-5 live; Venkatesh OPS-3 full replay and CORE-8 real data; Fri 20:00 checkpoint |
| 8 | CORE-7 re-planner | SHOULD | Sat 08:00–13:00 | CORE-6 | Venkatesh OPS-3 scripted need change; the video segment |
| 9 | (if Jayant is behind) WEB-7 mismatch and hotspot layers | SHOULD | Sat 13:00–16:00 | Jayant's console shell | — |
| ∞ | OPS-6 integration lead at every checkpoint | MUST | Thu 20:00 → Sat 16:00 | everyone's merged PRs | — |
| last | OPS-7 README, diagram, writeup, video, submit | MUST | Sat 16:00 → Sun 21:00 | feature freeze; everyone's recordings | submission |

## You are blocked by
| Who | What | When you need it | Until then |
|---|---|---|---|
| All | Contracts approved | Thu 14:00 | — (nothing starts before) |
| Aditya | AI-1 item-check Lambda deployed and green | Thu ~18:30 | `FakeAiClient` returns `contracts/fixtures` |
| Aditya | AI-2 triage-and-blur Lambda | Fri ~01:30 | `FakeAiClient` |
| Aditya | OPS-2 seed data (stable ids) | Fri 12:00 | fixtures with the same ids |
| Venkatesh | AI-3 dedup Lambda | Fri 13:00 | merging by distance and time only, verdict `possible` |
| Venkatesh | AI-4 TTS Lambda | Fri 18:00 | text-only SMS |
| Venkatesh | OPS-3 simulator running against your dev API | Fri 20:00 checkpoint | your own `scripts/scenario.py` mini night |
| Jayant, Aditya, Venkatesh | Screen and segment recordings | Sun 12:00 | — |

## You block
| Who | What they need from you | By when |
|---|---|---|
| Everyone | Shared stack outputs (table names, buckets, Cognito ids, AppSync URL) | Thu 15:30 (tell the team chat the moment it's up) |
| Jayant | Live API for intake (CORE-2, CORE-3) | Fri 01:30 |
| Jayant | Live claims and workflow (CORE-4, CORE-6) | Fri 20:00 |
| Venkatesh | Events table writes from every state change (CORE-3 onward), metric names agreed | Fri 12:00 |
| Venkatesh | Real API for the simulator; `GET /map/state` for the agent | Fri 20:00 |
| Aditya | Full flow working, so AI-6 can record real cache entries | Sat 08:00 |

## How you work alone
- pytest with **moto** (DynamoDB, SNS, SES, Step Functions);
- `FakeAiClient` reading `contracts/fixtures`;
- `sam local invoke`, plus your dev stack `garmahat-core-dev`;
- `scripts/scenario.py`, a mini night: 3 donations, 2 reports, 1 food lot, 2 vans. It prints the invariants.

You never need anyone else's code running to prove a task done.

## Quality metrics you're measured on
| Metric | Target |
|---|---|
| Line coverage on `ledger.py`, `claims.py`, `tasks.py`, `matcher.py`, `food.py` | ≥ 85% |
| 20-thread double-claim test | exactly 1 winner, **10 runs out of 10** |
| Ledger invariant (Hypothesis property test) | never violated, never negative |
| API p90 latency without AI | < 1.5 s on the dev stack |
| Invariants after a full replay | double claims 0, expired food delivered 0, ledger balanced, unresolved 0, **twice in a row** at Sat 16:00 |
| `main` health | CI green on `main` after every merge; checkpoint report posted within 30 min of each checkpoint |
| Error shape | 100% of 4xx and 5xx responses match `{"error":{"code","message"}}` |

## Definition of done (every PR you open)
- [ ] Your own tests pass locally and in CI. Lint and type checks are clean.
- [ ] Every acceptance box of the task is ticked in the PR description, **with evidence**: test output, a screenshot or GIF, a curl transcript, or an eval table.
- [ ] Deployed to your own dev stack; the task's smoke command passes.
- [ ] No secrets, no real phone numbers, no un-blurred faces anywhere (fixtures, screenshots, logs).
- [ ] One teammate reviewed it. A change to `contracts/` needs every affected owner's approval.

## Your tasks in detail

Times in the headings are the original schedule. Apply the timing note above for Thursday.

### OPS-1: Repo, CI and the shared stack (Satyam, Thu 08:00–08:30 repo, then 10:30–12:00 stack, MUST)
**Files:**
- `infra/shared.yaml`: DynamoDB tables (Orgs, Sites, Stock, Needs, Items, FoodLots, Cases, Tasks, Volunteers, Events, Idempotency) with Streams on Needs and Tasks; S3 buckets `raw` (1-day expiry), `media`, `cache`; Cognito user pool with groups `citizen, org, volunteer, coordinator`; the AppSync API (2.3); Location map, place index and route calculator; a **$10 billing alarm**; an SNS SMS **allow-list** param.
- `.github/workflows/ci.yml`: per-folder test jobs.
- `Makefile`.

**Acceptance:**
- [ ] `sam deploy` of `garmahat-shared-dev` succeeds and outputs are exported.
- [ ] CI runs each owner's `make test` on PRs.
- [ ] Branch protection requires CI plus 1 review.

### CORE-1: Stack skeleton and data access (Satyam, Thu 12:00–14:00, MUST)
**Files:** `template.yaml`, `garmahat_core/db.py`, `garmahat_core/api/app.py` (Powertools `APIGatewayRestResolver`), `tests/test_db.py`
**Interfaces:**
- Consumes: the table names exported by `garmahat-shared` (OPS-1). Locally, the same names come from moto.
- Produces: `Repo.get(model, id)`, `Repo.put(model, condition: str|None)`, `Repo.query_geohash(prefix, kind)`, `Repo.append_event(evt)`.

**Tests:**
- `test_put_get_roundtrip` asserts that a fixture `Need` round-trips equal.
- `test_query_geohash_neighbors` asserts that sites within 1 geohash-6 cell are returned.

**Acceptance:**
- [ ] `sam build && sam deploy --config-env dev` succeeds.
- [ ] `curl $API/sites` returns the seeded fixture sites.

### CORE-2: Idempotency, errors and the API surface (Satyam, Thu 14:00–15:30, MUST)
**Files:** `garmahat_core/api/idempotency.py`, `api/errors.py`, `tests/test_idempotency.py`

**Tests:**
- `test_same_key_returns_same_response`: two `POST /items` with the same `Idempotency-Key` give one item and identical bodies.
- `test_error_shape`: an unknown task id gives 404 with `{"error":{"code":"NOT_FOUND",...}}`.

**Acceptance:**
- [ ] Every POST in the OpenAPI file honours the idempotency key. This uses a DynamoDB idempotency table with a 24 h TTL.

### CORE-3: Intake (items, reports, food) with AI behind `AiClient` (Satyam, Thu 15:30–22:00, MUST)
**Files:** `garmahat_core/ai_client.py` (`AiClient` protocol, `LambdaAiClient`, `FakeAiClient`), `api/items.py`, `api/reports.py`, `api/food.py`, `food.py`, `outreach.py`, tests.

**Interfaces:**
- `AiClient.item_check(image_key) -> ItemCheckResponse`
- `AiClient.triage(...) -> TriageResponse`
- `AiClient.dedup(...) -> DedupResponse`
- `AiClient.voice_food(audio_key) -> FoodLotDraft`
- `AiClient.tts(text_hi) -> str`
- `AiClient.report(m: NightMetrics) -> ReportText`

(One method per Lambda in the AI contracts table, section 2.4.)
- `food.compute_safe_until(cooked_at: datetime, storage: Storage) -> datetime`
- `food.is_too_late(safe_until, eta_minutes, now) -> bool` (margin 30 min)

**Tests:**
- `test_item_check_upload_rejects_over_6mb`: returns 413 `PAYLOAD_TOO_LARGE`.
- `test_item_check_non_image`: returns 415.
- `test_item_created_with_code_format`: the code matches `^GM-[A-Z0-9]{4}$`.
- `test_report_returns_dusib_handoff`: `dusib.call == "14461"`.
- `test_report_ai_timeout_still_creates_case`: with a `FakeAiClient` that raises a timeout, the case is created with `triage.needs_review == True`.
- `test_food_too_late_returns_422`.
- `test_safe_until_crosses_midnight_utc`: cooked 23:30 IST, room temperature, gives the expected UTC time. Default windows come from `food.WINDOWS = {hot_held: 240, room_temp: 120, chilled: 720}` minutes, **marked as placeholders pending the FSSAI Schedule 1 check**.

**Acceptance:**
- [ ] With `FakeAiClient`, all of the above pass.
- [ ] On the dev stack, `curl -F image=@fixtures/blanket.jpg $API/items/check` returns the fixture decision.

### CORE-4: Ledger, reservations and claims, the organisers' hard part 1 (Satyam, Fri 08:00–12:00, MUST)
**Files:** `ledger.py`, `claims.py`, `tasks.py`, `tests/test_ledger.py`, `tests/test_claims.py`

**Interfaces:**
- `ledger.reserve(site_id, item_type, size, n) -> None`: a TransactWriteItems with the condition `available >= n`; raises `InsufficientStock`.
- `ledger.release(...)`, `ledger.consume(...)`, `ledger.receive(...)`.
- `claims.claim(task_id, volunteer_id, version) -> Task`: conditional on `status == offered AND version == :v`; raises `ClaimConflict(current)`.
- `tasks.transition(task_id, to: TaskStatus, version) -> Task`: enforces the allowed transitions.

**Tests:**
- `test_reserve_insufficient_raises`.
- `test_parallel_claims_exactly_one_wins`: 20 threads claim the same task; exactly 1 succeeds and 19 get `ClaimConflict`.
- `test_invalid_transition_409`: `deliver` on an `offered` task returns 409 with `current`.
- `test_out_of_order_offline_deliver_before_pickup_rejected`.
- `test_ledger_invariant_property`: Hypothesis random reserve/release/consume sequences keep `available+reserved+delivered == received` and nothing goes negative.

**Acceptance:**
- [ ] The parallel test passes 10 runs in a row (`pytest --count=10`).
- [ ] Coverage ≥ 85% on `ledger.py`, `claims.py` and `tasks.py`.

### CORE-5: Matcher (Satyam, Fri 12:00–15:00, MUST)
**Files:** `matcher.py`, `geo.py` (Location `CalculateRouteMatrix` wrapper plus a haversine fallback), `tests/test_matcher.py`

**Interfaces:**
- `match_items(need: Need, stock: list[StockLine], sites: list[Site]) -> list[Allocation]`
- `match_meals(lot: FoodLot, needs: list[Need], now) -> list[Allocation]`
- `pick_volunteer(task: Task, vols: list[Volunteer]) -> list[Volunteer]`: ordered candidates; only `vetted` volunteers for `outreach`; capacity ≥ qty; on shift.
- Each `Allocation` carries an `explanation`, e.g. `"Chose Kasturba Nagar: 12 min, needs 30 adult blankets, need updated 20 min ago"`.

**Tests:**
- `test_meals_never_oversend`: the sum of allocations is ≤ the need and ≤ the portions.
- `test_meals_skip_need_unreachable_before_safe_until_minus_30`.
- `test_items_size_must_match`.
- `test_stale_need_penalised`: needs aged >3 h rank below fresh ones (fresh <1 h, ageing 1–3 h).
- `test_unvetted_never_outreach`.
- `test_explanation_contains_eta_and_age`.
- `test_route_matrix_failure_falls_back_to_haversine`.

**Acceptance:**
- [ ] Deterministic: the same inputs always give the same output (no randomness, ties broken by id).

### CORE-6: Task workflow in Step Functions (Satyam, Fri 15:00–20:00, MUST)
**Files:** `statemachine/task_workflow.asl.json`, `notify.py`, `api/tasks.py`, tests.

**Flow:**
1. Offer → notify (SNS to the allow-listed number plus the AppSync event).
2. `waitForTaskToken`, timeout **180 s**.
3. On decline or timeout, try the next candidate, **max 3**, then `ESCALATED`.
4. **Food deadline:** if `now > safe_until − eta`, end as `EXPIRED` and set `FoodLot.status = expired_unclaimed`.

**Tests:**
- moto Step Functions or a local Step Functions container for `timeout_moves_to_next_candidate` and `three_timeouts_escalate`.
- `test_food_expires_not_delivered`: after expiry, `expired_food_delivered` stays 0.
- `test_declined_helped_consumes_van_kit`: the outreach outcome `declined_helped` decrements the volunteer's `kit.blankets` and `kit.meals` by 1 each, and fails with 409 if the kit is empty.
- `test_offer_sms_includes_hindi_audio_link` (SHOULD): the offer notification carries the `AiClient.tts` audio link. If TTS fails, the text-only SMS still goes out.

**Acceptance:**
- [ ] On the dev stack, a recorded run shows offer → timeout → next → claim → deliver, with the Step Functions graph screenshot attached to the PR.

### CORE-7: Re-planner when a need changes mid-route, the organisers' hard part 2 (Satyam, Sat 08:00–13:00, SHOULD)
**Files:** `replanner.py`, a stream handler, tests.

**Interface:** `replan_on_need_change(old: Need, new: Need, inflight: list[Task]) -> list[Reroute]`. Surplus on the van is re-matched from the van's current position. Emits `TASK_REROUTED`.

**Tests:**
- `test_need_cut_from_30_to_10_reroutes_20`.
- `test_need_increase_creates_new_task`.
- `test_reroute_keeps_ledger_balanced`.

**Acceptance:**
- [ ] The scenario CLI prints "Drop 10 at <A>. Take 20 to <B> (+N min)".

### OPS-6: Integration lead (Satyam, all checkpoints)

At each checkpoint:
1. Pull `main`.
2. Deploy all stacks to `garmahat-int`.
3. Run `make smoke` and the replay.
4. Post a pass/fail table in the team chat.

**Owners fix their own failures.** Satyam doesn't fix other people's code.

| Checkpoint | Must pass |
|---|---|
| Thu 20:00 | Shared and core stacks deployed. Give warmth check plus create works through the real AI Lambda. Street report returns the DUSIB hand-off. |
| Fri 13:00 | Ledger plus claims (CORE-4); the double-claim test against the dev API. Real seed data loaded (OPS-2). The matcher may still be in progress. |
| Fri 20:00 | **One blanket, one food lot and one outreach case run end to end** through the real workflow; replay v1 runs. |
| Sat 10:00 | **Cut checkpoint.** Every MUST is green. If not, apply the spec §9 cut rule. |
| Sat 16:00 | **Freeze.** Full replay passes the invariants twice in a row. |

### OPS-7: README, architecture diagram, writeup and video (Satyam, Sat 16:00–Sun 21:00, MUST)
**Files:** `README.md`, `docs/architecture.png`, `docs/writeup.md`

The README covers:
- the problem with sources and the "NGO count, disputed" wording;
- the architecture;
- how to run it locally and on AWS;
- the hard parts solved;
- AI tools used;
- data credits;
- limitations.

**Video:** follow the script in spec §14.

**Acceptance:**
- [ ] The video is ≤ 3:00 and shows AWS visibly (console shots).
- [ ] The YouTube link opens in a signed-out browser.
- [ ] The repo is public at submission.
- [ ] Submitted by **Sun 21:00 IST**.

---

## Sunday
Video edit, README, writeup, submission form. Record the Step Functions graph and claim-conflict segments. Fix core P0 bugs only.

**No new features after Sat 16:00.** Only P0 fixes, through PRs with the merge gate.

## If you fall behind
Say so in the team chat **at the checkpoint, not after**. Fallbacks are in the team plan §6. MUST tasks are never dropped; SHOULD tasks move to whoever is ahead.
