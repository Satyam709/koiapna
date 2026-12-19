"""Lambda `garmahat-ai-triage`: TriageRequest -> TriageResponse (garmahat_contracts.ai).

Only the blurred copy is written (to MEDIA_BUCKET) and only its key is returned: the raw key
never leaves this function. If faces can't be blurred (face finder down, or a replay-cache miss),
no image is stored, `blurred_key` is null and the case is flagged needs_review.
"""

from __future__ import annotations

import json
import logging
import math
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta, timezone
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError
from garmahat_contracts.ai import TriageRequest, TriageResponse
from garmahat_contracts.models import TriageFacts, TriageResult
from pydantic import BaseModel, ValidationError

from garmahat_vision import cache, images, risk_rules
from garmahat_vision.blur import BlurUnavailable, blur_faces
from garmahat_vision.triage import assess_person
from handlers._common import error, read_raw, s3

log = logging.getLogger()
log.setLevel(logging.INFO)
IST = timezone(timedelta(hours=5, minutes=30))  # India has no daylight saving


class Seen(BaseModel):
    """What the AI saw in one photo: the only part of a triage answer safe to reuse on another night.
    The score depends on the hour and weather, so it is always worked out fresh."""

    blurred_key: str | None
    faces_blurred: int
    facts: TriageFacts | None


def handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    try:
        req = TriageRequest.model_validate(event)
        # NaN compares false everywhere and would silently score as low risk: refuse it.
        if not (math.isfinite(req.temp_c) and math.isfinite(req.wind_kmh)):
            raise ValueError
    except ValueError:  # pydantic's ValidationError is a ValueError
        return error("BAD_REQUEST", "image_key, lat, lng, at (UTC, with offset), temp_c and wind_kmh are required.")
    hour_ist = req.at.astimezone(IST).hour

    photo = {"image_key": req.image_key}  # the key is only what the AI is given: not the time, place or weather
    if cache.mode() in ("cache", "record"):  # no S3 read, no AI call on a hit
        try:
            seen = Seen.model_validate(cache.load("triage", photo))
            return _done(_response(req, hour_ist, seen.blurred_key, seen.faces_blurred, seen.facts), "cache")
        except ValidationError:  # a miss, or a corrupt or outdated entry
            if cache.mode() == "cache":  # the replay never calls the AI: scored on weather and hour
                return _done(_response(req, hour_ist, None, 0, None), "cache_miss")

    try:
        raw = read_raw(req.image_key)
        img = images.load(raw)
    except images.BadImage as e:
        log.info(json.dumps({"event": "triage_bad_image", "code": e.code}))
        return error(e.code, e.message)

    blank = images.is_blank(img)
    blurred_key, faces, facts = (None, 0, None) if blank else _live(images.to_jpeg(img), cache.input_hash(raw))
    resp = _response(req, hour_ist, blurred_key, faces, facts)
    if cache.mode() == "record" and (blank or (blurred_key and facts)):  # never record a fallback
        seen = Seen(blurred_key=blurred_key, faces_blurred=faces, facts=facts)
        cache.save("triage", photo, seen.model_dump(mode="json"))
    return _done(resp, "ai" if facts else "rules")


def _response(
    req: TriageRequest, hour_ist: int, blurred_key: str | None, faces: int, facts: TriageFacts | None
) -> TriageResponse:
    result: TriageResult = risk_rules.score_risk(facts, req.temp_c, req.wind_kmh, hour_ist)
    if not blurred_key:
        result = result.model_copy(update={"needs_review": True, "reasons": [*result.reasons, "photo not stored"]})
    return TriageResponse(blurred_key=blurred_key, faces_blurred=faces if blurred_key else 0, triage=result)


def _done(resp: TriageResponse, source: str) -> dict[str, Any]:
    t = resp.triage
    log.info(json.dumps({"event": "triaged", "risk": t.risk, "needs_review": t.needs_review, "source": source}))
    return resp.model_dump(mode="json")


def _live(jpeg: bytes, h: str) -> tuple[str | None, int, TriageFacts | None]:
    # Facts and blur are independent: run them side by side, so triage takes one AI round trip, not two.
    with ThreadPoolExecutor(max_workers=1) as pool:
        facts_job = pool.submit(assess_person, jpeg)  # the unblurred photo goes to the AI only; never stored
        blurred_key, faces = blur_and_store(jpeg, h)
        return blurred_key, faces, facts_job.result()


def blur_and_store(jpeg: bytes, h: str) -> tuple[str | None, int]:
    """Blur every face and store the copy in MEDIA_BUCKET. (None, 0) when that isn't possible."""
    try:
        blurred, faces = blur_faces(jpeg)
    except BlurUnavailable as e:
        log.warning(json.dumps({"event": "blur_unavailable", "reason": str(e)[:200]}))
        return None, 0
    key = f"media/blurred/{h[:32]}.jpg"  # contracts/README.md: media keys start with media/
    try:
        s3().put_object(Bucket=os.environ["MEDIA_BUCKET"], Key=key, Body=blurred, ContentType="image/jpeg")
    except (ClientError, BotoCoreError) as e:
        log.warning(json.dumps({"event": "blurred_put_failed", "reason": type(e).__name__}))
        return None, 0
    return key, faces
