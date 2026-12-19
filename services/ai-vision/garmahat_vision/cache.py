"""AI-6 replay cache: the public replay must make zero AI calls.

AI_MODE=live    call the AI (default).
AI_MODE=record  use a saved answer when there is one, else call the AI and save it (run before the demo).
AI_MODE=cache   answer only from saved responses, without reading S3 or calling the AI. A miss gets
                the same fallback as an AI outage. Uploads expire from the raw bucket after a day,
                so a replay must not need them.

Keys are the team contract's `ai_cache_key(kind, request)` (`<kind>/<sha256 of the request JSON>`),
the same keys Venkatesh's Lambdas read; kind is the `LAMBDA_NAMES` key ("item_check", "triage",
"blur"). Entries live at `<key>.json` in `CACHE_BUCKET` when that env var is set, else in the
folder `AI_CACHE_DIR` (default `sim/ai_cache`). `aws s3 sync sim/ai_cache s3://<cache-bucket>`
moves a locally recorded cache to the bucket the Lambdas read.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

import boto3
from botocore.exceptions import ClientError
from garmahat_contracts.ai import LAMBDA_NAMES, ai_cache_key
from pydantic import BaseModel

_s3: Any = None


def input_hash(data: bytes) -> str:
    """sha256 of the image bytes: names the blurred copy, so the same photo is stored once."""
    return hashlib.sha256(data).hexdigest()


def mode() -> str:
    m = os.environ.get("AI_MODE", "live")
    if m not in ("live", "record", "cache"):
        raise ValueError(f"AI_MODE must be live, record or cache, not {m!r}")
    return m


def _key(kind: str, request: BaseModel | dict[str, Any]) -> str:
    if kind not in LAMBDA_NAMES:
        raise ValueError(f"unknown cache kind {kind!r}")
    return f"{ai_cache_key(kind, request)}.json"


def _bucket() -> str | None:
    return os.environ.get("CACHE_BUCKET") or None


def _s3_client() -> Any:
    global _s3
    if _s3 is None:
        _s3 = boto3.client("s3")
    return _s3


def _path(key: str) -> Path:
    return Path(os.environ.get("AI_CACHE_DIR", "sim/ai_cache")) / key


def load(kind: str, request: BaseModel | dict[str, Any]) -> Any:
    """The saved response for this request, or None on a miss or an unreadable entry."""
    key, bucket = _key(kind, request), _bucket()
    try:
        if bucket:
            body = _s3_client().get_object(Bucket=bucket, Key=key)["Body"].read()
        else:
            p = _path(key)
            if not p.exists():
                return None
            body = p.read_bytes()
        return json.loads(body)
    except ClientError as e:
        if e.response["Error"]["Code"] not in ("NoSuchKey", "404"):
            raise  # permissions or S3 down: a deployment problem, not a miss
        return None
    except ValueError:  # corrupt JSON: treated as a miss, never a 500
        return None


def save(kind: str, request: BaseModel | dict[str, Any], response: Any) -> None:
    key, bucket = _key(kind, request), _bucket()
    body = json.dumps(response, ensure_ascii=False, sort_keys=True, indent=1)
    if bucket:
        _s3_client().put_object(Bucket=bucket, Key=key, Body=body.encode(), ContentType="application/json")
        return
    p = _path(key)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(body, encoding="utf-8")
