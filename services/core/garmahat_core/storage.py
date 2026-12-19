"""S3: raw uploads (deleted after a day) and signed links to blurred media."""

from __future__ import annotations

import hashlib

from botocore.exceptions import ClientError

from . import config

_EXT = {
    "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp",
    "audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "m4a", "audio/mpeg": "mp3", "audio/wav": "wav",
}  # fmt: skip


def put_raw(kind: str, data: bytes, content_type: str) -> str:
    """Named by content, so the replay's AI cache sees the same key for the same photo."""
    key = f"raw/{kind}/{hashlib.sha256(data).hexdigest()}.{_EXT[content_type]}"
    config.client("s3").put_object(Bucket=config.env("RAW_BUCKET"), Key=key, Body=data, ContentType=content_type)
    return key


def signed_media_url(key: str) -> str | None:
    """A 5-minute link, or None when there is no such file."""
    s3, bucket = config.client("s3"), config.env("MEDIA_BUCKET")
    try:
        s3.head_object(Bucket=bucket, Key=key)
    except ClientError:
        return None
    url: str = s3.generate_presigned_url("get_object", Params={"Bucket": bucket, "Key": key}, ExpiresIn=300)
    return url
