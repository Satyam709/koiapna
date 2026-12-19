"""Picks the vision provider: AI_PROVIDER=bedrock (Nova + Rekognition, default) or gemini."""

from __future__ import annotations

import os
from typing import Any

from pydantic import BaseModel

from garmahat_vision import bedrock, gemini


def provider() -> str:
    p = os.environ.get("AI_PROVIDER", "bedrock")
    if p not in ("bedrock", "gemini"):
        raise ValueError(f"AI_PROVIDER must be bedrock or gemini, not {p!r}")
    return p


def extract_facts[T: BaseModel](jpeg: bytes, prompt: str, model: type[T], bedrock_client: Any = None) -> T | None:
    if provider() == "gemini" and bedrock_client is None:
        return gemini.extract_facts(jpeg, prompt, model)
    return bedrock.extract_facts(jpeg, prompt, model, bedrock_client)
