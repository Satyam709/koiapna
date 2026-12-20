"""AI-1 item facts from Nova Lite, Gemini or OpenRouter (AI_PROVIDER). Facts only: item_rules decides."""

from __future__ import annotations

from typing import Any

from garmahat_contracts.models import ItemFacts

from garmahat_vision import vision

PROMPT = """You look at photos of donated warm clothing for a winter donation drive in Delhi.
Describe only what you can see:
- item_type: blanket, jacket, sweater, cap_socks (caps, socks, mufflers, gloves), not_warm_item (anything else), or unclear (you can't tell).
- size: adult or child.
- condition: new (tags or unused), good (used, clean, whole), worn (faded or pilled but whole), or torn (holes, rips, or falling apart).
- stains: true if you see stains or dirt.
- quantity: how many items are in the photo.
- confidence: 0 to 1, how sure you are about item_type and condition.
Do not decide whether the item should be accepted."""


def assess_item(image: bytes, bedrock_client: Any = None) -> ItemFacts | None:
    """`image` is a JPEG from images.to_jpeg. Returns None if the AI fails, throttles or answers badly."""
    return vision.extract_facts(image, PROMPT, ItemFacts, bedrock_client)
