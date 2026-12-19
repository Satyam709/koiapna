"""Replay AI cache (AI-6 writes it; every AI Lambda reads it when ``AI_MODE=cache``).

Keys come from ``garmahat_contracts.ai.ai_cache_key`` so core, the cache writer and these
Lambdas always agree. A miss falls through to the live path, so a replay never fails on it.
"""

from __future__ import annotations

import json
import os
from typing import Any

from garmahat_contracts.ai import ai_cache_key
from pydantic import BaseModel


def cache_mode() -> bool:
    return os.environ.get("AI_MODE", "").lower() == "cache"


def read_cached(kind: str, request: BaseModel, s3: Any) -> dict[str, Any] | None:
    bucket = os.environ.get("CACHE_BUCKET")
    if not (cache_mode() and bucket):
        return None
    try:
        body = s3.get_object(Bucket=bucket, Key=f"{ai_cache_key(kind, request)}.json")["Body"].read()
        data = json.loads(body)
    except Exception:  # a miss: compute it live
        return None
    return data if isinstance(data, dict) else None
