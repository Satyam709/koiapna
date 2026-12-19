"""Lambda entry points for Venkatesh's AI functions (contracts: ``garmahat_contracts.ai``).

Failure rule from the contracts: an AI service failing is not an error; the Lambda still returns
a valid response (an empty draft, a template report, a ``possible``/``none`` verdict). A Lambda
raises only for a bad request, and core treats that as "AI unavailable".

Env: RAW_BUCKET, MEDIA_BUCKET, CACHE_BUCKET, TABLE_CASES, VECTOR_BUCKET, AI_MODE,
AI_PROVIDER, EMBED_PROVIDER, GEMINI_API_KEY_PARAM.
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

from ..cache import read_cached
from ..dedup import DynamoCases, S3VectorStore, find_duplicate
from ..embeddings import embed_image, embed_provider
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
def voice_food(event: dict[str, Any], context: Any) -> dict[str, Any]:
    req = VoiceFoodRequest.model_validate(event)  # bad request -> raise
    if cached := read_cached("voice_food", req, _client("s3")):
        return cached
    match = _DRAFT_IN_KEY.search(req.audio_key)
    draft_id = match.group(1) if match else new_id("drf")
    try:
        transcript = transcribe_hi(
            req.audio_key, bucket=os.environ["RAW_BUCKET"], transcribe=_client("transcribe"), s3=_client("s3")
        )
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
    logger.info("morning report", extra={"used_template": text.used_template, "night": str(req.metrics.night_of)})
    return text.model_dump(mode="json")


# --------------------------------------------------------------------------- garmahat-ai-dedup
def dedup(event: dict[str, Any], context: Any) -> dict[str, Any]:
    req = DedupRequest.model_validate(event)
    if cached := read_cached("dedup", req, _client("s3")):
        return cached
    image: bytes | None = None
    vectors = None
    if embed_provider() != "none" and req.blurred_key and os.environ.get("VECTOR_BUCKET"):
        try:
            image = _media(req.blurred_key)
            vectors = S3VectorStore(_client("s3vectors"), os.environ["VECTOR_BUCKET"])
        except Exception:
            logger.exception("could not load the blurred image; distance and time only")
    bedrock = _client("bedrock-runtime") if embed_provider() == "titan" else None
    source = DynamoCases(boto3.resource("dynamodb").Table(os.environ["TABLE_CASES"]))
    resp = find_duplicate(
        req,
        source=source,
        image=image,
        vectors=vectors,
        embed=lambda img: embed_image(img, bedrock_client=bedrock),
        load_image=_media,
    )
    logger.info("dedup", extra={"verdict": resp.verdict.value, "similarity": resp.similarity})
    return resp.model_dump(mode="json")
