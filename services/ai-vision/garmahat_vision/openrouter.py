"""Any vision model on OpenRouter, for photo facts and face boxes. Switched on with AI_PROVIDER=openrouter.

- OPENROUTER_MODELS: models for photo facts, in order. OpenRouter moves to the next when one is down or
  rate limited, so cheaper models can be swapped in without a code change.
- OPENROUTER_FACE_MODELS: models that find faces for the blur. Kept apart on purpose: a model that answers
  with its corners in another order passes every check we can make and leaves a real face visible. Before
  changing it, run `make test-live`.
- The key comes from OPENROUTER_API_KEY (local runs) or the SSM SecureString named by
  OPENROUTER_API_KEY_PARAM (deployed). Requests only go to hosts that don't keep our data.

A busy answer gets one more try inside the time budget. Any other failure raises OpenRouterUnavailable, which
callers turn into their usual fallback (needs_review; a photo whose faces can't be found is not stored).
"""

from __future__ import annotations

import base64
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
from pydantic import BaseModel, ValidationError

from garmahat_vision.gemini import BUDGET_S, FACES_PROMPT, BadFaceBoxes, face_details, shrink

log = logging.getLogger(__name__)

API = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODELS = "google/gemini-3.5-flash-lite,openai/gpt-6-luna"  # chosen by measurement: see README.md
DEFAULT_FACE_MODELS = "google/gemini-3.5-flash-lite"  # no backup on purpose: the others left faces visible
BUSY = (408, 429, 500, 502, 503, 504, 529)
UNSUPPORTED = ("minimum", "maximum")  # some models refuse number limits; our own models check them afterwards

# Strict output needs an object at the top, so the list of faces gets a name.
FACES_SCHEMA = {
    "type": "object",
    "properties": {
        "faces": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"box_2d": {"type": "array", "items": {"type": "integer"}}},
                "required": ["box_2d"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["faces"],
    "additionalProperties": False,
}


class OpenRouterUnavailable(Exception):
    pass


def _models(setting: str, default: str) -> list[str]:
    raw = os.environ.get(setting) or default
    return [m.strip() for m in raw.split(",") if m.strip()]


_ssm_key: str | None = None  # read once per Lambda container


def _key() -> str:
    global _ssm_key
    key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    param = os.environ.get("OPENROUTER_API_KEY_PARAM")
    if key or not param:
        return key
    if _ssm_key is None:
        try:
            ssm = boto3.client("ssm", config=Config(retries={"max_attempts": 1}, connect_timeout=2, read_timeout=3))
            _ssm_key = ssm.get_parameter(Name=param, WithDecryption=True)["Parameter"]["Value"].strip()
        except (ClientError, BotoCoreError) as e:
            log.warning(json.dumps({"event": "openrouter_key_unavailable", "reason": type(e).__name__}))
            return ""  # not cached: the next call tries again
    return _ssm_key


def _post(body: bytes, key: str, timeout: float) -> Any:
    req = urllib.request.Request(  # noqa: S310 - fixed https URL
        API, data=body, headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
        return json.load(resp)


def _portable(schema: Any) -> Any:
    if isinstance(schema, dict):
        return {k: _portable(v) for k, v in schema.items() if k not in UNSUPPORTED}
    return [_portable(v) for v in schema] if isinstance(schema, list) else schema


def _error_code(reply: Any) -> Any:
    """The code of an error that arrived as HTTP 200, or None."""
    if not isinstance(reply, dict):
        return None
    choices = reply.get("choices") or [{}]
    error = reply.get("error") or (choices[0].get("error") if isinstance(choices[0], dict) else None)
    return (error.get("code") or 500 if isinstance(error, dict) else 500) if error else None


def generate_json(jpeg: bytes, prompt: str, schema: dict[str, Any], models: list[str]) -> Any:
    """Send the photo and prompt; return the parsed JSON answer, or raise OpenRouterUnavailable."""
    key = _key()
    if not key:
        raise OpenRouterUnavailable("no OpenRouter key (OPENROUTER_API_KEY, or OPENROUTER_API_KEY_PARAM in SSM)")
    image = f"data:image/jpeg;base64,{base64.b64encode(shrink(jpeg)).decode()}"
    request: dict[str, Any] = {
        "models": models,
        "messages": [
            {
                "role": "user",
                "content": [{"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": image}}],
            }
        ],
        "temperature": 0,
        "max_tokens": 4000,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "answer", "strict": True, "schema": _portable(schema)},
        },
        "provider": {"data_collection": "deny"},
    }
    # Many cheap models think hard by default, which runs over the time budget.
    if effort := os.environ.get("OPENROUTER_REASONING", "minimal"):
        request["reasoning"] = {"effort": effort}
    body = json.dumps(request).encode()
    deadline = time.monotonic() + BUDGET_S
    last: Any = None
    for _ in range(2):
        remaining = deadline - time.monotonic()
        if remaining < 1:
            raise OpenRouterUnavailable(f"out of time ({last})")
        try:
            reply = _post(body, key, remaining)
            last = _error_code(reply)
        except urllib.error.HTTPError as e:
            last = e.code
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
            raise OpenRouterUnavailable(type(e).__name__) from None
        if last in BUSY:
            continue
        if last is not None:
            raise OpenRouterUnavailable(f"HTTP {last}")
        try:
            return json.loads(reply["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError, ValueError):
            raise OpenRouterUnavailable("no JSON answer") from None
    raise OpenRouterUnavailable(f"HTTP {last}")


def extract_facts[T: BaseModel](jpeg: bytes, prompt: str, model: type[T]) -> T | None:
    """Same contract as bedrock.extract_facts: validated facts, or None on any failure."""
    try:
        answer = generate_json(jpeg, prompt, model.model_json_schema(), _models("OPENROUTER_MODELS", DEFAULT_MODELS))
        return model.model_validate(answer)
    except (OpenRouterUnavailable, ValidationError) as e:
        reason = str(e) if isinstance(e, OpenRouterUnavailable) else "ValidationError"
    log.warning(json.dumps({"event": "openrouter_facts_failed", "model": model.__name__, "reason": reason}))
    return None


class FaceDetector:
    """Rekognition-shaped detect_faces(), so blur.py needs no other change."""

    def detect_faces(self, Image: dict[str, bytes]) -> dict[str, Any]:  # noqa: N803 - boto3's casing
        answer = generate_json(
            Image["Bytes"], FACES_PROMPT, FACES_SCHEMA, _models("OPENROUTER_FACE_MODELS", DEFAULT_FACE_MODELS)
        )
        try:
            return face_details(answer.get("faces") if isinstance(answer, dict) else None)
        except BadFaceBoxes as e:
            raise OpenRouterUnavailable(str(e)) from None
