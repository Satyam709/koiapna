"""Lambda `garmahat-ai-blur`: BlurRequest -> BlurResponse (garmahat_contracts.ai).

Blurs faces in any photo (delivery proof), with the same code path as triage. BlurResponse has no
way to say "not stored", so when faces can't be found the function raises: core treats a raise as
"AI unavailable" and keeps the proof without a photo. Nothing unblurred is ever stored.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from garmahat_contracts.ai import BlurRequest, BlurResponse
from pydantic import ValidationError

from garmahat_vision import cache, images
from garmahat_vision.blur import BlurUnavailable
from handlers._common import error, read_raw
from handlers.triage import blur_and_store

log = logging.getLogger()
log.setLevel(logging.INFO)


def handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    try:
        req = BlurRequest.model_validate(event)
    except ValidationError:
        return error("BAD_REQUEST", "image_key is required.")

    if cache.mode() in ("cache", "record"):  # no S3 read, no AI call on a hit
        try:
            return _done(BlurResponse.model_validate(cache.load("blur", req)), "cache")
        except ValidationError:
            if cache.mode() == "cache":  # the replay never calls the AI
                raise BlurUnavailable("no replay-cache entry for this photo") from None

    try:
        raw = read_raw(req.image_key)
        img = images.load(raw)
    except images.BadImage as e:
        log.info(json.dumps({"event": "blur_bad_image", "code": e.code}))
        return error(e.code, e.message)

    key, faces = blur_and_store(images.to_jpeg(img), cache.input_hash(raw))
    if key is None:
        raise BlurUnavailable("faces could not be blurred; nothing was stored")
    resp = BlurResponse(blurred_key=key, faces_blurred=faces)
    if cache.mode() == "record":
        cache.save("blur", req, resp.model_dump(mode="json"))
    return _done(resp, "ai")


def _done(resp: BlurResponse, source: str) -> dict[str, Any]:
    log.info(json.dumps({"event": "blurred", "faces": resp.faces_blurred, "source": source}))
    return resp.model_dump(mode="json")
