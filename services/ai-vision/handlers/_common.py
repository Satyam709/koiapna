"""Bits both of Aditya's Lambda handlers need: S3 reads and the team's error shape."""

from __future__ import annotations

import os
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from garmahat_vision.images import MAX_BYTES, BadImage

_s3: Any = None


def s3() -> Any:
    global _s3
    if _s3 is None:
        _s3 = boto3.client(  # no retry: see the time budget in garmahat_vision/bedrock.py
            "s3", config=Config(retries={"max_attempts": 1, "mode": "standard"}, connect_timeout=2, read_timeout=3)
        )
    return _s3


def error(code: str, message: str) -> dict[str, Any]:
    """Quality-bar error shape. The core maps it to a 4xx; it is never a crash."""
    return {"error": {"code": code, "message": message}}


def read_raw(key: str) -> bytes:
    """Read an upload from the raw bucket, refusing over 6 MB before downloading the body."""
    try:
        obj = s3().get_object(Bucket=os.environ["RAW_BUCKET"], Key=key)
    except ClientError as e:
        if e.response["Error"]["Code"] in ("NoSuchKey", "404"):
            raise BadImage("IMAGE_NOT_FOUND", "The uploaded photo was not found.") from None
        raise
    if obj.get("ContentLength", 0) > MAX_BYTES:
        raise BadImage("IMAGE_TOO_LARGE", "The photo is larger than 6 MB.")
    data: bytes = obj["Body"].read()
    return data
