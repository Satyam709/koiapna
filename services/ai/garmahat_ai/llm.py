"""One entry point for "ask a model for structured JSON", whichever provider is available.

    AI_PROVIDER = gemini | bedrock | rules     (default: gemini if a key is configured, else rules)

- gemini : Google AI Studio (Gemini API, free tier) over HTTPS with a response schema.
           Key from env GEMINI_API_KEY (local) or the SSM SecureString named by
           GEMINI_API_KEY_PARAM (Lambda). Free-tier inputs may be used by Google to improve its
           products, so callers send only blurred images and no personal data.
- bedrock: Amazon Nova through Converse tool use (bedrock.converse_json), once AWS enables it.
- rules  : no model; callers use their deterministic rules. Always the case with AI_MODE=cache (the replay).

Any provider error raises LlmUnavailable, and callers fall back to their rules.
"""

from __future__ import annotations

import base64
import json
import os
import threading
from collections.abc import Callable
from typing import Any
from urllib import error, request

from .bedrock import BedrockUnavailable, converse_json
from .cache import cache_mode

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"  # 2.5 is closed to new keys (Dec 2026)
BACKUP_GEMINI_MODEL = "gemini-3.1-flash-lite"

HttpPost = Callable[[str, dict[str, str], bytes, float], tuple[int, bytes]]


class LlmUnavailable(Exception):
    """No model answer: switched off, misconfigured, failed, or unusable output."""


_key_cache: dict[str, str] = {}
_key_lock = threading.Lock()  # dedup embeds in threads, and creating boto3 clients isn't thread-safe


def gemini_key() -> str | None:
    if key := os.environ.get("GEMINI_API_KEY"):
        return key
    param = os.environ.get("GEMINI_API_KEY_PARAM")
    if not param:
        return None
    with _key_lock:
        if param not in _key_cache:
            import boto3

            resp = boto3.client("ssm").get_parameter(Name=param, WithDecryption=True)
            _key_cache[param] = resp["Parameter"]["Value"]
        return _key_cache[param]


def provider() -> str:
    if cache_mode():
        return "rules"
    chosen = os.environ.get("AI_PROVIDER", "").lower()
    if chosen in {"gemini", "bedrock", "rules"}:
        return chosen
    has_key = bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GEMINI_API_KEY_PARAM"))
    return "gemini" if has_key else "rules"


def to_gemini_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """JSON Schema (as we write it) -> the OpenAPI subset Gemini's responseSchema accepts."""
    out: dict[str, Any] = {}
    typ = schema.get("type")
    nullable = False
    if isinstance(typ, list):
        nullable = "null" in typ
        typ = next((t for t in typ if t != "null"), "string")
    if typ:
        out["type"] = str(typ).upper()
    if "enum" in schema:
        values = [v for v in schema["enum"] if v is not None]
        nullable = nullable or len(values) != len(schema["enum"])
        out["enum"] = values
    if nullable:
        out["nullable"] = True
    if "description" in schema:
        out["description"] = schema["description"]
    if "properties" in schema:
        out["properties"] = {k: to_gemini_schema(v) for k, v in schema["properties"].items()}
        out["propertyOrdering"] = list(schema["properties"])
    if "required" in schema:
        out["required"] = schema["required"]
    if "items" in schema:
        out["items"] = to_gemini_schema(schema["items"])
    return out


def _urllib_post(url: str, headers: dict[str, str], body: bytes, timeout: float) -> tuple[int, bytes]:
    req = request.Request(url, data=body, method="POST", headers=headers)
    try:
        with request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except error.HTTPError as exc:
        return exc.code, exc.read()
    except (error.URLError, TimeoutError) as exc:
        raise LlmUnavailable(f"network: {exc}") from exc


def gemini_json(
    *,
    system: str,
    user: str,
    schema: dict[str, Any],
    image: tuple[bytes, str] | None = None,
    model: str | None = None,
    key: str | None = None,
    post: HttpPost | None = None,
    timeout_s: float = 12,
) -> dict[str, Any]:
    if cache_mode():
        raise LlmUnavailable("AI_MODE=cache")
    try:
        api_key = key or gemini_key()
    except Exception as exc:  # parameter missing or no permission: use the rules instead
        raise LlmUnavailable("Gemini key could not be read") from exc
    if not api_key:
        raise LlmUnavailable("no Gemini API key configured")
    parts: list[dict[str, Any]] = [{"text": user}]
    if image is not None:
        data, mime = image
        parts.append({"inline_data": {"mime_type": mime, "data": base64.b64encode(data).decode()}})
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "temperature": 0,
            "responseMimeType": "application/json",
            "responseSchema": to_gemini_schema(schema),
        },
    }
    last: LlmUnavailable | None = None
    for name in [model] if model else gemini_models():
        try:
            return _gemini_once(name, api_key, body, post, timeout_s)
        except LlmUnavailable as exc:  # over quota, retired model, timeout: try the next one
            last = exc
    raise last or LlmUnavailable("no Gemini model configured")


def gemini_models() -> list[str]:
    """Models to try in order. Each free-tier model has its own quota (15/min, 500/day for the
    Flash Lite models in Dec 2026), so the second one also absorbs quota spikes on the first."""
    raw = os.environ.get("GEMINI_MODELS") or os.environ.get("GEMINI_MODEL")
    if raw:
        return [m.strip() for m in raw.split(",") if m.strip()]
    return [DEFAULT_GEMINI_MODEL, BACKUP_GEMINI_MODEL]


def _gemini_once(
    name: str, api_key: str, body: dict[str, Any], post: HttpPost | None, timeout_s: float
) -> dict[str, Any]:
    url = GEMINI_URL.format(model=name)
    headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}
    status, raw = (post or _urllib_post)(url, headers, json.dumps(body).encode(), timeout_s)
    if status != 200:
        # never echo the key; keep only Google's error status text
        try:
            reason = json.loads(raw).get("error", {}).get("status", "")
        except ValueError:
            reason = ""
        raise LlmUnavailable(f"gemini http {status} {reason}".strip())
    try:
        payload = json.loads(raw)
        text = payload["candidates"][0]["content"]["parts"][0]["text"]
        result = json.loads(text)
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise LlmUnavailable("gemini returned no usable JSON") from exc
    if not isinstance(result, dict):
        raise LlmUnavailable("gemini returned JSON that is not an object")
    return result


def extract_json(
    *,
    system: str,
    user: str,
    tool_name: str,
    schema: dict[str, Any],
    image: tuple[bytes, str] | None = None,
    bedrock_client: Any = None,
    post: HttpPost | None = None,
) -> tuple[dict[str, Any], str]:
    """Ask the configured provider; returns (fields, provider name) or raises LlmUnavailable."""
    chosen = provider()
    if chosen == "gemini":
        return gemini_json(system=system, user=user, schema=schema, image=image, post=post), chosen
    if chosen == "bedrock":
        try:
            return (
                converse_json(
                    bedrock_client,
                    system=system,
                    user=user,
                    tool_name=tool_name,
                    schema=schema,
                    image=image,
                ),
                chosen,
            )
        except BedrockUnavailable as exc:
            raise LlmUnavailable(str(exc)) from exc
    raise LlmUnavailable("AI_PROVIDER=rules")
