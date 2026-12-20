"""CORE-8: night metrics, FSSAI record, Cold Night, follow-ups, stale needs, morning report."""

from __future__ import annotations

import csv
import io
import json
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from conftest import COORDINATOR, Api, Clock
from garmahat_contracts import fixtures
from garmahat_contracts.enums import CaseStatus, FollowupAnswer, NeedStatus, Outcome, TaskKind, TaskStatus
from garmahat_contracts.events import CasePayload, Event, EventType, TaskPayload
from garmahat_contracts.models import Case, FoodLot, Need, NightMetrics, Task

from garmahat_core import clock, deps, metrics, notify, schedulers
from garmahat_core.ai_client import FakeAiClient
from garmahat_core.db import Repo

NIGHT = date(2026, 12, 17)


def night_events() -> list[Event]:
    return [Event.model_validate(e) for e in fixtures.load_raw("events_night.json")]


# Hand count of contracts/fixtures/events_night.json with the definitions in contracts/events.md:
# blankets 30 (tsk_01, items, blanket) + 1 kit blanket (tsk_03 outreach declined_helped) = 31;
# no meals delivered; FOOD_EXPIRED ofr_02 40 portions; cas_01 reported 20:00Z, helped 20:22Z -> 22.0;
# 0 merges of 1 case (a *possible* duplicate is not a merge); last stock 48 + 0 + 52 = 100 received.
EXPECTED = NightMetrics(
    night_of=NIGHT,
    blankets_delivered=31,
    meals_rescued=0,
    meals_expired=40,
    median_minutes_to_help=22.0,
    duplicate_pct=0.0,
    reroutes=0,
    declined_helped=1,
    double_claims=0,
    expired_food_delivered=0,
    ledger_balanced=True,
)


# --------------------------------------------------------------------------- metrics
def test_metrics_from_event_log() -> None:
    assert metrics.night_metrics(night_events(), NIGHT) == EXPECTED


def test_order_does_not_matter_and_other_nights_are_ignored() -> None:
    events = night_events()
    assert metrics.night_metrics(list(reversed(events)), NIGHT) == EXPECTED
    assert metrics.night_metrics(events, date(2026, 12, 18)).blankets_delivered == 0


def test_get_metrics_night_reads_the_by_night_index(api: Api, repo: Repo) -> None:
    for evt in night_events():
        repo.append_event(evt)
    reply = api("GET", "/metrics/night", night_of="2026-12-17")
    assert reply.status == 200
    assert NightMetrics.model_validate(reply.json) == EXPECTED


def test_metrics_default_to_the_current_night(api: Api, repo: Repo, now: Clock) -> None:
    now.at = datetime(2026, 12, 18, 1, 0, tzinfo=UTC)  # 06:30 IST: still the night of the 17th
    for evt in night_events():
        repo.append_event(evt)
    assert api("GET", "/metrics/night").json["night_of"] == "2026-12-17"


def test_bad_night_is_a_validation_error(api: Api) -> None:
    reply = api("GET", "/metrics/night", night_of="tonight")
    assert reply.status == 422 and reply.json["error"]["code"] == "VALIDATION_ERROR"


def _delivered(task: Task, at: datetime, **extra: Any) -> Event:
    payload = TaskPayload(task=task, volunteer_id=task.volunteer_id, **extra)
    return Event.model_validate(
        {"event_id": clock.new_event_id(), "entity_id": task.task_id, "entity_type": "task", "ts": at,
         "type": "TASK_DELIVERED", "payload": payload.model_dump(mode="json")}
    )  # fmt: skip


def meals_task(safe_until: datetime, **over: Any) -> Task:
    base = Task.model_validate(fixtures.load_raw("task_claimed.json"))
    lot = FoodLot.model_validate(fixtures.load_raw("food_lot_open.json"))
    return base.model_copy(
        update={"kind": TaskKind.meals, "offer_id": lot.offer_id, "item_type": None, "case_id": None,
                "safe_until": safe_until, "status": TaskStatus.delivered, **over}
    )  # fmt: skip


def test_meals_before_safe_until_count_and_late_ones_are_flagged() -> None:
    at = datetime(2026, 12, 17, 16, 0, tzinfo=UTC)
    on_time = _delivered(meals_task(at + timedelta(minutes=30)), at, delivered_qty=80)
    late = _delivered(meals_task(at - timedelta(minutes=1), task_id="tsk_late"), at, delivered_qty=20)
    m = metrics.night_metrics([on_time, late], NIGHT)
    assert m.meals_rescued == 80 and m.expired_food_delivered == 1


def test_merged_cases_are_left_out_of_time_to_help() -> None:
    events = night_events()
    case = CasePayload.model_validate(next(e for e in events if e.type is EventType.CASE_CREATED).payload).case
    merge = Event.model_validate(
        {"event_id": clock.new_event_id(), "entity_id": case.case_id, "entity_type": "case",
         "ts": "2026-12-17T20:05:00Z", "type": "CASE_MERGED",
         "payload": {"case": case.model_dump(mode="json"), "other_case_id": "cas_99"}}
    )  # fmt: skip
    m = metrics.night_metrics([*events, merge], NIGHT)
    assert m.median_minutes_to_help is None and m.duplicate_pct == 100.0


# --------------------------------------------------------------------------- FSSAI record
def test_fssai_record_csv(api: Api, repo: Repo) -> None:
    lot = FoodLot.model_validate(fixtures.load_raw("food_lot_open.json"))
    repo.put(lot)
    task = meals_task(datetime(2026, 12, 17, 21, 0, tzinfo=UTC))
    repo.put(task)
    repo.append_event(_delivered(task, datetime(2026, 12, 17, 20, 28, tzinfo=UTC), delivered_qty=80))
    reply = api("GET", f"/food-offers/{lot.offer_id}/fssai-record", auth=COORDINATOR)
    assert reply.status == 200 and reply.headers["Content-Type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(reply.text)))
    assert list(rows[0]) == ["donor", "recipient", "date", "items", "quantity", "time"]
    assert rows == [
        {"donor": lot.donor_ref, "recipient": task.drop.name, "date": "2026-12-18",
         "items": "; ".join(lot.dishes), "quantity": "80", "time": "01:58"}
    ]  # fmt: skip


def test_fssai_record_needs_a_login_and_a_real_lot(api: Api) -> None:
    assert api("GET", "/food-offers/ofr_01/fssai-record").status == 401
    assert api("GET", "/food-offers/ofr_nope/fssai-record", auth=COORDINATOR).status == 404


# --------------------------------------------------------------------------- Cold Night
class Flag:
    def __init__(self, value: str | None = None) -> None:
        self.value = value

    def __call__(self, value: str | None) -> str | None:
        if value is not None:
            self.value = value
        return self.value


def test_cold_night_triggers_below_7(repo: Repo, published: list[Event]) -> None:
    flag = Flag("off")
    assert schedulers.cold_night(repo, datetime(2026, 12, 17, 12, 30, tzinfo=UTC), min_c=5.5, flag=flag)
    assert flag.value == "on"
    assert [e.type for e in published] == [EventType.COLD_NIGHT_ON]
    assert published[0].payload == {"forecast_min_c": 5.5, "threshold_c": 7.0}


@pytest.mark.parametrize("min_c", [7.0, 11.1])
def test_cold_night_not_at_or_above_7(repo: Repo, published: list[Event], min_c: float) -> None:
    flag = Flag("off")
    assert not schedulers.cold_night(repo, datetime(2026, 12, 17, 12, 30, tzinfo=UTC), min_c=min_c, flag=flag)
    assert flag.value == "off" and published == []


def test_cold_night_turning_off_is_recorded(repo: Repo, published: list[Event]) -> None:
    schedulers.cold_night(repo, datetime(2026, 12, 18, 12, 30, tzinfo=UTC), min_c=9.0, flag=Flag("on"))
    assert [e.type for e in published] == [EventType.COLD_NIGHT_OFF]


def test_tonight_min_uses_only_tonights_hours(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("WEATHER_TEMP_C", raising=False)  # conftest pins 4 degC for the engine tests
    times = [f"2026-12-17T{h:02d}:00" for h in range(24)] + [f"2026-12-18T{h:02d}:00" for h in range(24)]
    temps = [2.0] * 18 + [9.0, 8.0, 7.5, 7.0, 6.8, 6.6] + [6.4, 6.0, 5.9, 6.1, 6.2, 6.3, 6.5, 6.9] + [1.0] * 16
    data = {"hourly": {"time": times, "temperature_2m": temps}}
    assert schedulers.tonight_min_c(datetime(2026, 12, 17, 12, 30, tzinfo=UTC), fetch=lambda _: data) == 5.9


def test_pinned_weather_wins(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WEATHER_TEMP_C", "4")
    assert schedulers.tonight_min_c(datetime(2026, 12, 17, 12, 30, tzinfo=UTC)) == 4.0


# --------------------------------------------------------------------------- follow-ups and stale needs
def _case_with_dispatch(repo: Repo, dispatched_at: datetime) -> Case:
    case = Case.model_validate(fixtures.load_raw("case_possible_duplicate.json")).model_copy(
        update={"status": CaseStatus.outreach_dispatched, "followup_answer": None, "case_id": "cas_77"}
    )
    repo.put(case)
    repo.append_event(
        Event.model_validate(
            {"event_id": clock.new_event_id(), "entity_id": case.case_id, "entity_type": "case", "ts": dispatched_at,
             "type": "CASE_OUTREACH_DISPATCHED", "payload": {"case": case.model_dump(mode="json")}}
        )
    )  # fmt: skip
    return case


def test_followup_is_asked_once_at_60_minutes(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[str] = []
    monkeypatch.setattr(notify, "telegram", lambda text: sent.append(text) or 1)
    dispatched = datetime(2026, 12, 17, 20, 0, tzinfo=UTC)
    _case_with_dispatch(repo, dispatched)
    assert schedulers.follow_ups(repo, dispatched + timedelta(minutes=59)) == []
    assert schedulers.follow_ups(repo, dispatched + timedelta(minutes=62), "https://app.example") == ["cas_77"]
    assert schedulers.follow_ups(repo, dispatched + timedelta(minutes=67)) == []  # not twice
    assert "https://app.example/followup/cas_77" in sent[0]


def test_answered_cases_are_not_asked(repo: Repo) -> None:
    dispatched = datetime(2026, 12, 17, 20, 0, tzinfo=UTC)
    case = _case_with_dispatch(repo, dispatched)
    repo.put(case.model_copy(update={"followup_answer": FollowupAnswer.yes}))
    assert schedulers.follow_ups(repo, dispatched + timedelta(minutes=62)) == []


def test_stale_need_alert_fires_as_it_crosses_3_hours(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    alerts: list[str] = []
    monkeypatch.setattr(notify, "alert", lambda subject, text: alerts.append(text))
    need = Need.model_validate(fixtures.load_raw("need_items.json")).model_copy(update={"status": NeedStatus.open})
    repo.put(need)
    assert schedulers.stale_needs(repo, need.updated_at + timedelta(hours=2, minutes=59)) == []
    assert schedulers.stale_needs(repo, need.updated_at + timedelta(hours=3, minutes=2)) == [need.need_id]
    assert schedulers.stale_needs(repo, need.updated_at + timedelta(hours=3, minutes=8)) == []
    assert need.need_id in alerts[0]


# --------------------------------------------------------------------------- double claims
def _emitted(out: str, name: str) -> list[float]:
    return [line[name] for line in map(json.loads, out.splitlines()) if name in line]


def test_each_double_claim_is_sent_to_cloudwatch_once(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    first = next(e for e in night_events() if e.type is EventType.TASK_CLAIMED)
    second = first.model_copy(update={"event_id": clock.new_event_id(), "ts": first.ts + timedelta(minutes=1)})
    repo.append_event(first)
    repo.append_event(second)
    assert schedulers.double_claims(repo, first.ts + timedelta(minutes=2)) == 1
    assert schedulers.double_claims(repo, first.ts + timedelta(minutes=7)) == 0  # not twice: the dashboard sums
    assert _emitted(capsys.readouterr().out, "DoubleClaims") == [1, 0]


def test_night_watch_reports_zero_double_claims(repo: Repo, now: Clock, capsys: pytest.CaptureFixture[str]) -> None:
    deps.override(deps.Deps(repo=repo, ai=FakeAiClient()))
    schedulers.night_watch_handler({}, None)
    assert _emitted(capsys.readouterr().out, "DoubleClaims") == [0]


# --------------------------------------------------------------------------- morning report
def test_morning_report_uses_the_ai_writer(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    alerts: list[tuple[str, str]] = []
    monkeypatch.setattr(notify, "alert", lambda subject, text: alerts.append((subject, text)))
    for evt in night_events():
        repo.append_event(evt)
    text, used_ai = schedulers.morning_report(repo, FakeAiClient(), datetime(2026, 12, 18, 1, 30, tzinfo=UTC))
    assert used_ai and alerts[0][0] == "Garmahat: the night of 2026-12-17"
    assert text == alerts[0][1]


def test_morning_report_without_ai_sends_the_numbers(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    alerts: list[str] = []
    monkeypatch.setattr(notify, "alert", lambda subject, text: alerts.append(text))
    text, used_ai = schedulers.morning_report(
        repo, FakeAiClient(failing={"report"}), datetime(2026, 12, 18, 1, 30, tzinfo=UTC)
    )
    assert not used_ai and '"blankets_delivered": 0' in text


# --------------------------------------------------------------------------- telegram
def test_telegram_only_to_the_team_chats(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    class Resp:
        def __enter__(self) -> Resp:
            return self

        def __exit__(self, *a: object) -> None:
            return None

    def fake_urlopen(request: Any, timeout: float) -> Resp:
        calls.append(request.data.decode())
        return Resp()

    monkeypatch.setattr(notify.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(notify, "_telegram_token", "T0KEN")
    assert notify.telegram("hi") == 0  # no chats configured: nothing is sent
    monkeypatch.setenv("TELEGRAM_CHAT_IDS", "111, 222")
    monkeypatch.setenv("TELEGRAM_TOKEN_PARAM", "/garmahat/test/telegram_bot_token")
    assert notify.telegram("नमस्ते") == 2
    assert '"chat_id": "111"' in calls[0] and '"chat_id": "222"' in calls[1]


def test_outcome_enum_used_by_metrics_exists() -> None:
    assert Outcome.declined_helped.value == "declined_helped"
