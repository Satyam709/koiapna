"""AI-2 person facts from Nova Lite, Gemini or OpenRouter (AI_PROVIDER). Facts only: risk_rules scores."""

from __future__ import annotations

from typing import Any

from garmahat_contracts.models import TriageFacts

from garmahat_vision import vision

PROMPT = """A passer-by in Delhi sent this photo on a cold night so volunteers can bring a blanket and a meal.
Describe only what you can see:
- person_visible: true if at least one person is visible.
- count: how many people are visible.
- posture: lying, sitting, standing, or unclear, for the person who looks most at risk.
- covering: none (no blanket or warm layer), thin (light clothes or a thin sheet), blanket (a blanket or heavy warm clothes), or unclear.
- apparent_age_group: child, adult, elderly, or unclear. If anyone visible could be a child, answer child.
- confidence: 0 to 1, how sure you are.
Do not try to identify anyone."""


def assess_person(image: bytes, bedrock_client: Any = None) -> TriageFacts | None:
    """`image` is a JPEG from images.to_jpeg. Returns None if the AI fails, throttles or answers badly."""
    return vision.extract_facts(image, PROMPT, TriageFacts, bedrock_client)
