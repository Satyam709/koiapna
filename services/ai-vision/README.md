# services/ai-vision: item check, triage, blur and replay cache (Aditya: AI-1, AI-2, AI-6)

Kept apart from `services/ai/` (Venkatesh), which has its own `garmahat_ai` package, template and stack.
Team stack: `garmahat-ai-vision-dev` (`make deploy`), which creates the names core calls.

| Lambda | In | Out |
|---|---|---|
| `garmahat-ai-item-check-<stage>` | `ItemCheckRequest` | `ItemCheckResult` |
| `garmahat-ai-triage-<stage>` | `TriageRequest` | `TriageResponse` (`blurred_key` null when not stored, `faces_blurred`) |
| `garmahat-ai-blur-<stage>` | `BlurRequest` (delivery proof) | `BlurResponse`; raises when faces can't be blurred (nothing stored) |

Models are the team contract, `garmahat_contracts/ai.py`. Checked end to end against the deployed stack
by calling each function exactly as core's `LambdaAiClient._call` does: every answer validated.

The AI returns **facts only**. `item_rules.py` and `risk_rules.py` make every decision and give the reasons.

## AI provider: OpenRouter, Gemini, or Nova + Rekognition (`AI_PROVIDER`)

On the team account Bedrock answers "Operation not allowed" (both regions) and us-east-1 is blocked by an
org policy, so the stacks run with `AI_PROVIDER=openrouter` in **ap-southeast-2**.
Gemini is the backup (`AI_PROVIDER=gemini`, `garmahat_vision/gemini.py`, plain REST). How it works, and how OpenRouter differs:

- **Photo facts** (AI-1 items, AI-2 people): same prompts, same contract models, sent as Gemini's JSON schema.
- **Face boxes** for the blur: Gemini's `box_2d` answers go through `FaceDetector`, which hands them to
  `blur.py` in Rekognition's shape, so the blur code is the same for both providers. An answer we can't
  trust (off the 0-1000 scale, a degenerate box, malformed) means the photo is **not stored**.
- **Key:** the Lambdas read the team's SSM SecureString `/garmahat/gemini_api_key` once per container (the
  same one Venkatesh's stack uses). Locally, `GEMINI_API_KEY` in `.env` (one key or several, comma-separated)
  takes precedence. A key that is rate limited (429) or can't use the model (401/403/404) moves on to the
  next; all tries share one 9 s budget per call.
- **Model:** `gemini-3.5-flash-lite`. The team key gets 404 for the 2.5 models, and "thinking" models are too
  slow (`gemini-3.5-flash` and `gemini-flash-latest` timed out, `gemini-3.8-flash` took 39 s).
- **Speed:** triage asks for face boxes and facts side by side, so it waits for one AI call, not two.
- **Failures** behave exactly as with Bedrock: no facts means `needs_review`; no usable face boxes means
  the photo is not stored. Under a burst, the single team key sometimes fails (rate limits): those
  photos were not stored, and all of them succeeded when retried a few seconds apart.
- **Privacy:** on Google's free tier, Google may use what you send to improve its products. Check the key's
  project has billing before sending any real street photo.
- **OpenRouter, the default** (`AI_PROVIDER=openrouter`, `garmahat_vision/openrouter.py`): any model, on its own key
  (`/garmahat/openrouter_api_key`), only on hosts that don't keep our data.
  - `OPENROUTER_MODELS`: photo facts, tried in order. Swap in cheaper ones, then run `make eval-items eval-triage`.
  - `OPENROUTER_FACE_MODELS`: face boxes. Separate because a model that orders its box corners differently
    passes our checks and leaves the face visible. Run `make test-live` before changing it.
  - Measured on 20 Dec 2026: 25 item photos (7 with drawn rips or stains), 48 street photos (44 synthetic),
    17 faces re-checked with OpenCV YuNet. Photo price is per 1,000, first run:

    | Model | Items right | Damaged accepted | People missed | Faces left visible | Price | p90 |
    |---|---|---|---|---|---|---|
    | `gemini-3.5-flash-lite` (default) | 22/25 | 1 | 0 | 0 | $0.61 | 1.8 s |
    | `gpt-6-luna` (backup, not for faces) | 22/25 | 1 | 1-3 | 2 | $0.25 | 3.4 s |
    | `mistral-5-nano` | 18/25 | 5 | 0-1 | not run | $0.12 | 2.6 s |
    | `gemma-3-4b-it` (cheapest) | 16/25 | 5 | 2 | not run | $0.02 | 2.5 s |
- **Without AWS:** `make eval-items` and `make test-live` need only `GEMINI_API_KEY`. `make eval-triage` also needs AWS credentials, because Rekognition re-checks the blur.

### Measured (2026-12-19, deployed stack `garmahat-ai-aditya-dev` and real photos)

Openly licensed Wikimedia Commons photos (none of a homeless person) and tonight's real Delhi forecast.

| Check | Result |
|---|---|
| Item decisions vs human labels | 13/14 (93%); 0 torn items accepted. The miss: a pen drawing of a shawl accepted as warm wear |
| Item check, deployed Lambda | 1.0-2.4 s (cold start +0.8 s), 156 MB |
| Triage, deployed Lambda | 2.1-4.2 s (cold start +0.8 s), 209 MB; local p50 1.8 s, p90 4.2 s |
| Faces hidden (independent check: OpenCV YuNet re-detects on the blurred photo) | 74/74 real faces. Two spots still found are in a 17th-century painting (a stone bust, a tiny painted detail) |
| 226-face crowd | refused, not stored (Rekognition stops at 100 faces: before the fix it would have stored 82 visible faces) |
| Bad input (missing photo, no key, `temp_c: "NaN"`) | 4xx error codes, no 500 |
| Logs | no raw keys, no image data, no API keys |
| Stored blurred photo | EXIF removed (0 tags) |
| `AI_MODE=record` then `cache` on the Lambda | identical answers, even after the raw photos were deleted |

`blur.PAD` is 50% of each face box (20% left 4 of 293 faces re-detectable, 50% left 0), capped at 10% of the
image side: one oversized box (Gemini once returned a 25% "face") must not blank the whole photo.

## Integration notes

1. **Contracts:** uses `../../contracts` as is. `make build` copies `garmahat_contracts` in for the
   Lambda package (SAM packages only this folder) and removes it after.
2. **Errors:** bad input returns `{"error": {"code", "message"}}` (`BAD_REQUEST`, `NOT_AN_IMAGE`,
   `IMAGE_TOO_LARGE`, `IMAGE_NOT_FOUND`) instead of raising. `LambdaAiClient` rejects it as off-contract,
   which is the same `AiUnavailable` fallback a raise would give, and it keeps user mistakes out of the
   Lambda `Errors` metric. The blur function does raise when faces can't be blurred, because
   `BlurResponse` can't say "not stored". An AI failure is never an error: the item becomes `needs_review`,
   and the report is triaged on weather and time with `needs_review: true`.
3. **Blank photos:** item check gives `reject` ("couldn't see a blanket or warm clothing") with `facts: null`.
   Triage gives `blurred_key: null` and `needs_review`. Neither calls the AI.
4. **The raw key never leaves the Lambda.** The blurred copy goes to `MEDIA_BUCKET` at
   `media/blurred/<sha256 prefix>.jpg` (the contract's `media/` prefix, so `GET /media` serves it), re-encoded without EXIF, so no phone GPS tags survive.
5. **`ItemFacts.condition` null** (the model couldn't see it) gives `needs_review`, never `accept`.
6. **Times:** `at` must carry an offset (`UtcDateTime`); a naive time is `BAD_REQUEST`. The risk rules use the
   IST hour, a fixed +05:30 offset.
7. **Time budget:** one attempt per AWS call with short timeouts; each Gemini call has a 9 s budget across
   keys and retries. Worst case is about 15 s for triage (blur and facts run side by side) and 12 s for item
   check; measured 1-5 s. `LambdaAiClient`'s 15 s read timeout for item check and triage fits; blur's 12 s is
   tight for a busy Gemini (worst case about 15 s), so consider 15 s there too.
8. **Triage input:** a non-finite `temp_c` or `wind_kmh`, a negative wind, or a missing field returns `BAD_REQUEST`.
9. **Accepted uploads:** JPEG, PNG, WebP and GIF (including iPhone MPO). Anything over 6 MB or 60 megapixels
   returns `IMAGE_TOO_LARGE`. HEIC, BMP, TIFF and corrupt files return `NOT_AN_IMAGE`. Photos under 80 px on a
   side are treated as blank.
10. **Going live:** `garmahat-ai-vision-dev` is deployed (functions `garmahat-ai-item-check-dev`,
    `garmahat-ai-triage-dev`, `garmahat-ai-blur-dev`, which core's IAM already allows). Set core's
    `AI_MODE=live` to use them. `garmahat-ai-aditya-dev` is my separate test stack.

## Notes for Jayant (web)

- Upload JPEG. iOS Safari usually converts HEIC when you use `<input type="file" accept="image/*">`. If a HEIC still arrives, re-encode it through a canvas (`canvas.toBlob(cb, "image/jpeg", 0.85)`), which also keeps the photo under 6 MB.
- `decision.message_en` and `decision.message_hi` are ready to show as they are. `triage.reasons` is English text for the coordinator console.
- `blurred_key` can be null. Show "photo not stored" instead of an image.

## AI-6 replay cache (`garmahat_vision/cache.py`)

`AI_MODE=live|record|cache` is a Lambda parameter (`AiMode`, `make deploy AI_MODE=record`).

- **Keys** are the contract's `ai_cache_key(kind, request)`: `<kind>/<sha256 of the request JSON>.json` at the
  root of the cache bucket, the same keys Venkatesh's Lambdas read. Kinds: `item_check`, `triage`, `blur`.
  Item check and blur store the full contract response; triage stores less (below).
- **record:** a saved answer is used when there is one; otherwise the AI is called and the complete answer saved.
  Fallback answers (AI down) are never saved, so recording again only fills the gaps.
- **cache:** answers come only from saved entries, **without reading S3 or calling the AI**: uploads expire
  from the raw bucket after a day, and a replay must not need them. A miss gets the outage fallback
  (`needs_review`; triage scored on weather and time; blur raises).
- **Checked on the deployed stack:** recorded three answers, deleted the three photos from the raw bucket,
  replayed in cache mode: all three answers identical.
- Item check and blur are keyed by `image_key`. **Triage saves only what the AI saw** (facts, `blurred_key`,
  `faces_blurred`), keyed by `image_key` alone: the replay can run on another night with new times and weather,
  and the risk score is worked out fresh for them (#13). Triage entries hold `blurred_key`s in the recording stage's
  media bucket, so record and replay must share **the same `MediaBucket`**.
- `aws s3 sync s3://<CacheBucket> sim/ai_cache` copies the entries into git for the simulator (`AI_CACHE_DIR`).
- `services/ai` follows the same rules: in `cache` mode neither stack ever calls the live AI (#13). How to record for the demo: `services/ai/README.md`.

## Run

**Keys:** copy `.env.example` (this folder) to `.env` and replace every `PASTE_…` value: AWS keys or `AWS_PROFILE`, the bucket names from the shared stack, and so on. `.env` is git-ignored. Every live target runs `make check-env` first, which names any value still missing and confirms the keys with `aws sts get-caller-identity`. `make test` needs no keys.

```
cp .env.example .env      # then fill it in (live targets only)
make check-env            # verifies .env and your AWS identity
make test                 # installs deps, lints, runs 140 offline tests + 1 live, AWS stubbed with botocore Stubber (98% line coverage, 100% on the rules)
make lint                 # ruff, ruff format, mypy --strict
make deploy               # garmahat-ai-vision-dev; own stack: make deploy STACK=garmahat-ai-<you>-dev STACK_SUFFIX=-<you>-dev
make eval-items           # live AWS: golden sets in eval/golden (see its README)
make eval-triage
make test-live            # blurs GARMAHAT_FACE_IMAGE, re-detects: must find no face above 90
```

## Acceptance status

| Check | Status |
|---|---|
| Rules tables, child always HIGH, reasons add up to the score, 0 torn accepted | ✅ unit tests, plus mutation checks: breaking any of these rules fails a test |
| Throttling or failure gives `needs_review` and never a 500; bad uploads give 4xx codes | ✅ unit tests: 11 image formats, corrupt files, a decompression bomb, NaN input |
| Lambda package builds with Linux wheels (`sam build`, `sam validate --lint`) | ✅ deployed and invoked on Lambda (ap-southeast-2) |
| Only `blurred_key` leaves the Lambda; no image data in logs | ✅ unit tests, and CloudWatch logs of the deployed functions checked |
| `AI_MODE=cache` replay makes 0 AI calls | ✅ unit test, and on the deployed Lambda: record, delete the raw photos, replay: identical answers, no AI call, no S3 read |
| Item agreement ≥ 85%, p90 < 5 s; 100% of faces blurred on re-detect; triage p90 < 8 s | ✅ on 14 + 17 Commons photos with Gemini (table above). ⏳ The team's golden set (own photos, consenting teammates) is still to collect: `make eval-items`, `make eval-triage` |
| Deployed to the dev stack | ✅ `garmahat-ai-vision-dev` (`garmahat-ai-*-dev`); synthetic images, answers validated as core's `LambdaAiClient` reads them, blurred objects present, item check and triage under 6 s cold |
