"""AI-4 Hindi voice in and out.

    transcribe_hi(audio_key) -> str            Transcribe hi-IN, batch, on the raw upload
    extract_food(transcript) -> FoodLotDraft   Gemini or Nova (AI_PROVIDER), rules as last resort
    speak_hi(text) -> audio_key                Polly Kajal, neural, MP3 in the media bucket

Every draft has ``to_confirm=True``: the donor checks it; nothing is submitted automatically.
Fields that could not be read stay ``None`` and are listed in ``missing``; nothing is guessed.
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from garmahat_contracts.ai import FoodLotDraft
from garmahat_contracts.enums import Storage

from .cache import cache_mode
from .food_parser import DISHES, parse_food
from .llm import LlmUnavailable, extract_json

IST = ZoneInfo("Asia/Kolkata")
DRAFT_FIELDS = ["dishes", "portions", "veg", "cooked_at", "storage"]
RULES_WIN = {"portions", "cooked_at"}
MEDIA_FORMATS = {"mp3", "mp4", "wav", "flac", "ogg", "amr", "webm", "m4a"}
POLLY_MAX_CHARS = 3000
TTS_PREFIX = "media/tts/"
TRANSCRIPT_PREFIX = "raw/transcripts/"  # the raw bucket deletes everything after a day


class VoiceError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


# --------------------------------------------------------------------------- voice in
def transcribe_hi(
    audio_key: str,
    *,
    bucket: str,
    transcribe: Any,
    s3: Any,
    timeout_s: float = 20,
    poll_s: float = 1.0,
    sleep: Any = time.sleep,
) -> str:
    """Run a hi-IN batch job on s3://bucket/audio_key and return the transcript text.

    ``timeout_s`` keeps the whole Lambda inside core's 25 s budget for this call."""
    ext = audio_key.rsplit(".", 1)[-1].lower() if "." in audio_key else ""
    if ext not in MEDIA_FORMATS:
        raise VoiceError("UNSUPPORTED_AUDIO", f"audio must be one of {sorted(MEDIA_FORMATS)}")
    job = f"garmahat-{uuid.uuid4().hex[:20]}"
    out_key = f"{TRANSCRIPT_PREFIX}{job}.json"
    transcribe.start_transcription_job(
        TranscriptionJobName=job,
        LanguageCode="hi-IN",
        MediaFormat=ext,
        Media={"MediaFileUri": f"s3://{bucket}/{audio_key}"},
        OutputBucketName=bucket,
        OutputKey=out_key,
    )
    deadline = time.monotonic() + timeout_s
    while True:
        status = transcribe.get_transcription_job(TranscriptionJobName=job)["TranscriptionJob"]
        state = status["TranscriptionJobStatus"]
        if state == "COMPLETED":
            break
        if state == "FAILED":
            raise VoiceError("TRANSCRIBE_FAILED", status.get("FailureReason", "job failed"))
        if time.monotonic() >= deadline:
            raise VoiceError("TRANSCRIBE_TIMEOUT", "transcription took too long")
        sleep(poll_s)
    body = s3.get_object(Bucket=bucket, Key=out_key)["Body"].read()
    transcripts = json.loads(body)["results"]["transcripts"]
    return " ".join(t["transcript"] for t in transcripts).strip()


# --------------------------------------------------------------------------- extraction
FOOD_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "dishes": {"type": "array", "items": {"type": "string"}},
        "portions": {"type": ["integer", "null"]},
        "veg": {"type": ["boolean", "null"]},
        "cooked_time": {"type": ["string", "null"], "description": "HH:MM 24h IST, or null"},
        "storage": {"type": ["string", "null"], "enum": ["hot_held", "room_temp", "chilled", None]},
    },
    "required": ["dishes", "portions", "veg", "cooked_time", "storage"],
}
FOOD_SYSTEM = (
    "You read a Delhi caterer's voice note (Hindi or Hinglish) offering surplus food. "
    "Extract only what is said. Use English dish names in lower case. portions = number of "
    "people it can feed if said, else null. cooked_time = when it was cooked, 24h, else null. "
    "Never guess: use null for anything not said. Known dishes: " + ", ".join(DISHES)
)


def _model_food(transcript: str, now: datetime, client: Any) -> dict[str, Any]:
    data, _provider = extract_json(
        system=FOOD_SYSTEM,
        user=f"Voice note transcript:\n{transcript}",
        tool_name="food_offer",
        schema=FOOD_SCHEMA,
        bedrock_client=client,
    )
    out: dict[str, Any] = {}
    dishes = [str(d).strip().lower() for d in data.get("dishes") or [] if str(d).strip()]
    out["dishes"] = list(dict.fromkeys(dishes))
    portions = data.get("portions")
    out["portions"] = portions if isinstance(portions, int) and 0 < portions <= 5000 else None
    out["veg"] = data.get("veg") if isinstance(data.get("veg"), bool) else None
    storage = data.get("storage")
    out["storage"] = Storage(storage) if storage in {s.value for s in Storage} else None
    out["cooked_at"] = None
    raw_time = data.get("cooked_time")
    if isinstance(raw_time, str) and len(raw_time) == 5 and raw_time[2] == ":":
        try:
            when = now.replace(hour=int(raw_time[:2]), minute=int(raw_time[3:]), second=0, microsecond=0)
            if when > now:
                when -= timedelta(days=1)
            if now - when <= timedelta(hours=12):  # older than that is not a believable answer
                out["cooked_at"] = when
        except ValueError:
            pass
    if not out["dishes"]:
        raise LlmUnavailable("model found no dishes")
    return out


def extract_food(transcript: str, *, draft_id: str, now: datetime | None = None, bedrock: Any = None) -> FoodLotDraft:
    """The model leads on dishes, veg and storage; the rules parser fills what it left empty.
    For portions and cooking time the rules win whenever they found a value: their unit logic
    (pots, pieces, people) and AM/PM logic are explicit, and models got both wrong on live audio
    ("दो देग ... दो सौ रोटी" -> 2 portions; "9 baje" -> 09:00)."""
    now_ist = (now or datetime.now(UTC)).astimezone(IST)
    rules = parse_food(transcript, now_ist)
    fields: dict[str, Any] = {
        "dishes": rules.dishes,
        "portions": rules.portions,
        "veg": rules.veg,
        "cooked_at": rules.cooked_at,
        "storage": rules.storage,
    }
    if transcript.strip():
        try:
            for key, value in _model_food(transcript, now_ist, bedrock).items():
                if key in RULES_WIN and fields[key] is not None:
                    continue
                if value is not None and value != []:
                    fields[key] = value
        except LlmUnavailable:
            pass
    return FoodLotDraft(
        draft_id=draft_id,
        transcript=transcript,
        missing=[k for k in DRAFT_FIELDS if fields[k] is None or fields[k] == []],
        to_confirm=True,
        **fields,
    )


def empty_draft(draft_id: str, transcript: str = "") -> FoodLotDraft:
    """What the donor sees when the audio could not be read: the typed form."""
    return FoodLotDraft(
        draft_id=draft_id,
        transcript=transcript,
        dishes=[],
        portions=None,
        veg=None,
        cooked_at=None,
        storage=None,
        missing=list(DRAFT_FIELDS),
        to_confirm=True,
    )


# --------------------------------------------------------------------------- voice out
def speak_hi(text: str, *, bucket: str, polly: Any, s3: Any) -> str:
    """Hindi speech with Polly Kajal (neural). Same text -> same key, generated once."""
    text = text.strip()
    if not text:
        raise VoiceError("EMPTY_TEXT", "text_hi is empty")
    if len(text) > POLLY_MAX_CHARS:
        raise VoiceError("TEXT_TOO_LONG", f"text_hi is over {POLLY_MAX_CHARS} characters")
    key = f"{TTS_PREFIX}{hashlib.sha256(text.encode()).hexdigest()[:32]}.mp3"
    try:
        s3.head_object(Bucket=bucket, Key=key)
        return key
    except Exception:  # not there yet
        pass
    if cache_mode():  # the replay plays saved speech only
        raise VoiceError("NOT_CACHED", "AI_MODE=cache and this text was never recorded")
    audio = polly.synthesize_speech(
        Engine="neural", VoiceId="Kajal", LanguageCode="hi-IN", OutputFormat="mp3", Text=text
    )
    s3.put_object(Bucket=bucket, Key=key, Body=audio["AudioStream"].read(), ContentType="audio/mpeg")
    return key
