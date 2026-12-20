# TODO

## Before submission
- [ ] Decide whether to rename the project: other repos already use "Garmahat". The name appears in about 115 files, the Python packages and every AWS resource. Cheapest option: change only the public name (web app, README, docs, diagram) and keep the internal names.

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
- [x] Switch core to `AiMode=live`. To go back: `make -C services/core deploy STAGE=dev PARAMS="AiMode=fake"`.
- [ ] Redeploy dev for the 20 Dec fixes: the assistant (`make -C services/ai deploy-agent`, #12), core (`make -C services/core deploy`, `AiMode=live`) and then the dashboard (`make deploy-dashboard`, both #30).
- [ ] Load the real shelter seed (`make -C data seed ENV=dev`, #29) instead of the fixtures. It overwrites the orgs, stock, vans and needs on dev, so agree on a time first.
- [ ] Check the 20 shelter pins by hand and fill in `data/CREDITS.md` before seeding the `demo` stage.
- [ ] Deploy the `demo` stage: `TimeScale=20 WeatherTempC=4 AiMode=cache`.

## Replay without live AI (#13)
- [x] Save only what the AI produced and never go live in cache mode: triage (#21, Aditya), dedup, voice, report and tts (#22, Satyam).
- [ ] Replay photos (Venkatesh, in #7): the replay sends `blanket.jpg` for all 60 street reports. Give each report a synthetic street photo, and a repeat the photo of its original. #20 has AI-generated ones; leave out the child-size ones, because a child alerts the team on every replay.
- [ ] Record the AI answers on the demo stage, then switch both AI stacks to `cache`: steps in `services/ai/README.md`.

## AI key (before the demo)
- [x] Gemini rate limit: both AI stacks on dev use OpenRouter (#14), with the key in the SSM SecureString `/garmahat/openrouter_api_key` (never in git).
- [ ] Raise the OpenRouter key's $4 limit before judging. At the limit, photos go to manual review and street photos are not stored.
- [ ] Replace the key after the event: it was shared in a chat.
- [ ] Chase AWS support for the Lambda quota (asked for 1,000 on 19 Dec). The account allows 10 Lambdas at once and a photo holds two, so about 5 uploads together fill it.

## Known limits
- [ ] Uploads over about 4.5 MB get AWS's own 413 text with no CORS header, so a browser sees a network error. Harmless while the web app compresses photos to 2 MB.
- [ ] Home pickups are saved but no van is sent, so they count as unresolved in a replay.
