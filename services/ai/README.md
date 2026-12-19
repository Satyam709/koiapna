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
two different people can match as well as one person does. Only a malformed request raises. `AI_MODE=cache` serves the replay cache first.

## Models: swappable
The account cannot call Bedrock yet (quota 0, support case open), so models sit behind settings:

| Setting | Now | When Bedrock is granted |
|---|---|---|
| `AI_PROVIDER` (text, photos) | `gemini`: Google AI Studio free tier, `gemini-3.5-flash-lite` then `gemini-3.1-flash-lite` | `bedrock` (Nova) |
| `EMBED_PROVIDER` (dedup) | `gemini`: describe the blurred photo, embed the description | `titan` (Titan Multimodal) |

Rules-based logic is the last resort if the provider errors. For voice, the rules parser always
decides portions and cooking time when it found them (models miscounted both on live audio).

The Gemini key lives in SSM (`/garmahat/gemini_api_key`, SecureString), never in git. Free-tier
inputs may be used by Google, so only blurred photos and no personal data are ever sent.

## Run
```sh
make -C services/ai test                     # ruff, mypy --strict, pytest (what CI runs)
make -C services/ai deploy STAGE=dev PARAMS="VectorBucket=<s3 vectors bucket>"
make -C services/ai eval-voice | eval-dedup  # golden sets in eval/golden/
```
Verified on the `dev` stage (19 Dec): each Lambda answered core's `AiClient`-shaped call with a
contract-valid response (voice 15 s, tts 3 s, report 9 s, dedup 2 s).
