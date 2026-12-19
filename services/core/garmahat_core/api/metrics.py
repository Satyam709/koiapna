"""CORE-8 endpoints: the night's numbers and the FSSAI donation record."""

from __future__ import annotations

from datetime import date

from garmahat_contracts.errors import ErrorCode
from garmahat_contracts.models import NightMetrics
from garmahat_contracts.rules import night_of

from .. import clock, deps, fssai_record, metrics
from .errors import ApiError
from .http import Text, query, route


@route("GET", "/metrics/night")
def get_night_metrics() -> NightMetrics:
    raw = query("night_of")
    try:
        night = date.fromisoformat(raw) if raw else night_of(clock.now())
    except ValueError:
        raise ApiError(
            ErrorCode.VALIDATION_ERROR, "night_of must be a date like 2026-12-17.", fields={"night_of": "YYYY-MM-DD"}
        ) from None
    repo = deps.get().repo
    return metrics.night_metrics(metrics.events_for_night(repo, night), night)


@route("GET", "/food-offers/{offer_id}/fssai-record", roles=("org", "coordinator"))
def get_fssai_record(offer_id: str) -> Text:
    body = fssai_record.record_csv(deps.get().repo, offer_id)
    return Text(body, "text/csv; charset=utf-8", filename=f"fssai-{offer_id}.csv")
