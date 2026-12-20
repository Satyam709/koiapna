"""Lambda entry points for Venkatesh's AI functions (contracts: ``garmahat_contracts.ai``).

Failure rule from the contracts: an AI service failing is not an error; the Lambda still returns
a valid response (an empty draft, a template report, a ``possible``/``none`` verdict). A Lambda
raises only for a bad request, and core treats that as "AI unavailable".

Env: RAW_BUCKET, MEDIA_BUCKET, CACHE_BUCKET, TABLE_CASES, VECTOR_BUCKET, AI_MODE,
AI_PROVIDER, EMBED_PROVIDER, GEMINI_API_KEY_PARAM, OPENROUTER_API_KEY_PARAM, OPENROUTER_MODELS.
"""

from __future__ import annotations

import os
import re
from typing import Any

import boto3
from aws_lambda_powertools import Logger
from garmahat_contracts.ai import (
    DedupRequest,
    ReportRequest,
    TtsRequest,
    TtsResponse,
    VoiceFoodRequest,
)
from garmahat_contracts.ids import new_id

from ..cache import cache_mode, read_cached, save_cached
from ..dedup import DynamoCases, S3VectorStore, find_duplicate
from ..embeddings import embed_provider, embed_saved
from ..llm import provider
from ..report_writer import template_report, write_report
from ..voice import VoiceError, empty_draft, extract_food, speak_hi, transcribe_hi

logger = Logger(service="garmahat-ai")
_clients: dict[str, Any] = {}
_DRAFT_IN_KEY = re.compile(r"(drf_[0-9A-Za-z_]{2,40})\.")


def _client(name: str) -> Any:
    if name not in _clients:
        _clients[name] = boto3.client(name)
    return _clients[name]


def _media(key: str) -> bytes:
    data: bytes = _client("s3").get_object(Bucket=os.environ["MEDIA_BUCKET"], Key=key)["Body"].read()
    return data


def _bedrock() -> Any:
    return _client("bedrock-runtime") if provider() == "bedrock" else None


# --------------------------------------------------------------------------- garmahat-ai-voice-food
def _transcript(req: VoiceFoodRequest) -> str:
    """What was said, through the replay cache. Only the words are saved: the draft built from them has a
    cooking time that counts from now."""
    s3 = _client("s3")
    saved = read_cached("voice_food", req, s3)
    if saved and isinstance(saved.get("transcript"), str):
        return str(saved["transcript"])
    if cache_mode():
        raise VoiceError("NOT_CACHED", "AI_MODE=cache and this voice note was never recorded")
    text = transcribe_hi(req.audio_key, bucket=os.environ["RAW_BUCKET"], transcribe=_client("transcribe"), s3=s3)
    save_cached("voice_food", req, {"transcript": text}, s3)
    return text


def voice_food(event: dict[str, Any], context: Any) -> dict[str, Any]:
    req = VoiceFoodRequest.model_validate(event)  # bad request -> raise
    match = _DRAFT_IN_KEY.search(req.audio_key)
    draft_id = match.group(1) if match else new_id("drf")
    try:
        transcript = _transcript(req)
    except VoiceError as exc:
        logger.warning("transcription failed", extra={"code": exc.code})
        return empty_draft(draft_id).model_dump(mode="json")
    draft = extract_food(transcript, draft_id=draft_id, bedrock=_bedrock())
    logger.info("voice draft", extra={"dishes": len(draft.dishes), "missing": draft.missing})
    return draft.model_dump(mode="json")


# --------------------------------------------------------------------------- garmahat-ai-tts
def tts(event: dict[str, Any], context: Any) -> dict[str, Any]:
    req = TtsRequest.model_validate(event)
    key = speak_hi(req.text_hi, bucket=os.environ["MEDIA_BUCKET"], polly=_client("polly"), s3=_client("s3"))
    return TtsResponse(audio_key=key).model_dump(mode="json")


# --------------------------------------------------------------------------- garmahat-ai-report
def report(event: dict[str, Any], context: Any) -> dict[str, Any]:
    req = ReportRequest.model_validate(event)
    if cached := read_cached("report", req, _client("s3")):
        return cached
    try:
        text = write_report(req.metrics, bedrock=_bedrock())
    except Exception:
        logger.exception("report writer failed, using the template")
        text = template_report(req.metrics)
    if not text.used_template:
        save_cached("report", req, text.model_dump(mode="json"), _client("s3"))
    logger.info("morning report", extra={"used_template": text.used_template, "night": str(req.metrics.night_of)})
    return text.model_dump(mode="json")


# --------------------------------------------------------------------------- garmahat-ai-dedup
def dedup(event: dict[str, Any], context: Any) -> dict[str, Any]:
    req = DedupRequest.model_validate(event)
    image: bytes | None = None
    vectors = None
    if embed_provider() != "none" and req.blurred_key and os.environ.get("VECTOR_BUCKET"):
        try:
            image = _media(req.blurred_key)
            vectors = S3VectorStore(_client("s3vectors"), os.environ["VECTOR_BUCKET"])
        except Exception:
            logger.exception("could not load the blurred image; distance and time only")
    bedrock = _client("bedrock-runtime") if embed_provider() == "titan" else None
    s3 = _client("s3")  # created here: the photos are embedded in threads
    source = DynamoCases(boto3.resource("dynamodb").Table(os.environ["TABLE_CASES"]))
    resp = find_duplicate(
        req,
        source=source,
        image=image,
        vectors=vectors,
        embed=lambda img: embed_saved(img, s3=s3, bedrock_client=bedrock),
        load_image=_media,
    )
    logger.info("dedup", extra={"verdict": resp.verdict.value, "similarity": resp.similarity})
    return resp.model_dump(mode="json")
