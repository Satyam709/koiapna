"""Shared Bedrock access behind one switch, AI_MODE:

- `bedrock`  call the model; any error, timeout or invalid output falls back to rules
- `fallback` never call Bedrock (default while the account's Bedrock access is pending)
- `cache`    replay mode: callers read precomputed results instead (AI-6)

Structured output uses Converse tool use with a JSON schema, so the model must return
arguments that match the schema instead of free text.
"""

from __future__ import annotations

import os
from typing import Any

DEFAULT_TEXT_MODEL = "amazon.nova-lite-v1:0"


def ai_mode() -> str:
    mode = os.environ.get("AI_MODE", "fallback").lower()
    return mode if mode in {"bedrock", "fallback", "cache"} else "fallback"


def text_model() -> str:
    return os.environ.get("BEDROCK_TEXT_MODEL", DEFAULT_TEXT_MODEL)


class BedrockUnavailable(Exception):
    """Bedrock is switched off, failed, or returned unusable output."""


def converse_json(
    client: Any,
    *,
    system: str,
    user: str,
    tool_name: str,
    schema: dict[str, Any],
    image: tuple[bytes, str] | None = None,
    model_id: str | None = None,
    max_tokens: int = 600,
) -> dict[str, Any]:
    """Ask the model to call `tool_name` with arguments matching `schema`; return them.
    `image` is (bytes, mime type) for Nova vision: jpeg, png, gif or webp."""
    if client is None:
        raise BedrockUnavailable("no Bedrock client")
    content: list[dict[str, Any]] = [{"text": user}]
    if image is not None:
        data, mime = image
        content.append({"image": {"format": mime.split("/")[-1].replace("jpg", "jpeg"),
                                  "source": {"bytes": data}}})  # fmt: skip
    try:
        resp = client.converse(
            modelId=model_id or text_model(),
            system=[{"text": system}],
            messages=[{"role": "user", "content": content}],
            inferenceConfig={"maxTokens": max_tokens, "temperature": 0},
            toolConfig={
                "tools": [
                    {
                        "toolSpec": {
                            "name": tool_name,
                            "description": "Return the extracted fields.",
                            "inputSchema": {"json": schema},
                        }
                    }
                ],
                "toolChoice": {"tool": {"name": tool_name}},
            },
        )
    except Exception as exc:  # throttling, access denied, timeout: all mean "use the fallback"
        raise BedrockUnavailable(str(exc)) from exc
    for block in resp.get("output", {}).get("message", {}).get("content", []):
        tool_use = block.get("toolUse")
        if tool_use and tool_use.get("name") == tool_name:
            data = tool_use.get("input")
            if isinstance(data, dict):
                return data
    raise BedrockUnavailable("model did not return the tool call")
