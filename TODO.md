# TODO

## Food safety
- [ ] Check the safe times against FSSAI Schedule 1, then update `WINDOWS` in `services/core/garmahat_core/food.py`. Placeholders now: hot 4 h, room temperature 2 h, chilled 12 h. Don't claim FSSAI compliance until this is done.

## Contract gap
- [ ] Allow `picked -> expired` in `contracts/garmahat_contracts/rules.py` (needs every affected owner's approval). The server already does this when food goes unsafe on the van; the contract only lists `picked -> delivered`.
- [ ] Web (Jayant): handle a picked-up task becoming `expired`, e.g. "Food is no longer safe, don't deliver".
- [ ] Replay (Venkatesh): expect the same transition.

## AWS (dev stage, `ap-southeast-2`; the account's policy blocks the other regions we tried, us-east-1 included)
- [x] `make deploy-shared STAGE=dev`
- [x] `make -C services/core deploy STAGE=dev PARAMS="AiMode=fake"`
- [x] `make -C services/core seed STAGE=dev` (fixture data and test logins)
- [x] Check permissions, API speed (p90 383 ms over 175 calls) and the live map feed (median 0.7 s, max 1.3 s).
- [ ] Screenshot the Step Functions graph for the video: an execution of `garmahat-task-dev` that shows offer, timeout, next van, claim, deliver.
- [ ] Set a spending alert. The $10 billing alarm only works in us-east-1, so it was not created.
- [ ] Put team phones on the SMS allow-list and verify them in the SNS sandbox (`PARAMS="SmsAllowList=..."` on `deploy-shared`). Nothing is sent until then.
- [ ] Verify an SES sender, then redeploy core with `SenderEmail=...`. Donor emails are skipped until then.
- [ ] Switch to `AiMode=live` once all the `garmahat-ai-*-dev` functions exist (Aditya, Venkatesh).
- [ ] Load the real shelter seed (Aditya, OPS-2) instead of the fixtures.
- [ ] Deploy the `demo` stage: `TimeScale=20 WeatherTempC=4 AiMode=cache`.

## Replay without live AI (#13)
- [x] Save only what the AI produced and never go live in cache mode: triage (#21, Aditya), dedup, voice, report and tts (#22, Satyam).
- [ ] Replay photos (Venkatesh, in #7): the replay sends `blanket.jpg` for all 60 street reports. Give each report a synthetic street photo, and a repeat the photo of its original. #20 has AI-generated ones; leave out the child-size ones, because a child alerts the team on every replay.
- [ ] Record the AI answers on the demo stage, then switch both AI stacks to `cache`: steps in `services/ai/README.md`.

## AI key (before the demo)
- [ ] Fix the Gemini rate limit: all the AI Lambdas share one key (`/garmahat/gemini_api_key`), and a burst of calls gets HTTP 429. Triage then stores no photo and flags the case for review.
  - Plan: use Satyam's paid OpenRouter key, in its own SSM SecureString (never in git). It isn't a drop-in swap: `services/ai-vision/garmahat_vision/gemini.py` and `services/ai/garmahat_ai/llm.py` call Google's API directly, so each needs an OpenRouter provider. Check face boxes again after switching (`make -C services/ai-vision test-live`).
  - Image embeddings (`services/ai/garmahat_ai/embeddings.py`) also call Google directly: move them too, or keep the Gemini key for them.
  - Don't put several comma-separated keys in the shared parameter: `ai-vision` accepts a list, `services/ai` doesn't.
- [ ] Until then, check that the Gemini key's project has billing: Google may use free-tier photos to improve its products.

## Known limits
- [ ] Uploads over about 4.5 MB get AWS's own 413 text with no CORS header, so a browser sees a network error. Harmless while the web app compresses photos to 2 MB.
- [ ] Home pickups are saved but no van is sent, so they count as unresolved in a replay.
