"""Replay cache (AI-6, #13): the public replay must make no AI call.

AI_MODE=live    call the AI; nothing is read or saved (default)
AI_MODE=record  use a saved answer when there is one, else call the AI and save it
AI_MODE=cache   saved answers only; a miss gets the same fallback as an AI outage, never a live call

Save only what the AI produced, under a key made only of what the AI was given. Case ids, times and
weather change on every run: in a key they make every replay miss, and in a saved answer they go stale.
"""

from __future__ import annotations

import json
import os
from typing import Any

from aws_lambda_powertools import Logger
from garmahat_contracts.ai import ai_cache_key
from pydantic import BaseModel

logger = Logger(service="garmahat-ai")


def _mode() -> str:
    return os.environ.get("AI_MODE", "").lower()


def cache_mode() -> bool:
    """True when no live AI service may be called."""
    return _mode() == "cache"


def record_mode() -> bool:
    return _mode() == "record"


def read_cached(kind: str, request: BaseModel | dict[str, Any], s3: Any) -> dict[str, Any] | None:
    """The saved answer, or None on a miss (or a damaged entry). Always None in live mode."""
    bucket = os.environ.get("CACHE_BUCKET")
    if not ((cache_mode() or record_mode()) and bucket):
        return None
    try:
        data = json.loads(s3.get_object(Bucket=bucket, Key=_object_key(kind, request))["Body"].read())
    except Exception as exc:
        logger.info("replay cache miss", extra={"kind": kind, "reason": type(exc).__name__})
        return None
    return data if isinstance(data, dict) else None


def save_cached(kind: str, request: BaseModel | dict[str, Any], answer: dict[str, Any], s3: Any) -> None:
    """Save a real AI answer in record mode; does nothing in the other modes. Never save a fallback."""
    bucket = os.environ.get("CACHE_BUCKET")
    if not (record_mode() and bucket):
        return
    body = json.dumps(answer, ensure_ascii=False).encode()
    try:
        s3.put_object(Bucket=bucket, Key=_object_key(kind, request), Body=body, ContentType="application/json")
    except Exception:  # the caller still gets its answer; the next recording tries again
        logger.exception("replay cache save failed", extra={"kind": kind})


def _object_key(kind: str, request: BaseModel | dict[str, Any]) -> str:
    return f"{ai_cache_key(kind, request)}.json"
