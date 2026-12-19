"""Gemini fallback for Nova (photo facts) and Rekognition (face boxes), over the REST API.

Switched on with AI_PROVIDER=gemini. Plain REST, so the Lambda package doesn't grow. The key comes from
GEMINI_API_KEY (local runs) or the SSM SecureString named by GEMINI_API_KEY_PARAM (deployed).
Either may hold several comma-separated keys: a rate-limited key (HTTP 429) moves on to
the next, as does a key that can't use the model (401/403/404) or a busy answer (5xx); with one key
that answer gets one more try. Any other failure raises
GeminiUnavailable, which callers turn into their usual fallback
(needs_review; a photo whose faces can't be found is not stored).
"""

from __future__ import annotations

import base64
import io
import json
import logging
import os
import time
import urllib.error
import urllib.request
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from PIL import Image
from pydantic import BaseModel, ValidationError

log = logging.getLogger(__name__)

API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
BUDGET_S = 9.0  # per generate_json, across every key tried; triage runs faces and facts side by side
UPLOAD_EDGE = 1536  # measured: ~2 s per call at this size on a slow link, vs 40 s+ timeouts at full size

FACES_PROMPT = (
    "Find every human face in this photo, including small, distant, partly hidden and profile faces. "
    "Return one entry per face with box_2d as [ymin, xmin, ymax, xmax] normalised to 0-1000. "
    "Return an empty list if there are no faces."
)
FACES_SCHEMA = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {"box_2d": {"type": "array", "items": {"type": "integer"}}},
        "required": ["box_2d"],
    },
}


class GeminiUnavailable(Exception):
    pass


def _model() -> str:
    return os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")


_ssm_keys: str | None = None  # read once per Lambda container


def _keys() -> list[str]:
    """GEMINI_API_KEY if set (local runs), else the SSM SecureString named by GEMINI_API_KEY_PARAM."""
    global _ssm_keys
    raw = os.environ.get("GEMINI_API_KEY", "")
    if not raw.strip() and os.environ.get("GEMINI_API_KEY_PARAM"):
        if _ssm_keys is None:
            try:
                ssm = boto3.client("ssm", config=Config(retries={"max_attempts": 1}, connect_timeout=2, read_timeout=3))
                got = ssm.get_parameter(Name=os.environ["GEMINI_API_KEY_PARAM"], WithDecryption=True)
                _ssm_keys = got["Parameter"]["Value"]
            except (ClientError, BotoCoreError) as e:
                log.warning(json.dumps({"event": "gemini_key_unavailable", "reason": type(e).__name__}))
                return []  # not cached: the next call tries again
        raw = _ssm_keys
    return [k.strip() for k in raw.split(",") if k.strip()]


def _post(url: str, body: bytes, key: str, timeout: float) -> Any:
    req = urllib.request.Request(  # noqa: S310 - fixed https URL
        url, data=body, headers={"x-goog-api-key": key, "Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
        return json.load(resp)


def shrink(jpeg: bytes) -> bytes:
    img = Image.open(io.BytesIO(jpeg))
    if max(img.size) <= UPLOAD_EDGE:
        return jpeg
    img.thumbnail((UPLOAD_EDGE, UPLOAD_EDGE))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=85)
    return buf.getvalue()


def generate_json(jpeg: bytes, prompt: str, schema: dict[str, Any]) -> Any:
    """Send the photo and prompt; return the parsed JSON answer, or raise GeminiUnavailable."""
    keys = _keys()
    if not keys:
        raise GeminiUnavailable("no Gemini key (GEMINI_API_KEY, or GEMINI_API_KEY_PARAM in SSM)")
    body = json.dumps(
        {
            "contents": [
                {
                    "parts": [
                        {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(shrink(jpeg)).decode()}},
                        {"text": prompt},
                    ]
                }
            ],
            "generationConfig": {
                "temperature": 0,
                "responseMimeType": "application/json",
                "responseJsonSchema": schema,
            },
        }
    ).encode()
    url = API.format(model=_model())
    deadline = time.monotonic() + BUDGET_S
    last = "no key tried"
    # With one key, a busy (5xx) or rate-limited answer gets one more try if the budget allows.
    for key in keys if len(keys) > 1 else keys * 2:
        remaining = deadline - time.monotonic()
        if remaining < 1:
            raise GeminiUnavailable(f"out of time ({last})")
        try:
            resp = _post(url, body, key, remaining)
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 404, 429, 500, 502, 503, 504):  # limited, busy or no model access: next try
                last = f"HTTP {e.code}"
                continue
            raise GeminiUnavailable(f"HTTP {e.code}") from None
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
            raise GeminiUnavailable(type(e).__name__) from None
        try:
            return json.loads(resp["candidates"][0]["content"]["parts"][0]["text"])
        except (KeyError, IndexError, TypeError, ValueError):
            raise GeminiUnavailable("no JSON answer") from None  # e.g. blocked by a safety filter
    raise GeminiUnavailable(f"every key refused ({last})")


def extract_facts[T: BaseModel](jpeg: bytes, prompt: str, model: type[T]) -> T | None:
    """Same contract as bedrock.extract_facts: validated facts, or None on any failure."""
    try:
        return model.model_validate(generate_json(jpeg, prompt, model.model_json_schema()))
    except (GeminiUnavailable, ValidationError) as e:
        reason = str(e) if isinstance(e, GeminiUnavailable) else "ValidationError"
    log.warning(json.dumps({"event": "gemini_facts_failed", "model": model.__name__, "reason": reason}))
    return None


class BadFaceBoxes(ValueError):
    """A face we can't place is a face we can't blur: the whole answer is unusable."""


def face_details(answer: Any) -> dict[str, Any]:
    """``box_2d`` answers to FACES_PROMPT, as Rekognition's DetectFaces response."""
    if not isinstance(answer, list):
        raise BadFaceBoxes("face answer is not a list")
    faces = []
    for entry in answer:
        box = entry.get("box_2d") if isinstance(entry, dict) else None
        if not (isinstance(box, list) and len(box) == 4 and all(isinstance(v, int | float) for v in box)):
            raise BadFaceBoxes("malformed face box")
        # Off the 0-1000 scale means the model used another one (pixels, or 0-1): clamping would hide it
        # and could shrink a face's box to a speck, leaving the face visible. Small overshoots are normal.
        if not all(-20 <= v <= 1020 for v in box):
            raise BadFaceBoxes("face box off the 0-1000 scale")
        ymin, xmin, ymax, xmax = (min(1000.0, max(0.0, float(v))) / 1000 for v in box)
        if xmax - xmin < 0.002 or ymax - ymin < 0.002:  # e.g. a 0-1 answer rounded to integers
            raise BadFaceBoxes("degenerate face box")
        faces.append({"BoundingBox": {"Left": xmin, "Top": ymin, "Width": xmax - xmin, "Height": ymax - ymin}})
    return {"FaceDetails": faces}


class FaceDetector:
    """Rekognition-shaped detect_faces() backed by Gemini, so blur.py needs no other change."""

    def detect_faces(self, Image: dict[str, bytes]) -> dict[str, Any]:  # noqa: N803 - boto3's casing
        try:
            return face_details(generate_json(Image["Bytes"], FACES_PROMPT, FACES_SCHEMA))
        except BadFaceBoxes as e:
            raise GeminiUnavailable(str(e)) from None
