# Garmahat web

Use Node 20.19+ or 22.12+ and run these commands from web/. The checkout must
include the sibling contracts/ts and contracts/fixtures directories.

- `npm ci` installs the locked dependencies.
- `npm run dev:mock` forces MSW for health and the five Give Warmth operations.
- `npm run dev` defaults to mocks. For live development set VITE_API=live
  and VITE_API_URL in .env.local. The URL defaults to same origin.
- `npm test` runs Vitest. `npm run build` type-checks and builds the live PWA.
- `PLAYWRIGHT_BROWSERS_PATH=0 npx playwright install chromium --only-shell` then `npm run e2e:mock`
  runs the mock browser suite, including keyboard navigation and layout checks at 360, 768 and 1280 CSS pixels.
- After building with the default same-origin API setting, run `npm run e2e:pwa` to check the
  production service worker, manifest, static cache and offline staff entry on a separate local origin.
- `npm run preview` serves the production build. Use a different origin
  from the development server so service worker scopes stay separate.

Import api from src/lib/api.ts. Create one send function with api.postAction()
per submission and reuse it with the same path and body for retries. For a
persisted action pass its saved UUID to api.postAction(key). Never reuse a key
for a new submission. Request paths and bodies come from contracts/ts/api.d.ts.

Production precaches the static shell. Workbox updates the worker automatically,
removes outdated precaches and serves the shell for known UI navigations.
The API client uses no-store and no-referrer. Live requests require connectivity.
Keep private responses out of intermediary caches at the server as well.

## Give Warmth

Visit `/give-warmth` in English or Hindi. The optional nearby needs button
uses browser location for `GET /needs/summary`. On the photo
step, use the camera or file picker. The camera input requests the rear camera
on supported devices. The browser processes JPEG, PNG and WebP locally and
previews the exact JPEG to send (longest side up to 1600 px, at most 2,000,000
bytes). Only **Check photo** sends it to `POST /items/check`. Use **Next
(preview only)** with no photo selected to continue without uploading.
The assessment shows the supplied decision, message, reasons and detected facts.
Review the type, size and quantity, then choose a hand-off method.

- Drop-off uses `GET /sites?kind=collection_point`. There is no configured
  frontend map, so the selectable list shows the available addresses and hours.
- Pickup requests take a start and end in IST, converted to UTC, a pickup address
  and coordinates. Enter coordinates manually or use the device location.
  The contract has no availability lookup or appointment confirmation.
- **Create donation** sends `POST /items` with the check ID, corrected details,
  hand-off and its details. The unused branch and optional notification target
  are null. An unchanged retry keeps the same idempotency key.

Editing details within the flow keeps the draft in memory. Switching away from
pickup clears the address and coordinates. Submission success, expiry, starting
over, leaving the workflow or reloading clears the private draft. An expired
check can be repeated using the photo while the page is still open.

The confirmation shows the returned item code and hand-off. The API does not
return private pickup details. The contract references QR labels but does not
specify a QR encoding, so WEB-2D displays the exact item code and leaves QR
integration to WEB-4. Reloading a confirmation or visiting tracking reads
`GET /items/{item_code}` without resubmitting. Event labels use the returned
event type, site text uses `payload.site_name` and times are displayed in IST.

Try `/give-warmth/success/GM-7K3P`
or `/track/GM-7K3P` in mock mode to check the read-only item routes.

Use `donationApi.prepareItemCheck` once per photo action. Pass the original
key to `donationApi.prepareItemCreation` for an unchanged creation retry.
MSW defaults to the accepted REST example. To preview a different result,
set `localStorage.setItem('mock:item-check', 'wash_first')` in the browser
console before checking a photo. Other values are `reject` and `needs_review`.
Use `localStorage.removeItem('mock:item-check')` to restore the default.
Mock creation reuses the fixture code. Tracking serves the canonical delivered
example independently of creation, so a reload can show a different item or
hand-off for the same code. The mock has no persistent donation ledger.

## Street report

Open `/street-report`. Use device location on request or enter coordinates. Drafts,
photos, retry keys and results are in memory only and clear on navigation or refresh.
There is no public case lookup. Only the API's blurred key can load through `/media`.

In mock mode, the example is `report_response_high.json`. Set
`localStorage.setItem('mock:report', 'child')` before submitting to demonstrate
the child banner. Remove that setting to switch back. No-photo demos omit the
photo, visual facts and reasons. No blurred media fixture is available, so the
mock shows the unavailable-photo fallback. Contact buttons record simulated taps
only. Live buttons open validated DUSIB destinations on activation. The
contract's WhatsApp link includes the report location in the outgoing prefill.
It is never rendered as a link or added to the Garmahat page URL. A recorded tap confirms
neither a completed conversation nor that assistance is on the way.

The frontend deep link for the 60-minute SMS is
`/street-report/:caseId/followup` (for example `/street-report/cas_01/followup`).
The SMS producer must use this route and the host must serve the SPA on deep
links. The frontend does not send SMS. Mock results link directly to the question.

## WEB-4 · Food rescue and staff tools

- Open `/food-rescue` for public offers. The optional Hindi recording is sent only
  when the donor requests a draft. Check the extracted fields and confirm the
  checklist. Dates are entered in IST. Matching and safe-until decisions come
  from the service. The public demand summary uses the selected site's
  coordinates. It does not disclose the kitchen's location.
- Open `/needs` for the organization or coordinator view. Filter the list and
  create or edit meal and warm-item needs at shelters and outreach points.
  Outreach cases are read-only here.
- Open `/scan` for collection-point staff. Allow camera access on HTTPS or
  localhost, or type a label. The scan path specifies an item code matching
  `^GM-[A-Z0-9]{4}$`. There is no documented QR envelope. The reader accepts
  only that literal code and never follows QR URLs. Confirm the event and
  site explicitly. Only a matching item, status and holder site from the scan
  response produce confirmation. Stock comes from a separate ledger read.

MSW starts with the canonical examples. Use `GM-7K3P` at `sit_cp_02` for the
received example. The in-memory ledger resets on reload. Set
`localStorage.setItem('mock:food', 'late')` to see TOO_LATE, or use `empty`
for no needs and `conflict` for an invalid scan transition. Clear with
`localStorage.removeItem('mock:food')`. Food offers and voice transcripts are
fixed examples. No local safety, transcription or matching service runs.

Live staff screens use a Cognito ID token held in memory until exit. Set
VITE_COGNITO_REGION and VITE_COGNITO_CLIENT_ID from the shared region and
WebClientId for USER_PASSWORD_AUTH with the public web client. Only a
completed sign-in is accepted. MFA and password-change challenges require
external completion. No automatic token refresh. Existing ID tokens may be
entered manually only with a trusted deployment and trusted API base.
Use fictional tokens only with local Prism. For local verification, run
`npx @stoplight/prism-cli mock ../contracts/openapi.yaml -p 4010` from web
and start Vite with `VITE_API=live VITE_API_URL=http://127.0.0.1:4010 npm run dev`.
Prism serves static examples and does not persist edits or update stock.

## WEB-5 · Volunteer app

Use `/volunteer` and `/volunteer/:taskId`. Live mode reuses the in-memory staff
token and resolves the volunteer through `GET /me`. Only the server supplies
assignments and dispatch explanations. Stops show names, coordinates and any
authorized address. No route-line service is configured in this frontend.

The contract gives a 180-second offer window via `CLAIM_WAIT_SECONDS`. It does
not say when the current candidate's window started. The timer measures time
to the **task deadline**. Neither creation nor last update is treated as an offer
timestamp. A fresh task read and versioned action determine the actual status.

Accept, decline and release require connectivity. Pickup and delivery go through
the per-environment, per-volunteer IndexedDB queue. Leave this screen open to
sync on reconnect or return to it online with the same identity. A fresh offline
start cannot authenticate or restore the task list. The PWA precaches app assets
only. A delivery photo is optional. Upload while connected before confirming, or
remove it. Only its returned proof key can be queued. Outreach needs an outcome.

The queue retains action IDs, task IDs, versions, client timestamps and delivery
fields. POST retries keep their keys. A successful pickup supplies the version
of a dependent delivery. A 409 or 404 removes the stale action and dependent
work for that task with a visible error. Other failures stop replay for retry or
explicit removal. Web Locks serialize replay across supported tabs. Server
idempotency and task version checks remain necessary.

MSW aligns the three fixture assignments with the volunteer fixture and shares
only synthetic action changes between tabs. Try `tsk_01` (offer), `tsk_02`
(claimed meals) and `tsk_03` (picked outreach). Fixture dates are historical.
Set `localStorage.setItem('mock:volunteer', 'taken')` before claiming to
demonstrate a conflict. Other scenarios include `expired`, `empty`, `error`,
`fail-pickup`, `fail-deliver`, `upload-error`, `conflict` and `kit`.
Remove the scenario with `localStorage.removeItem('mock:volunteer')`.
Use a fresh browser context to reset the demo. Prism examples are independent,
so the default task list has no assignments for its example volunteer.

## WEB-7 · Coordinator dashboard

Use `/coordinator`, `/coordinator/tasks/:id?`, `/coordinator/cases/:id?` and
`/coordinator/events`. In live mode the in-memory staff token must resolve to
a coordinator through `GET /me`. The dashboard uses the complete `GET /map/state`
snapshot. Task priority comes from the linked need's urgency when present.
Site stock and last-night occupancy are separate observations. The cold-night
area layer groups only the snapshot cases by the first six geohash characters.
It is not a historical hotspot service.

For live subscriptions, set `VITE_APPSYNC_GRAPHQL_URL` and
`VITE_APPSYNC_REALTIME_URL` to the stack's MapEventsGraphQLUrl and
MapEventsRealtimeUrl outputs. The client uses the coordinator token for
`onMapEvent`, refreshes the snapshot on connection, and falls back to 20-second
polling when disconnected or unconfigured. The activity list holds up to 200
event headers in memory. There is no REST event archive. MSW shows the separate
historical `events_night.json` example. Metrics refresh independently every 20
seconds and take their night and totals directly from `GET /metrics/night`.

Configure `VITE_LOCATION_STYLE_URL` with the full Amazon Location style
descriptor URL for the shared LocationMapName, using the regional
`maps.geo.<region>.amazonaws.com` host. Set `VITE_LOCATION_BROWSER_KEY` to the
restricted GetMap browser key. Vite embeds these settings in browser code.
Never put a Cognito token or AWS secret in this configuration. MapLibre loads
on demand. Missing settings, WebGL or tile errors leave the location list usable.
Mock maps show fixture coordinates on a plain background with no tile requests.

The public `/replay` page requires confirmation before calling the demo reset
operation. Progress is reloadable at `/replay/:replayId`. Status and invariants
come from REST. No pause, rewind or historical map stream is exposed.
MSW uses fixtures only and does not reset real data. Try
`localStorage.setItem('mock:console','metrics-error')` or use `empty`, `error`,
`forbidden`, `volunteer`, `conflict`, `not-demo` or `running`.
Clear with `localStorage.removeItem('mock:console')`. No private snapshot or
subscription payload is persisted in browser storage or a public PWA cache.

## Release checklist

1. Review the PR against current main, including any overlapping token label,
   PWA test and README edits. GitHub Actions runs on PRs and pushes to main.
   Check contracts, infra lint, Python folder jobs and web. The web job uses
   Node 20 and `make -C web test` (npm ci, npm test, npm run build).
   Check branch protection in GitHub for the enforced subset.
2. In Amplify Hosting verify the connected repository, intended branch,
   automatic build setting and stage overrides. There is no versioned Amplify
   build spec here. Keep the full checkout (including contracts), run
   `cd web && npm ci && npm run build` from the repo root with Node 20.19+
   or 22.12+, publish web/dist, and verify SPA rewrites for deep links
   without rewriting assets or API requests.
3. Supply VITE_API_URL from core ApiUrl including stage (omit only with
   same-origin API routing). Production always uses live transport.
   Supply the four public map/feed settings documented above together
   from the same shared stage. Use the browser-restricted Location key
   value, never its ARN, an AppSync key, an AWS secret or a user token.
   Confirm resource, action and allowed origin restrictions with the owner.
   Use the standard matching AppSync regional endpoints, without query
   strings. Check the build log for configured map and live feed. A missing
   or invalid pair keeps list or polling mode. Changing settings requires
   a rebuild. All VITE_ inputs are public.
4. Obtain approval before push, merge or deployment. If automatic builds
   are enabled for the target branch monitor its job after merge. Otherwise
   the owner must trigger a build for the approved revision. Verify the
   revision and stage, reload with the new worker and check both languages,
   public reads, staff roles, map tiles, subscription acknowledgement and
   an existing incoming event. Check API CORS and any CSP for HTTPS, WSS,
   map workers and Cognito. Avoid recording tokens, request contents or keys.

For AI-7 set VITE_AGENT_ASK_URL to the full AgentAskUrl output of the
matching agent stack (regional HTTPS API Gateway URL ending in /agent/ask).
This separate service is documented in services/ai/README.md on main.
Only the current question and staff authorization are sent, never the
dashboard or history. The last 20 exchanges stay in component memory.
Without this URL or in mock mode the panel shows an unavailable message.
