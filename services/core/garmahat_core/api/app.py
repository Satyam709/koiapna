"""API Lambda entry point: importing the endpoint modules registers their routes."""

from __future__ import annotations

from typing import Any

from aws_lambda_powertools.logging import correlation_paths

from ..notify import logger
from . import food, items, metrics, needs, replay, reports, sites, tasks  # noqa: F401
from .http import app


@logger.inject_lambda_context(correlation_id_path=correlation_paths.API_GATEWAY_REST, clear_state=True)
def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return app.resolve(event, context)
