"""AI Lambda contracts (team plan section 2.4).

Every AI function is a separate Lambda, invoked synchronously with JSON in and
JSON out. Images and audio travel as S3 keys, never as bytes. Core calls them
through ``AiClient`` (one method per Lambda); ``FakeAiClient`` returns the
fixtures named in ``fixtures.py``.

Failure rule: an AI service failing or throttling is **not** an error. The
Lambda returns a valid response with ``needs_review`` set (item check, triage)
or a ``none``/``possible`` verdict (dedup). A Lambda only raises for a bad
request (missing object, malformed input); core treats that as "AI unavailable"
and applies the same fallback.
"""

from __future__ import annotations

import hashlib
import json
from typing import Annotated, Any, Final

from pydantic import BaseModel, Field

from .common import CaseId, ContractModel, DraftId, Lat, Lng, NonEmptyStr, S3Key, UtcDateTime
from .enums import DedupVerdict, Storage
from .models import ItemDecision, ItemFacts, NightMetrics, TriageResult

LAMBDA_NAMES: Final = {
    "item_check": "garmahat-ai-item-check",
    "triage": "garmahat-ai-triage",
    "blur": "garmahat-ai-blur",
    "dedup": "garmahat-ai-dedup",
    "voice_food": "garmahat-ai-voice-food",
    "tts": "garmahat-ai-tts",
    "report": "garmahat-ai-report",
}
"""Base names. The deployed name is ``<base>-<stage>``, e.g. ``garmahat-ai-triage-dev``."""


# --------------------------------------------------------------------------- item check (Aditya, AI-1)
class ItemCheckRequest(ContractModel):
    image_key: S3Key


class ItemCheckResult(ContractModel):
    facts: ItemFacts | None
    decision: ItemDecision


# --------------------------------------------------------------------------- triage + blur (Aditya, AI-2)
class TriageRequest(ContractModel):
    image_key: S3Key = Field(description="Raw upload in the raw bucket. Never leaves the Lambda.")
    lat: Lat
    lng: Lng
    at: UtcDateTime
    temp_c: float
    wind_kmh: float = Field(ge=0)


class TriageResponse(ContractModel):
    blurred_key: S3Key | None = Field(description="Face-blurred copy in the media bucket; None if blurring failed.")
    faces_blurred: int = Field(ge=0)
    triage: TriageResult


class BlurRequest(ContractModel):
    """Blur faces in any photo (delivery proof). Same code path as triage."""

    image_key: S3Key


class BlurResponse(ContractModel):
    blurred_key: S3Key
    faces_blurred: int = Field(ge=0)


# --------------------------------------------------------------------------- dedup (Venkatesh, AI-3)
class DedupRequest(ContractModel):
    case_id: CaseId
    blurred_key: S3Key | None
    lat: Lat
    lng: Lng
    at: UtcDateTime


class DedupResponse(ContractModel):
    match_case_id: CaseId | None
    similarity: float = Field(ge=0.0, le=1.0)
    verdict: DedupVerdict


# --------------------------------------------------------------------------- voice (Venkatesh, AI-4)
class VoiceFoodRequest(ContractModel):
    audio_key: S3Key


class FoodLotDraft(ContractModel):
    """Fields extracted from a Hindi voice note. Always shown to the donor to confirm."""

    draft_id: DraftId
    transcript: str
    dishes: list[NonEmptyStr]
    portions: Annotated[int, Field(ge=1)] | None
    veg: bool | None
    cooked_at: UtcDateTime | None
    storage: Storage | None
    missing: list[str] = Field(description="Field names the donor still has to fill in.")
    to_confirm: bool = Field(description="Always true: drafts are never submitted automatically.")


class TtsRequest(ContractModel):
    text_hi: NonEmptyStr


class TtsResponse(ContractModel):
    audio_key: S3Key = Field(description="MP3 in the media bucket (Polly, voice Kajal, neural).")


# --------------------------------------------------------------------------- morning report (Venkatesh, AI-5)
class ReportRequest(ContractModel):
    metrics: NightMetrics


class ReportText(ContractModel):
    text_en: str
    text_hi: str
    used_template: bool = Field(description="True when the model's numbers failed verification twice.")


# --------------------------------------------------------------------------- replay cache (Aditya, AI-6)
def ai_cache_key(kind: str, request: BaseModel | dict[str, Any]) -> str:
    """Stable key for the replay AI cache: ``<kind>/<sha256 of canonical JSON>``.

    Everyone computes keys with this function. Pass **only what the AI is given**
    (a photo's key or hash), as a dict when the Lambda request holds more than that.
    Never pass case ids, times, weather or positions: core sets them anew on every
    run, so a key that contains them never hits. For the same reason save only what
    the AI produced, and work out scores, matches and times again on every run.
    """
    data = request.model_dump(mode="json") if isinstance(request, BaseModel) else request
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return f"{kind}/{hashlib.sha256(canonical.encode()).hexdigest()}"
