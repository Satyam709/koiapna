# Jayant: the whole web app (field screens and coordinator console)

> **Timing note:** kickoff slipped, so the contracts call runs **Thu 11:30–14:00 IST**.
> - Shift every **Thursday** time below by **+3.5 h**.
> - **Friday onward is unchanged.**
> - Thursday work that isn't finished can spill into Fri 08:00–10:00, but don't let it eat a Friday MUST.

**Read first:**
- the spec (`docs/superpowers/specs/2026-12-15-garmahat-design.md`);
- in the team plan (`docs/superpowers/plans/2026-12-16-garmahat-team-plan.md`): **Global Constraints**, **Review Focus**, **§0 merge gate and quality bar**, and **§2 Contracts**.

Everything in this file assumes those.
## Your job
You build everything a human touches:
- the citizen **Give warmth** flow (the video's opening);
- the street report with the DUSIB hand-off;
- food donor, NGO needs and collection-point QR scanning;
- the **offline-capable volunteer app**;
- the **coordinator console**: live map, public "Replay a cold night" button, metrics.

Everything runs on mocks first, so you're never waiting on the backend.

## Your tasks at a glance
| Order | Task | Priority | Window (IST) | Blocked by | Blocks |
|---|---|---|---|---|---|
| 0 | Contracts call (you review REST §2.2 for what the UI needs) | MUST | Thu 11:30–14:00 | — | everyone |
| 1 | WEB-1 app shell, typed API client, MSW, i18n | MUST | Thu 14:00–16:30 | contracts (TS types) | — |
| 2 | WEB-2 Give warmth (citizen) | MUST | Thu 16:30–Fri 01:30 | none on mocks. Live: Satyam CORE-3, Aditya AI-1 | Satyam's video opener |
| 3 | WEB-3 street report and DUSIB hand-off | MUST | Fri 08:00–10:30 | none on mocks. Live: Satyam CORE-3, Aditya AI-2 | video segment |
| 4 | WEB-4 food donor, org needs, collection-point scan | MUST | Fri 10:30–15:00 | none on mocks. Live: Satyam CORE-3 and CORE-4; Venkatesh AI-4 (voice) | — |
| 5 | WEB-5 volunteer app and offline queue | MUST | Fri 15:00–21:00 | none on mocks. Live: Satyam CORE-4 and CORE-6 | Fri 20:00 checkpoint (claims through the UI) |
| 6 | WEB-7 coordinator console | MUST map, replay button, metrics; SHOULD layers | Fri 21:00–Sat 12:00 | Live: Satyam OPS-1 (AppSync), `GET /map/state`; Venkatesh CORE-8 (metrics), OPS-3 (`POST /replay/start`); Aditya OPS-2 (shelters), AI-6 (cache for the public replay) | public demo; the video |
| 7 | WEB-6 polish for the video | SHOULD | Sat 12:00–16:00 | — | the video |

## You are blocked by
| Who | What | When you need it | Until then |
|---|---|---|---|
| All | Contracts and generated TS types | Thu 14:00 | — |
| Satyam | Amplify app, Cognito pool, AppSync endpoint (OPS-1) | Thu 15:30 | local dev on MSW |
| Satyam | Live intake API (CORE-2, CORE-3) | Fri 01:30 | MSW, then Prism |
| Satyam | Live claims and workflow (CORE-4, CORE-6) | Fri 20:00 | MSW handlers that return 409 for the second claim |
| Venkatesh | AI-4 voice draft | Fri 18:00 | mock draft fixture |
| Venkatesh | `GET /metrics/night` (CORE-8) and `POST /replay/start` (OPS-3) | Sat 08:00 | fixtures and a fake event feed |
| Aditya | Seed data (OPS-2) and replay cache (AI-6) | Sat 11:00 | fixture sites with the same ids |

## You block
| Who | What they need from you | By when |
|---|---|---|
| Satyam (integration) | A UI path for each MUST flow, switchable to live with `VITE_API=live` | Fri 20:00 |
| Satyam (video) | Polished screens in en and hi, plus the console replay | Sat 16:00 |
| Everyone (demo) | The public, no-login replay page on the `demo` stage | Sat 12:00 |

## How you work alone
- `npm run dev:mock`: the whole app on **MSW handlers built from `contracts/fixtures`**;
- Vitest for logic (`api.ts`, `offlineQueue.ts`, map reducer);
- **Playwright e2e on mocks** (`npm run e2e:mock`);
- each screen also checked against Prism (`npx @stoplight/prism-cli mock contracts/openapi.yaml`);
- the console runs on a **fake AppSync event feed** (a script that emits fixture events at 300/min).

## Quality metrics you're measured on
| Metric | Target |
|---|---|
| Give warmth flow on mocks | under 60 s and under 7 taps from open to item code |
| Lighthouse (citizen screen) | PWA ≥ 85, Accessibility ≥ 85 |
| Mobile | every field screen usable at 360 px; no horizontal scroll |
| Bilingual | every field screen in Hindi and English; Hindi reviewed by a native speaker |
| Async states | every action has loading, success and error states (no silent failures) |
| Idempotency | every POST sends an `Idempotency-Key` that stays the same across retries of the same action (unit test) |
| Offline | airplane mode, pick up then deliver, back online → server shows `delivered` in the right order |
| Console | 300 events/min with no drop under 30 fps; live event visible in < 2 s on dev |
| Privacy | raw street photo never shown after submit; no DUSIB logo anywhere |

## Definition of done (every PR you open)
- [ ] Your own tests pass locally and in CI. Lint and type checks are clean.
- [ ] Every acceptance box of the task is ticked in the PR description, **with evidence**: test output, a screenshot or GIF, a curl transcript, or an eval table.
- [ ] Deployed to your own dev stack; the task's smoke command passes.
- [ ] No secrets, no real phone numbers, no un-blurred faces anywhere (fixtures, screenshots, logs).
- [ ] One teammate reviewed it. A change to `contracts/` needs every affected owner's approval.

## Your tasks in detail

Times in the headings are the original schedule. Apply the timing note above for Thursday.

### WEB-1: App shell (Jayant, Thu 10:30–13:00, MUST)
**Files:** `web/` Vite + React + TS + `vite-plugin-pwa`, `src/lib/api.ts` (typed fetch from `contracts/ts`, adds the `Idempotency-Key`), `src/lib/i18n.ts` (hi and en), `src/mocks/handlers.ts`, routing, layout.

**Tests:**
- `api.test.ts`: every POST sends an `Idempotency-Key` that stays the same across a retry of the same action.

**Acceptance:**
- [ ] `npm run build` is green.
- [ ] Amplify preview URL is live.
- [ ] The Hindi/English toggle works on the shell.

### WEB-2: Give warmth, the citizen screen (Jayant, Thu 13:00–22:00, MUST; the demo opener)
**Screens:**
1. "Most needed now" (`GET /needs/summary`).
2. Photo (camera capture, compressed client-side to ≤ 1600 px, ≤ 2 MB).
3. Result card showing the decision, reasons and Hindi message.
4. Hand-off: a drop-off map of collection points, or a pickup slot.
5. Item code page with the QR (`qrcode` lib).
6. Tracking page (`GET /items/{code}` timeline).

**Tests:**
- e2e `give_warmth_accept_flow`.
- `give_warmth_reject_shows_reason`.
- `wash_first_shows_hindi_message`.
- `upload_over_limit_compressed_or_error`.

**Acceptance:**
- [ ] On mocks, the full flow takes under 60 s and under 7 taps.
- [ ] It works at 360 px.
- [ ] Lighthouse PWA and a11y scores ≥ 85.

### WEB-3: Street report plus DUSIB hand-off (Jayant, Fri 08:00–10:30, MUST)
**Screens:** a report form (photo, auto GPS, note) → result card with the risk, reasons and blurred image → **"Call DUSIB 14461"** (`tel:14461`) and **"WhatsApp DUSIB"** (`https://wa.me/919871013284?text=<prefill>`) buttons → a 60-minute follow-up screen reached from an SMS link.

**Tests:**
- e2e `report_shows_dusib_buttons`.
- `child_escalation_banner`.

**Acceptance:**
- [ ] The raw photo is never shown after submit; only `blurred_key` is displayed.
- [ ] No DUSIB logo anywhere.

### WEB-4: Food donor plus org needs plus collection-point scan (Jayant, Fri 10:30–15:00, MUST)
**Screens:**
- **Food offer:** a form, and a voice note recorded with `MediaRecorder`, which shows the draft for confirmation. A `422 TOO_LATE` gets a kind message.
- **Org needs:** create and edit needs (blankets, sizes, meals, deadline).
- **Collection point:** scan the QR (`@zxing/browser`) and choose received or bundled.

**Tests:**
- e2e `food_offer_too_late_message`.
- `need_edit_sends_patch`.
- `scan_received_updates_stock`.

**Acceptance:**
- [ ] Each of these works on mocks and on Prism.

### WEB-5: Volunteer app with offline queue (Jayant, Fri 15:00–21:00, MUST)
**Files:** `src/volunteer/*`, `src/lib/offlineQueue.ts` (IndexedDB via `idb`).

**Screens:**
- a task list;
- an offer card with a countdown (180 s) and accept or decline;
- navigation (Location route line);
- picked up and delivered with a proof photo;
- the outcome picker for outreach (`accepted_shelter / declined_helped / not_found / medical`).

**Interface:** `enqueue(action)`, `flush()` replays in FIFO order. On 409, the volunteer sees "Already claimed by another team" or "Task changed", and the item is dropped from the queue.

**Tests:**
- `offline_actions_replayed_in_order`.
- `conflict_409_shows_already_claimed`.
- e2e `two_tabs_claim_same_task_one_wins` (against the dev API at integration).

**Acceptance:**
- [ ] With airplane mode on, pick up then deliver, back online → the server shows `delivered` with the correct order.

### WEB-7: Coordinator console (Jayant, Fri 21:00–Sat 12:00, MUST map, replay button and metrics; SHOULD mismatch and hotspot layers, which Satyam picks up after CORE-7 if Jayant is behind)
**Files:** `web/src/console/*`

**Contents:**
- a live map (MapLibre plus an Amazon Location style) with layers for people (red), food (orange plus countdown), stock (blue), shelters (green with occupancy %), vans (moving);
- a queue panel; an escalation alert; an override "assign to" control;
- a **"Replay a cold night"** button (public, no login, `AI_MODE=cache`);
- a metrics panel (`GET /metrics/night`);
- a **mismatch map** toggle: cases vs shelter occupancy %, with neutral wording.
- a **hotspot layer** toggle (SHOULD): count of past cases per geohash-6, shown when Cold Night Mode is on.

**Tests:**
- `map_applies_events_in_ts_order` (from a fake event feed).
- `metrics_panel_renders_fixture`.

**Acceptance:**
- [ ] With 300 events/min from the fake feed, the map stays responsive (no frame drops under 30 fps on a laptop).
- [ ] A live event appears within 2 s on the dev stack.

### WEB-6: Polish for the video (Jayant, Sat 12:00–16:00, SHOULD)
- Empty, loading and error states on every screen.
- Hindi copy reviewed by a native speaker on the team.
- Accessible labels.
- Hit the Lighthouse targets.

**Acceptance:**
- [ ] Screenshot set of every screen in en and hi, attached to the PR.

---

## Sunday
Record the screen flows (citizen, volunteer, console replay) in en and hi. Take the final screenshots. Fix web P0 bugs only.

**No new features after Sat 16:00.** Only P0 fixes, through PRs with the merge gate.

## If you fall behind
Say so in the team chat **at the checkpoint, not after**. Fallbacks are in the team plan §6. MUST tasks are never dropped; SHOULD tasks move to whoever is ahead.
