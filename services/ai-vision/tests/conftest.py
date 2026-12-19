from __future__ import annotations

import io
from typing import Any

import boto3
import pytest
from botocore.config import Config
from botocore.response import StreamingBody
from botocore.stub import Stubber
from PIL import Image

NO_RETRY = Config(retries={"max_attempts": 1, "mode": "standard"})


@pytest.fixture(autouse=True)
def aws_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    for k, v in {
        "AWS_DEFAULT_REGION": "us-east-1",
        "AWS_ACCESS_KEY_ID": "testing",
        "AWS_SECRET_ACCESS_KEY": "testing",
        "RAW_BUCKET": "raw-bucket",
        "MEDIA_BUCKET": "media-bucket",
        "AI_CACHE_DIR": str(tmp_path / "ai_cache"),
    }.items():
        monkeypatch.setenv(k, v)
    for k in (
        "AI_MODE",
        "CACHE_BUCKET",
        "AWS_PROFILE",
        "AWS_SESSION_TOKEN",
        "GARMAHAT_LIVE",
        "AI_PROVIDER",
        "GEMINI_API_KEY",
        "GEMINI_API_KEY_PARAM",
        "GEMINI_MODEL",
        "OPENROUTER_API_KEY",
        "OPENROUTER_API_KEY_PARAM",
        "OPENROUTER_MODELS",
        "OPENROUTER_FACE_MODELS",
        "OPENROUTER_REASONING",
    ):
        monkeypatch.delenv(k, raising=False)  # a filled-in .env must never reach the offline tests


def photo(w: int = 400, h: int = 300, exif_orientation: int | None = None) -> bytes:
    """A noisy (so not blank) JPEG."""
    img = Image.effect_noise((w, h), 80).convert("RGB")
    buf = io.BytesIO()
    if exif_orientation:
        exif = Image.Exif()
        exif[0x0112] = exif_orientation
        img.save(buf, "JPEG", exif=exif)
    else:
        img.save(buf, "JPEG")
    return buf.getvalue()


def blank() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (400, 300), (12, 12, 12)).save(buf, "JPEG")
    return buf.getvalue()


def stubbed(service: str) -> tuple[Any, Stubber]:
    client = boto3.client(service, region_name="us-east-1", config=NO_RETRY)
    return client, Stubber(client)


def get_object_response(data: bytes) -> dict[str, Any]:
    return {"Body": StreamingBody(io.BytesIO(data), len(data)), "ContentLength": len(data)}


def converse_response(tool_input: dict[str, Any] | None = None, text: str | None = None) -> dict[str, Any]:
    content: list[dict[str, Any]] = []
    if tool_input is not None:
        content.append({"toolUse": {"toolUseId": "t1", "name": "record_facts", "input": tool_input}})
    if text is not None:
        content.append({"text": text})
    return {
        "output": {"message": {"role": "assistant", "content": content}},
        "stopReason": "tool_use",
        "usage": {"inputTokens": 1, "outputTokens": 1, "totalTokens": 2},
        "metrics": {"latencyMs": 1},
    }


class Forbidden:
    """Stands in for an AI client that must not be called at all."""

    def __init__(self, name: str) -> None:
        self.name = name

    def __getattr__(self, attr: str) -> Any:
        pytest.fail(f"{self.name}.{attr} was called but must not be")


ITEM_GOOD = {
    "item_type": "blanket",
    "size": "adult",
    "condition": "good",
    "stains": False,
    "quantity": 1,
    "confidence": 0.92,
}
PERSON_AT_RISK = {
    "person_visible": True,
    "count": 1,
    "posture": "lying",
    "covering": "none",
    "apparent_age_group": "adult",
    "confidence": 0.9,
}
