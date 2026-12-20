"""CORE-8 scheduled jobs (EventBridge Scheduler, see template.yaml):

- cold_night       18:00 IST: tonight's forecast minimum below 7 °C turns Cold Night Mode on
                   (the SSM flag the console reads, a COLD_NIGHT_ON event, an alert)
- night_watch      every 5 minutes: "did help arrive?" 60 min after outreach is dispatched, and a
                   "still needed?" alert when a need crosses 3 hours without an update. Each fires
                   once, as the case or need crosses the mark inside the 5-minute window, so no
                   extra state is needed. It also sends the DoubleClaims metric, 0 included
- morning_report   07:00 IST: last night's metrics, written up by AI-5 (template if it is down)

Each job is a plain function with its dependencies passed in, plus a thin Lambda entry point.
"""

from __future__ import annotations

import json
import urllib.request
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from garmahat_contracts.enums import CaseStatus, NeedStatus
from garmahat_contracts.events import ColdNightPayload, Event, EventType
from garmahat_contracts.models import Case, Need, Task, Volunteer
from garmahat_contracts.rules import (
    COLD_NIGHT_THRESHOLD_C,
    FOLLOWUP_AFTER_MINUTES,
    IST,
    STALE_NEED_OLD_HOURS,
    night_of,
    night_window,
)

from . import clock, config, deps, invariants, metrics, notify, telemetry
from .ai_client import AiClient, AiUnavailable
from .db import Repo
from .matcher import age_hours

WINDOW = timedelta(minutes=5)  # must equal the night_watch schedule rate
OPEN_NEEDS = (NeedStatus.open, NeedStatus.partially_fulfilled)
_FORECAST = (
    "https://api.open-meteo.com/v1/forecast?latitude=28.61&longitude=77.21"
    "&hourly=temperature_2m&timezone=Asia%2FKolkata&forecast_days=2"
)


# --------------------------------------------------------------------------- Cold Night Mode
def tonight_min_c(now: datetime, fetch: Callable[[str], dict[str, Any]] | None = None) -> float:
    """Lowest forecast temperature tonight (18:00-08:00 IST), city centre only.
    WEATHER_TEMP_C pins it for the replay and the demo."""
    if config.env("WEATHER_TEMP_C"):
        return float(config.env("WEATHER_TEMP_C"))
    data = (fetch or _get_json)(_FORECAST)
    start, end = night_window(night_of(now))  # at 18:00 IST this is tonight
    temps = [
        float(t)
        for stamp, t in zip(data["hourly"]["time"], data["hourly"]["temperature_2m"], strict=True)
        if t is not None and start <= datetime.fromisoformat(stamp).replace(tzinfo=IST) < end
    ]
    if not temps:
        raise ValueError("the forecast does not cover tonight")
    return round(min(temps), 1)


def _get_json(url: str) -> dict[str, Any]:
    with urllib.request.urlopen(url, timeout=5) as resp:
        data: dict[str, Any] = json.load(resp)
    return data


def cold_night(
    repo: Repo,
    now: datetime,
    *,
    min_c: float,
    flag: Callable[[str | None], str | None],
    threshold_c: float = COLD_NIGHT_THRESHOLD_C,
) -> bool:
    """``flag(None)`` reads the SSM flag, ``flag("on"/"off")`` writes it. Returns whether it is on."""
    was_on = flag(None) == "on"
    on = min_c < threshold_c
    flag("on" if on else "off")
    payload = ColdNightPayload(forecast_min_c=min_c, threshold_c=threshold_c)
    if on or was_on:
        tx = repo.tx()
        tx.event(EventType.COLD_NIGHT_ON if on else EventType.COLD_NIGHT_OFF, "system", payload)
        tx.commit()
    if on:
        notify.alert(
            "Cold Night Mode is on",
            f"Tonight's forecast minimum is {min_c} °C (below {threshold_c} °C). Partners: please refresh "
            f"your needs for blankets and meals.\nआज रात न्यूनतम तापमान {min_c}°C है। कोल्ड नाइट मोड चालू: "
            "कृपया अपनी ज़रूरतें (कंबल, खाना) ऐप में अपडेट करें।",
        )
    return on


# --------------------------------------------------------------------------- follow-up and stale needs
def _first(events: list[Event], type_: EventType) -> datetime | None:
    times = [e.ts for e in events if e.type is type_]
    return min(times) if times else None


def follow_ups(repo: Repo, now: datetime, app_url: str = "") -> list[str]:
    """Ask the volunteer who went "did help arrive?" once the case is 60 min past dispatch."""
    due_after, due_before = (
        now - timedelta(minutes=FOLLOWUP_AFTER_MINUTES) - WINDOW,
        now - timedelta(minutes=FOLLOWUP_AFTER_MINUTES),
    )
    asked = []
    for case in repo.scan(Case):
        if case.followup_answer is not None or case.status not in (CaseStatus.outreach_dispatched, CaseStatus.closed):
            continue
        dispatched = _first(repo.query(Event, eq=("entity_id", case.case_id)), EventType.CASE_OUTREACH_DISPATCHED)
        if dispatched is None or not due_after <= dispatched < due_before:
            continue
        link = f"{app_url.rstrip('/')}/followup/{case.case_id}" if app_url else f"case {case.case_id}"
        text = f"Garmahat: did help arrive? {link}\nक्या मदद पहुँची? {link}"
        for task in repo.scan(Task):
            if task.case_id == case.case_id and task.volunteer_id:
                volunteer = repo.find(Volunteer, task.volunteer_id)
                if volunteer is not None:
                    notify.sms(notify.resolve_alias(volunteer.phone_alias), text)
        notify.telegram(text)
        asked.append(case.case_id)
    return asked


def stale_needs(repo: Repo, now: datetime) -> list[str]:
    """Needs that just crossed 3 h without an update: ask the coordinator to check them."""
    crossed = []
    for need in repo.scan(Need):
        if need.status not in OPEN_NEEDS:
            continue
        hours = age_hours(need, now)
        if STALE_NEED_OLD_HOURS <= hours < STALE_NEED_OLD_HOURS + WINDOW.total_seconds() / 3600:
            crossed.append(need.need_id)
    if crossed:
        notify.alert(
            "Needs may be stale",
            f"Not updated for {STALE_NEED_OLD_HOURS} h: {', '.join(crossed)}. Please ask the shelters if they "
            "are still needed.\nये ज़रूरतें 3 घंटे से अपडेट नहीं हुईं, कृपया पूछें कि अभी भी चाहिए या नहीं।",
        )
    return crossed


# --------------------------------------------------------------------------- double claims
def double_claims(repo: Repo, now: datetime) -> int:
    """Send the double claims of the last window to CloudWatch. Only new ones: the dashboard adds them up."""
    since = now - WINDOW
    events = [e for night in {night_of(since), night_of(now)} for e in metrics.events_for_night(repo, night)]
    before = invariants.double_claims(e for e in events if e.ts <= since)
    new = invariants.double_claims(e for e in events if e.ts <= now) - before
    telemetry.emit("DoubleClaims", new)
    return new


# --------------------------------------------------------------------------- morning report
def morning_report(repo: Repo, ai: AiClient, now: datetime) -> tuple[str, bool]:
    """Returns (text sent, whether the AI writer was used)."""
    night = night_of(now)  # before 08:00 IST this is the night that is ending
    m = metrics.night_metrics(metrics.events_for_night(repo, night), night)
    try:
        report = ai.report(m)
        text, used_ai = f"{report.text_en}\n\n{report.text_hi}", not report.used_template
    except AiUnavailable:
        text, used_ai = f"Night of {night}: " + json.dumps(m.model_dump(mode="json")), False
    notify.alert(f"Garmahat: the night of {night}", text)
    for to in filter(None, (a.strip() for a in config.env("REPORT_EMAILS").split(","))):
        notify.email(to, f"Garmahat: the night of {night}", text)
    return text, used_ai


# --------------------------------------------------------------------------- Lambda entry points
def _ssm_flag(value: str | None) -> str | None:
    name = config.env("COLD_NIGHT_PARAM")
    if not name:
        return None
    ssm = config.client("ssm", read_timeout=3)
    if value is None:
        try:
            current: str = ssm.get_parameter(Name=name)["Parameter"]["Value"]
            return current
        except Exception:
            return None
    ssm.put_parameter(Name=name, Value=value, Type="String", Overwrite=True)
    return value


def cold_night_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    now = clock.now()
    try:
        min_c = tonight_min_c(now)
    except Exception:
        notify.logger.exception("forecast unavailable; Cold Night Mode left as it was")
        return {"ran": False}
    return {"ran": True, "min_c": min_c, "on": cold_night(deps.get().repo, now, min_c=min_c, flag=_ssm_flag)}


def night_watch_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    repo, now = deps.get().repo, clock.now()
    return {
        "followups": follow_ups(repo, now, config.env("APP_URL")),
        "stale_needs": stale_needs(repo, now),
        "double_claims": double_claims(repo, now),
    }


def morning_report_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    d = deps.get()
    _, used_ai = morning_report(d.repo, d.ai, clock.now())
    return {"sent": True, "ai": used_ai}
