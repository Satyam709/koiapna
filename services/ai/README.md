# services/ai: language, voice, duplicates and the coordinator assistant (Venkatesh)

| Lambda (`<name>-<stage>`) | Task | In → out (`garmahat_contracts.ai`) |
|---|---|---|
| `garmahat-ai-voice-food` | AI-4 | `VoiceFoodRequest` → `FoodLotDraft` (Transcribe hi-IN, then extraction) |
| `garmahat-ai-tts` | AI-4 | `TtsRequest` → `TtsResponse` (Polly Kajal, neural, `media/tts/*.mp3`) |
| `garmahat-ai-report` | AI-5 | `ReportRequest` → `ReportText` (every number checked; template after two misses) |
| `garmahat-ai-dedup` | AI-3 | `DedupRequest` → `DedupResponse` (150 m / 45 min from the Cases table, image similarity in S3 Vectors) |
| `garmahat-ai-agent` | AI-7 | `POST /agent/ask {question}` → `{answer, tools_used, source}` (Strands agent, own stack) |

Aditya's Lambdas (item check, triage, blur, replay cache) live next to these in the same folder.

## AI-7 coordinator assistant
A Strands agent the night desk can ask in Hindi or English: "which shelters have no food tonight?",
"is any food about to go to waste?", "which reports have nobody on the way?", "how many blankets so far?".

- **Read-only by construction.** Its only client (`coordinator.ReadOnlyApi`) has a `get` method and
  nothing else, over `GET /map/state` and `GET /metrics/night`. Asked to assign or claim, it says to
  use the console.
- **The coordinator's own login.** `/agent/ask` sits behind an HTTP API with a JWT authorizer on the
  shared user pool and web client; the handler allows only the `coordinator` and `admin` groups and
  passes the caller's ID token on to core. No service account or stored password.
- **Tools:** `list_open_needs`, `list_uncovered_cases` (highest risk first), `shelters_without_food_tonight`,
  `food_at_risk`, `get_metrics` (any night, by `night_of`). One `/map/state` read per question. Exact
  positions of people sleeping outside never reach the model: a report is its case id, risk and score.
- **Model:** OpenRouter, like the other AI stacks: Strands `OpenAIModel` with `OPENROUTER_MODELS` in
  order and `data_collection: deny`. Tool calls were checked with each model in the default list
  (`mistral-5-nano`, `gemini-3.5-flash-lite`): 2.5-3.6 s, English and Hindi. `AI_PROVIDER=bedrock`
  switches to Nova. If the model fails, the food, food-at-risk and uncovered-report questions are
  answered straight from the tools; anything else gets "unavailable", never a guess.
- Its own stack (`garmahat-ai-agent-<stage>`): Strands and its SDKs are large, and the language
  Lambdas stay small.
- **Replay cache:** with `AiMode=cache` (the demo stage) it never calls a model, like the other AI
  Lambdas: `provider()` is `rules`, so the food, food-at-risk and uncovered-report questions are
  answered from the tools and anything else gets "unavailable". There is nothing to record: it
  only reads live data.

```sh
make -C services/ai deploy-agent STAGE=dev CORE_API_URL=https://<core api id>.execute-api.ap-southeast-2.amazonaws.com/dev
curl -X POST "$AGENT_ASK_URL" -H "Authorization: Bearer $ID_TOKEN" -d '{"question":"आज रात किन शेल्टर में खाना नहीं है?"}'
```

## Failure rule
An AI service failing never fails the call: voice returns an empty draft (the typed form), the
report falls back to the template, dedup falls back to distance and time ("possible", never
"merge"). With `EMBED_PROVIDER=gemini` dedup never merges either: it compares descriptions, and
two different people can match as well as one person does. Only a malformed request raises (and tts,
which has no fallback answer: core then sends the text message without audio).

## Replay cache (`AI_MODE`)
"Replay a cold night" must make **no live AI call** and still show what the AI really saw
([#13](https://github.com/Satyam709/garmahat/issues/13)). `AI_MODE` is the `AiMode` stack parameter:

| `AI_MODE` | Saved answer exists | No saved answer |
|---|---|---|
| `live` (default) | not read | calls the AI, saves nothing |
| `record` | used | calls the AI and saves the answer (never a fallback) |
| `cache` | used | **fallback, never a live call** |

Only what the AI produced is saved, under a key made only of what it was given (`cache.py`):

| Lambda | Key | Saved | Worked out fresh | Miss in `cache` mode |
|---|---|---|---|---|
| dedup | `embed`: sha256 of the blurred photo + vector index name | the photo's vector | nearby cases, similarity, verdict | distance and time only (`possible`) |
| voice-food | `voice_food`: `audio_key` | the transcript | the draft, by the rules parser (cooking time counts from now) | empty draft (the typed form) |
| report | `report`: the metrics | the text | | template |
| tts | sha256 of the text (`media/tts/`) | the mp3 | | raises: the message goes out without audio |

In `cache` mode `provider()` is always `rules`, so anything that asks it (the coordinator assistant too)
stays off the models. Item check, triage and blur follow the same rules in `services/ai-vision`.

**Record for the demo.** Do it on the demo stage: saved triage answers point to blurred photos in that
stage's media bucket. Needs the replay ([#7](https://github.com/Satyam709/garmahat/pull/7)) merged, with street photos.

1. Deploy both stacks in record mode:
   ```sh
   make -C services/ai deploy STAGE=demo PARAMS="VectorBucket=<bucket> AiMode=record AiProvider=openrouter EmbedProvider=openrouter"
   make -C services/ai-vision deploy STAGE=demo AI_MODE=record AI_PROVIDER=openrouter RAW_BUCKET=<demo raw> MEDIA_BUCKET=<demo media> CACHE_BUCKET=<demo cache>
   ```
2. Run the replay. Run it again until `aws s3 ls --recursive s3://<demo cache>` stops growing: answers lost
   to a rate limit (429) are not saved, so the next run fills the gaps.
3. Deploy both again with `AiMode=cache` / `AI_MODE=cache`, same other parameters.
4. Run the replay twice and check that the dedup Lambda logs no `replay cache miss`, triage logs no
   `cache_miss`, and the reports show photos.

Record again after changing a model, a prompt or a replay photo.

## Models: swappable
The account cannot call Bedrock yet (quota 0, support case open), so models sit behind settings:

| Setting | Now | When Bedrock is granted |
|---|---|---|
| `AI_PROVIDER` (text, photos) | `openrouter` (below). Backup: `gemini`, Google AI Studio free tier, `gemini-3.5-flash-lite` then `gemini-3.1-flash-lite` | `bedrock` (Nova) |
| `EMBED_PROVIDER` (dedup) | `openrouter`: describe the blurred photo, embed the description. Backup: `gemini`, same method | `titan` (Titan Multimodal) |

Rules-based logic is the last resort if the provider errors. For voice, the rules parser always
decides portions and cooking time when it found them (models miscounted both on live audio).

The Gemini key lives in SSM (`/garmahat/gemini_api_key`, SecureString), never in git. Free-tier
inputs may be used by Google, so only blurred photos and no personal data are ever sent.

### OpenRouter
The default for text, photos and embeddings. To go back to Gemini, deploy with `AiProvider=gemini EmbedProvider=gemini`.
A stack that already exists keeps its old provider until you pass the new one, so name both when you redeploy it:
- **Key:** SSM SecureString `/garmahat/openrouter_api_key`, or `OPENROUTER_API_KEY` locally.
- **Default:** `mistral-5-nano`, then `gemini-3.5-flash-lite`. On 20 Dec 2026 it was about 5 times cheaper for text, named
  every dish in 8 voice notes, and passed the number check on every report (3 runs).
- **Models:** `OPENROUTER_MODELS`, comma-separated. OpenRouter tries them in order when one is down or rate limited.
  They must read images, because dedup describes photos with them. Check a cheaper one with `make eval-voice eval-dedup`.
- **Thinking:** `OPENROUTER_REASONING` (default `minimal`). Dedup has 6 s, so avoid models that think for long.
- **Privacy:** every request sets `data_collection: deny`, so it only goes to hosts that don't keep our data.

```sh
make -C services/ai deploy STAGE=dev PARAMS="VectorBucket=<bucket> AiProvider=openrouter EmbedProvider=openrouter"
```

## Voice eval (20 Dec, 5 team recordings, AWS Transcribe hi-IN + OpenRouter)
`eval/run_eval.py voice`, labels in `eval/golden/voice_labels.csv`. The recordings are a teammate's voice, so they
stay out of git: record your own five from the sentences below (file names as in the CSV) to re-run it.

| File | Said | Transcribe heard | Dishes and portions |
|---|---|---|---|
| voice_01 | दाल चावल है, चालीस लोगों का खाना, सात बजे बना है | दाल चावल है । 40 लोग का खाना 7:00 बना है | ✅ dal, rice, 40 |
| voice_02 | दो देग राजमा चावल, आठ बजे बनाया, गरम है | **दूध एक** राजमा चावल 8:00 बना है गरम है | ❌ portions blank ("दो देग" heard as "दूध एक") |
| voice_03 | छोले पूरी, साठ प्लेट, रात आठ बजे बने हैं | **फले** पूरी **7** प्लेट रात 8:00 बना है | ❌ puri only, **7** portions (साठ 60 heard as 7) |
| voice_04 | वेज बिरयानी और रायता, पचास लोगों के लिए, सात बजे बनी | …वेज बिरयानी और रहता है 50 लोगों के लिए… | ✅ veg biryani, raita, 50 |
| voice_05 | कढ़ी चावल, डेढ़ सौ लोगों का, आठ बजे बना, गरम रखा है | कढ़ी चावल 150 लोगों का 8:00 बना है | ✅ kadhi, rice, 150 |

**3 of 5** (target 5 of 5); cooking time right in all 5. Both misses are speech recognition, not the parser: each
sentence parses correctly from its exact text. They were not patched into the parser, so it isn't tuned to these
five. साठ (60) vs सात (7) gives a wrong number rather than a blank, which is why every voice draft is shown to the
donor to confirm and is never submitted on its own.

## Dedup eval (20 Dec, OpenRouter, 20 model calls)
`eval/run_eval.py dedup --pairs ... --max-calls 20` on 10 of the 23 golden pairs (`eval/golden/dedup_pairs.csv`).
Each photo pair costs 4 calls (describe + embed, twice); pairs outside 150 m / 45 min are scored with no call.

| Pairs | Result |
|---|---|
| 5 outside the window (`same02/06/08`, `diff02/08`) | all `none`: time and distance decide, 0 calls |
| 5 hard photo pairs (`same01`, `same04`, `diff03`, `diff06`, `diff09`) | all `possible`, similarity 0.90–0.95 |

**0 false merges (precision 1.00), 0 merges outside the window.** But the description embedding does not separate
lookalikes: the adult-vs-child trap (`diff06`, 0.95) scored above both real same-person pairs (0.91–0.92). So it
never auto-merges, which is the designed safe outcome: every nearby report goes to a person as `possible`. A real
image embedding (Titan Multimodal, once Bedrock is enabled) is needed for `merge` to mean anything.

## Run
```sh
make -C services/ai test                     # ruff, mypy --strict, pytest (what CI runs)
make -C services/ai deploy STAGE=dev PARAMS="VectorBucket=<s3 vectors bucket>"
make -C services/ai eval-voice | eval-dedup  # golden sets in eval/golden/
```
Verified on the `dev` stage (19 Dec): each Lambda answered core's `AiClient`-shaped call with a
contract-valid response (voice 15 s, tts 3 s, report 9 s, dedup 2 s).
