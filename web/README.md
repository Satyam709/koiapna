# Garmahat web

Use Node 20.19+ or 22.12+ and run these commands from web/. The checkout must
include the sibling contracts/ts and contracts/fixtures directories.

- `npm ci` installs the locked dependencies.
- `npm run dev:mock` forces MSW for health and the five Give Warmth operations.
- `npm run dev` defaults to mocks. For live development set VITE_API=live
  and VITE_API_URL in .env.local. The URL defaults to same origin.
- `npm test` runs Vitest. `npm run build` type-checks and builds the live PWA.
- `PLAYWRIGHT_BROWSERS_PATH=0 npx playwright install chromium --only-shell` then `npm run e2e:mock`
  runs the 360px browser tests.
- `npm run preview` serves the production build. Use a different origin
  from the development server so service worker scopes stay separate.

Import api from src/lib/api.ts. Create one send function with api.postAction()
per submission and reuse it with the same path and body for retries. For a
persisted action pass its saved UUID to api.postAction(key). Never reuse a key
for a new submission. Request paths and bodies come from contracts/ts/api.d.ts.

Production caches static shell assets only. Live API requests require connectivity.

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
only. Live links use the response's DUSIB contacts. A recorded tap confirms
neither a completed conversation nor that assistance is on the way.

The frontend deep link for the 60-minute SMS is
`/street-report/:caseId/followup` (for example `/street-report/cas_01/followup`).
The SMS producer must use this route and the host must serve the SPA on deep
links. The frontend does not send SMS. Mock results link directly to the question.
