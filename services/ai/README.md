# services/ai: language, voice and duplicates (Venkatesh)

| Lambda (`<name>-<stage>`) | Task | In → out (`garmahat_contracts.ai`) |
|---|---|---|
| `garmahat-ai-voice-food` | AI-4 | `VoiceFoodRequest` → `FoodLotDraft` (Transcribe hi-IN, then extraction) |
| `garmahat-ai-tts` | AI-4 | `TtsRequest` → `TtsResponse` (Polly Kajal, neural, `media/tts/*.mp3`) |
| `garmahat-ai-report` | AI-5 | `ReportRequest` → `ReportText` (every number checked; template after two misses) |
| `garmahat-ai-dedup` | AI-3 | `DedupRequest` → `DedupResponse` (150 m / 45 min from the Cases table, image similarity in S3 Vectors) |

Aditya's Lambdas (item check, triage, blur, replay cache) live next to these in the same folder.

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

## Run
```sh
make -C services/ai test                     # ruff, mypy --strict, pytest (what CI runs)
make -C services/ai deploy STAGE=dev PARAMS="VectorBucket=<s3 vectors bucket>"
make -C services/ai eval-voice | eval-dedup  # golden sets in eval/golden/
```
Verified on the `dev` stage (19 Dec): each Lambda answered core's `AiClient`-shaped call with a
contract-valid response (voice 15 s, tts 3 s, report 9 s, dedup 2 s).
