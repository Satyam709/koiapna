"""Minimal multipart/form-data parser. Keeps binary parts byte-exact."""

from __future__ import annotations

import re
from dataclasses import dataclass

from garmahat_contracts.errors import ErrorCode
from garmahat_contracts.rules import AUDIO_CONTENT_TYPES, IMAGE_CONTENT_TYPES, MAX_UPLOAD_BYTES

from .errors import ApiError


@dataclass(frozen=True)
class Part:
    name: str
    data: bytes
    filename: str | None = None
    content_type: str = "text/plain"


def parse(content_type: str, body: bytes) -> dict[str, Part]:
    match = re.search(r'boundary="?([^";]+)"?', content_type)
    if not content_type.lower().startswith("multipart/form-data") or not match:
        raise ApiError(ErrorCode.UNSUPPORTED_MEDIA_TYPE, "Send this request as multipart/form-data.")
    parts: dict[str, Part] = {}
    # The leading CRLF makes the first boundary look like all the others.
    for chunk in (b"\r\n" + body).split(b"\r\n--" + match.group(1).encode())[1:]:
        if chunk.startswith(b"--"):
            break
        head, sep, data = chunk.removeprefix(b"\r\n").partition(b"\r\n\r\n")
        if not sep:
            continue
        headers = head.decode("utf-8", "replace")
        name = re.search(r'[;\s]name="([^"]*)"', headers)
        if not name:
            continue
        filename = re.search(r'filename="([^"]*)"', headers)
        ctype = re.search(r"content-type:\s*([^\r\n;]+)", headers, re.IGNORECASE)
        parts[name.group(1)] = Part(
            name=name.group(1),
            data=data,
            filename=filename.group(1) if filename else None,
            content_type=ctype.group(1).strip().lower() if ctype else "text/plain",
        )
    return parts


def _check_size(data: bytes) -> None:
    if len(data) > MAX_UPLOAD_BYTES:
        raise ApiError(
            ErrorCode.PAYLOAD_TOO_LARGE, "That file is too big. Please send at most 4 MB.", max_bytes=MAX_UPLOAD_BYTES
        )


def sniff_image(data: bytes) -> str | None:
    """Content type from the file's own bytes; the declared type can't be trusted."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def image(parts: dict[str, Part], name: str = "image", required: bool = True) -> tuple[bytes, str] | None:
    """``(bytes, content type)`` of an uploaded photo, or None when it is optional and absent."""
    part = parts.get(name)
    if part is None or not part.data:
        if required:
            raise ApiError(ErrorCode.VALIDATION_ERROR, "Please add a photo.", fields={name: "Field required"})
        return None
    _check_size(part.data)
    ctype = sniff_image(part.data)
    if ctype is None:
        raise ApiError(
            ErrorCode.UNSUPPORTED_MEDIA_TYPE,
            "That file isn't a photo we can read. Please send a JPEG, PNG or WebP.",
            allowed=list(IMAGE_CONTENT_TYPES),
        )
    return part.data, ctype


def audio(parts: dict[str, Part], name: str = "audio") -> tuple[bytes, str]:
    part = parts.get(name)
    if part is None or not part.data:
        raise ApiError(ErrorCode.VALIDATION_ERROR, "Please record a voice note.", fields={name: "Field required"})
    _check_size(part.data)
    if part.content_type not in AUDIO_CONTENT_TYPES:
        raise ApiError(
            ErrorCode.UNSUPPORTED_MEDIA_TYPE, "We can't read that audio format.", allowed=list(AUDIO_CONTENT_TYPES)
        )
    return part.data, part.content_type
