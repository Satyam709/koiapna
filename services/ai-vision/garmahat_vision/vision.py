"""Picks the vision provider: AI_PROVIDER=bedrock (Nova + Rekognition, default), gemini or openrouter."""

from __future__ import annotations

import os
from typing import Any

from pydantic import BaseModel

from garmahat_vision import bedrock, gemini, openrouter


def provider() -> str:
    p = os.environ.get("AI_PROVIDER", "bedrock")
    if p not in ("bedrock", "gemini", "openrouter"):
        raise ValueError(f"AI_PROVIDER must be bedrock, gemini or openrouter, not {p!r}")
    return p


def extract_facts[T: BaseModel](jpeg: bytes, prompt: str, model: type[T], bedrock_client: Any = None) -> T | None:
    if provider() == "gemini" and bedrock_client is None:
        return gemini.extract_facts(jpeg, prompt, model)
    if provider() == "openrouter" and bedrock_client is None:
        return openrouter.extract_facts(jpeg, prompt, model)
    return bedrock.extract_facts(jpeg, prompt, model, bedrock_client)
