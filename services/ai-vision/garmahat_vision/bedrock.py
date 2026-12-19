"""Nova vision call that returns facts as a validated Pydantic model, or None on any failure."""

from __future__ import annotations

import json
import logging
import os
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from pydantic import BaseModel, ValidationError

log = logging.getLogger(__name__)

MODEL_ID = os.environ.get("NOVA_MODEL_ID", "us.amazon.nova-lite-v1:0")
_TOOL = "record_facts"
_client: Any = None


def client() -> Any:
    global _client
    if _client is None:
        _client = boto3.client(
            "bedrock-runtime",
            # No retry: a throttle or timeout falls back to needs_review at once. Worst case per call:
            # S3 get 5 + Rekognition 6 + Bedrock 10 + S3 put 5 = 26 s, under the 28 s Lambda timeout.
            config=Config(retries={"max_attempts": 1, "mode": "standard"}, connect_timeout=2, read_timeout=8),
        )
    return _client


def extract_facts[T: BaseModel](jpeg: bytes, prompt: str, model: type[T], bedrock: Any = None) -> T | None:
    """Ask Nova to fill `model` from the photo. Throttling, timeouts and bad output give None."""
    tool = {
        "toolSpec": {
            "name": _TOOL,
            "description": "Record only what is visible in the photo.",
            "inputSchema": {"json": model.model_json_schema()},
        }
    }
    try:
        resp = (bedrock or client()).converse(
            modelId=MODEL_ID,
            messages=[
                {
                    "role": "user",
                    "content": [{"image": {"format": "jpeg", "source": {"bytes": jpeg}}}, {"text": prompt}],
                }
            ],
            toolConfig={"tools": [tool], "toolChoice": {"tool": {"name": _TOOL}}},
            inferenceConfig={"temperature": 0, "maxTokens": 400},
        )
        for block in resp["output"]["message"]["content"]:
            if "toolUse" in block:
                return model.model_validate(block["toolUse"]["input"])
        reason = "no_tool_use"
    except (ClientError, BotoCoreError, ValidationError, KeyError, TypeError) as e:
        reason = type(e).__name__
    # Never log the image or the model's text: only why it failed.
    log.warning(json.dumps({"event": "bedrock_facts_failed", "model": model.__name__, "reason": reason}))
    return None
