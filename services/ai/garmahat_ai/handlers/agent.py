"""Lambda garmahat-ai-agent: POST /agent/ask {question} -> {answer, tools_used, source}.

Behind an HTTP API with a Cognito JWT authorizer (the shared user pool and web client). Only the
coordinator and admin groups may ask. The caller's own token is passed to core, so the agent reads
exactly what that coordinator may read and no service password exists.

Env: CORE_API_BASE, AI_MODE, AI_PROVIDER, OPENROUTER_API_KEY_PARAM, OPENROUTER_MODELS.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

from aws_lambda_powertools import Logger

from ..coordinator import MAX_QUESTION, ReadOnlyApi, ask

logger = Logger(service="garmahat-ai-agent")
ALLOWED_GROUPS = {"coordinator", "admin"}


def _resp(status: int, body: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body, ensure_ascii=False),
    }


def _error(status: int, code: str, message: str) -> dict[str, Any]:
    return _resp(status, {"error": {"code": code, "message": message}})


def _groups(event: dict[str, Any]) -> set[str]:
    claims = ((event.get("requestContext") or {}).get("authorizer") or {}).get("jwt", {}).get("claims", {})
    raw = claims.get("cognito:groups", "")
    if isinstance(raw, list):
        return {str(g) for g in raw}
    return set(re.findall(r"[A-Za-z0-9_-]+", str(raw)))  # HTTP API sends "[coordinator admin]"


def _token(event: dict[str, Any]) -> str:
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    return str(headers.get("authorization", ""))


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    if not _groups(event) & ALLOWED_GROUPS:
        return _error(403, "FORBIDDEN", "Only coordinators can use the assistant.")
    try:
        body = json.loads(event.get("body") or "{}")
        question = str(body.get("question", "")).strip() if isinstance(body, dict) else ""
    except ValueError:
        question = ""
    if not question or len(question) > MAX_QUESTION:
        return _error(400, "INVALID_QUESTION", f"Ask a question of 1-{MAX_QUESTION} characters.")
    out = ask(question, ReadOnlyApi(os.environ["CORE_API_BASE"], token=_token(event)))
    logger.info("agent", extra={"source": out["source"], "tools": out["tools_used"]})
    return _resp(200, out)
