"""CORE-6: the real state machine definition, run locally against the fake clock."""

from __future__ import annotations

from datetime import timedelta

import pytest
from conftest import Api, Clock, events, need_items, need_meals, van
from garmahat_contracts import fixtures
from garmahat_contracts.enums import CaseStatus, FoodLotStatus, NeedStatus, TaskStatus
from garmahat_contracts.events import Event, EventType
from garmahat_contracts.models import Case, FoodLot, Kit, Need, StockLine, Task, Volunteer
from garmahat_contracts.rules import CLAIM_WAIT_SECONDS, DUSIB_WHATSAPP
from local_workflow import LocalWorkflow

from garmahat_core import claims, dispatch, lots, notify, sweep, tasks, telemetry, workflow
from garmahat_core.ai_client import FakeAiClient
from garmahat_core.db import Repo
from garmahat_core.refusal import Refusal, TaskConflict


def only_task(repo: Repo) -> Task:
    (row,) = tasks.live(repo)
    return row.value


def wait_out_offer(flow: LocalWorkflow, now: Clock) -> None:
    now.advance(seconds=CLAIM_WAIT_SECONDS)
    flow.tick()


def test_timeout_moves_to_next_candidate(flow: LocalWorkflow, seeded: Repo, now: Clock) -> None:
    need_items(seeded)
    dispatch.dispatch_need(seeded, "ned_0a")
    first = only_task(seeded)
    assert (first.offered_to, first.candidates_tried) == ("vol_02", 1)
    now.advance(seconds=CLAIM_WAIT_SECONDS - 1)
    flow.tick()
    assert only_task(seeded).offered_to == "vol_02"
    now.advance(seconds=1)
    flow.tick()
    second = only_task(seeded)
    assert second.offered_to not in (None, "vol_02")
    assert second.candidates_tried == 2
    assert events(seeded, first.task_id) == [
        EventType.TASK_OFFERED, EventType.TASK_TIMEOUT, EventType.TASK_OFFERED,
    ]  # fmt: skip


def test_three_timeouts_escalate(flow: LocalWorkflow, seeded: Repo, now: Clock) -> None:
    need_items(seeded)
    dispatch.dispatch_need(seeded, "ned_0a")
    for _ in range(3):
        wait_out_offer(flow, now)
    task = only_task(seeded)
    assert (task.status, task.candidates_tried) == (TaskStatus.escalated, 3)
    (execution,) = flow.executions.values()
    assert execution.history[-1] == "Escalated"


def test_offer_timeout_next_claim_deliver(flow: LocalWorkflow, api: Api, seeded: Repo, now: Clock) -> None:
    need_items(seeded)
    dispatch.dispatch_need(seeded, "ned_0a")
    wait_out_offer(flow, now)
    task = only_task(seeded)
    n = int((task.offered_to or "")[-2:])
    for action in ("claim", "pickup", "deliver"):
        body = {"volunteer_id": task.offered_to or task.volunteer_id, "version": task.version}
        reply = api("POST", f"/tasks/{task.task_id}/{action}", body, auth=van(n))
        assert reply.status == 200, reply.text
        task = seeded.get(Task, task.task_id)
    (execution,) = flow.executions.values()
    assert execution.done
    assert [s for s in execution.history if s not in ("PickCandidate", "WhatNext")] == [
        "OfferAndWait", "OfferTimedOut", "OfferAndWait", "WaitForDelivery", "WaitForDelivery", "Done",
    ]  # fmt: skip


def test_decline_asks_the_next_one_at_once(flow: LocalWorkflow, seeded: Repo) -> None:
    need_items(seeded)
    dispatch.dispatch_need(seeded, "ned_0a")
    task = only_task(seeded)
    tasks.decline(seeded, task.task_id, "vol_02", task.version)
    assert only_task(seeded).offered_to not in (None, "vol_02")


def test_release_is_offered_again_by_the_same_workflow(flow: LocalWorkflow, seeded: Repo) -> None:
    need_items(seeded)
    dispatch.dispatch_need(seeded, "ned_0a")
    claimed = claims.claim(seeded, only_task(seeded).task_id, "vol_02", 1)
    tasks.release(seeded, claimed.task_id, "vol_02", claimed.version)
    task = only_task(seeded)
    assert (task.status, task.candidates_tried) == (TaskStatus.offered, 1)
    assert task.offered_to not in (None, "vol_02")
    assert len(flow.executions) == 1


def test_coordinator_assigns_an_escalated_task(flow: LocalWorkflow, seeded: Repo, now: Clock) -> None:
    need_items(seeded)
    dispatch.dispatch_need(seeded, "ned_0a")
    for _ in range(3):
        wait_out_offer(flow, now)
    task = only_task(seeded)
    assigned = claims.assign(seeded, task.task_id, "vol_01", task.version)
    picked = tasks.pickup(seeded, task.task_id, "vol_01", assigned.version)
    tasks.deliver(seeded, task.task_id, "vol_01", picked.version)
    assert all(e.done for e in flow.executions.values())
    assert seeded.get(Need, "ned_0a").status is NeedStatus.fulfilled


def test_claimed_but_never_picked_up_goes_back_on_offer(flow: LocalWorkflow, seeded: Repo, now: Clock) -> None:
    need_items(seeded)
    dispatch.dispatch_need(seeded, "ned_0a")
    claims.claim(seeded, only_task(seeded).task_id, "vol_02", 1)
    now.advance(minutes=workflow.PICKUP_GRACE_MINUTES)
    flow.tick()
    task = only_task(seeded)
    assert task.status is TaskStatus.offered
    assert task.offered_to not in (None, "vol_02")


# --------------------------------------------------------------------------- food
def food_task(api: Api, repo: Repo) -> Task:
    need_meals(repo, 100)
    body = {**fixtures.load_raw("create_food_offer_request.json"), "cooked_at": "2026-12-17T17:00:00Z"}
    assert api("POST", "/food-offers", body).status == 201
    return only_task(repo)


def test_food_expires_not_delivered(flow: LocalWorkflow, api: Api, seeded: Repo, now: Clock) -> None:
    task = food_task(api, seeded)
    for _ in range(40):
        now.advance(minutes=3)
        flow.tick()
        sweep.run(seeded)
    assert seeded.get(Task, task.task_id).status is TaskStatus.expired
    lot = seeded.get(FoodLot, task.offer_id or "")
    assert (lot.status, lot.portions_delivered) == (FoodLotStatus.expired_unclaimed, 0)
    (expired,) = [e for e in seeded.query(Event, eq=("entity_id", lot.offer_id)) if e.type is EventType.FOOD_EXPIRED]
    assert expired.payload["portions"] == 80
    assert telemetry.metrics_for(expired) == {"MealsExpired": 80}


def test_food_on_the_van_past_safe_until_cannot_be_handed_over(
    flow: LocalWorkflow, api: Api, seeded: Repo, now: Clock
) -> None:
    task = food_task(api, seeded)
    claimed = claims.claim(seeded, task.task_id, "vol_04", task.version)
    picked = tasks.pickup(seeded, task.task_id, "vol_04", claimed.version)
    now.advance(hours=2)
    with pytest.raises(Refusal) as exc:
        tasks.deliver(seeded, task.task_id, "vol_04", picked.version)
    assert exc.value.code.value == "TOO_LATE"
    assert seeded.get(Task, task.task_id).status is TaskStatus.expired
    assert EventType.TASK_DELIVERED not in events(seeded, task.task_id)
    assert seeded.get(FoodLot, task.offer_id or "").status is FoodLotStatus.expired_unclaimed
    assert all(e.done for e in flow.executions.values())


def test_food_delivered_in_time(flow: LocalWorkflow, api: Api, seeded: Repo, now: Clock) -> None:
    task = food_task(api, seeded)
    claimed = claims.claim(seeded, task.task_id, "vol_04", task.version)
    picked = tasks.pickup(seeded, task.task_id, "vol_04", claimed.version)
    now.advance(minutes=20)
    tasks.deliver(seeded, task.task_id, "vol_04", picked.version, delivered_qty=58)
    lot = seeded.get(FoodLot, task.offer_id or "")
    assert (lot.status, lot.portions_delivered) == (FoodLotStatus.delivered, 58)
    assert lot.status_reason == "22 portions were not delivered in time."
    assert seeded.get(Need, "ned_0m").meals_fulfilled == 58


def test_lot_settle_is_idempotent(flow: LocalWorkflow, api: Api, seeded: Repo, now: Clock) -> None:
    task = food_task(api, seeded)
    now.advance(hours=3)
    sweep.run(seeded)
    for _ in range(3):
        lots.settle(seeded, task.offer_id or "")
    assert events(seeded, task.offer_id or "").count(EventType.FOOD_EXPIRED) == 1


# --------------------------------------------------------------------------- outreach
def outreach_task(api: Api, repo: Repo) -> Task:
    assert api("POST", "/reports", {"lat": 28.5689, "lng": 77.2069}, files={}).status == 201
    return only_task(repo)


def picked_outreach(repo: Repo, task: Task, vol: str = "vol_03") -> Task:
    claimed = claims.claim(repo, task.task_id, vol, task.version)
    assert claimed.pickup.name == "Van 3 kit"
    return tasks.pickup(repo, task.task_id, vol, claimed.version)


def test_declined_helped_consumes_van_kit(
    flow: LocalWorkflow, api: Api, seeded: Repo, now: Clock, capsys: pytest.CaptureFixture[str]
) -> None:
    picked = picked_outreach(seeded, outreach_task(api, seeded))
    now.advance(minutes=20)
    body = {"volunteer_id": "vol_03", "version": picked.version, "outcome": "declined_helped"}
    reply = api("POST", f"/tasks/{picked.task_id}/deliver", body, auth=van(3))
    assert (reply.status, reply.json["outcome"]) == (200, "declined_helped")
    assert seeded.get(Volunteer, "vol_03").kit == Kit(blankets=9, meals=9)
    case = seeded.get(Case, picked.case_id or "")
    assert (case.status, case.outcome) == (CaseStatus.closed, reply.json["outcome"])
    assert '"MinutesToHelp": 20.0' in capsys.readouterr().out


def test_empty_kit_is_409_and_changes_nothing(flow: LocalWorkflow, api: Api, seeded: Repo) -> None:
    picked = picked_outreach(seeded, outreach_task(api, seeded))
    van3 = seeded.get(Volunteer, "vol_03")
    seeded.put(van3.model_copy(update={"kit": Kit(blankets=0, meals=4)}))
    body = {"volunteer_id": "vol_03", "version": picked.version, "outcome": "declined_helped"}
    reply = api("POST", f"/tasks/{picked.task_id}/deliver", body, auth=van(3))
    assert (reply.status, reply.json["error"]["code"]) == (409, "KIT_EMPTY")
    assert reply.json["current"]["status"] == "picked"
    assert seeded.get(Volunteer, "vol_03").kit.meals == 4
    assert seeded.get(Case, picked.case_id or "").status is CaseStatus.outreach_dispatched


def test_outreach_needs_an_outcome(flow: LocalWorkflow, api: Api, seeded: Repo) -> None:
    picked = picked_outreach(seeded, outreach_task(api, seeded))
    body = {"volunteer_id": "vol_03", "version": picked.version}
    reply = api("POST", f"/tasks/{picked.task_id}/deliver", body, auth=van(3))
    assert (reply.status, reply.json["error"]["details"]) == (422, {"fields": {"outcome": "Field required"}})


def test_claim_with_an_empty_kit(flow: LocalWorkflow, api: Api, seeded: Repo) -> None:
    task = outreach_task(api, seeded)
    with pytest.raises(TaskConflict) as exc:
        claims.claim(seeded, task.task_id, "vol_04", task.version)
    assert exc.value.code.value == "KIT_EMPTY"


def test_person_keeps_being_offered_until_morning(flow: LocalWorkflow, api: Api, seeded: Repo, now: Clock) -> None:
    """Nobody accepts for hours: new tries all night, then the case closes honestly with no outcome."""
    case_id = outreach_task(api, seeded).case_id or ""
    for _ in range(12 * 10):
        now.advance(minutes=5)
        flow.tick()
        sweep.run(seeded)
    attempts = [e for e in seeded.scan(Event) if e.type is EventType.TASK_ESCALATED]
    assert len(attempts) >= 3
    case = seeded.get(Case, case_id)
    assert (case.status, case.outcome) == (CaseStatus.closed, None)
    assert tasks.live(seeded) == []


# --------------------------------------------------------------------------- notifications
@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str | None, str]]:
    box: list[tuple[str | None, str]] = []
    monkeypatch.setattr(notify, "sms", lambda to, text: box.append((to, text)) or True)
    monkeypatch.setattr(notify, "allow_list", lambda: ["+10000000001", "+10000000002"])
    return box


def test_offer_sms_includes_hindi_audio_link(
    flow: LocalWorkflow, seeded: Repo, sent: list[tuple[str | None, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("API_BASE_URL", "https://api.test")
    need_items(seeded)
    dispatch.dispatch_need(seeded, "ned_0a")
    ((to, text),) = sent
    assert to == "+10000000002"  # Van 2 -> team-phone-2
    assert "https://api.test/media?key=media/" in text
    assert "Kasturba Nagar" in text


def test_offer_sms_still_goes_out_without_tts(
    flow: LocalWorkflow, seeded: Repo, ai: FakeAiClient, sent: list[tuple[str | None, str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    monkeypatch.setenv("API_BASE_URL", "https://api.test")
    ai.failing.add("tts")
    need_items(seeded)
    dispatch.dispatch_need(seeded, "ned_0a")
    ((_, text),) = sent
    assert "कोई अपना" in text
    assert "http" not in text


def test_sms_never_leaves_the_allow_list(monkeypatch: pytest.MonkeyPatch) -> None:
    class Sns:
        sent: list[str] = []  # noqa: RUF012

        def publish(self, **kwargs: str) -> None:
            self.sent.append(kwargs["PhoneNumber"])

    sns = Sns()
    monkeypatch.setattr(notify.config, "client", lambda *a, **k: sns)
    monkeypatch.setattr(notify, "allow_list", lambda: ["+10000000001"])
    assert notify.sms("+10000000001", "hi") is True
    assert notify.sms(DUSIB_WHATSAPP, "hi") is False
    assert notify.sms(None, "hi") is False
    assert notify.resolve_alias("team-phone-9") is None
    assert sns.sent == ["+10000000001"]


def test_donor_hears_where_the_blanket_went(
    flow: LocalWorkflow, api: Api, seeded: Repo, now: Clock, sent: list[tuple[str | None, str]]
) -> None:
    from test_intake import COLLECTION, donate

    code = donate(api, notify={"channel": "sms", "to": "+10000000001"})["item_code"]
    api("POST", f"/items/{code}/scan", {"event": "received", "site_id": "sit_cp_02"}, auth=COLLECTION)
    need_items(seeded, 10)
    dispatch.dispatch_need(seeded, "ned_0a")
    task = only_task(seeded)
    assert task.item_codes == [code]
    claimed = claims.claim(seeded, task.task_id, "vol_02", task.version)
    picked = tasks.pickup(seeded, task.task_id, "vol_02", claimed.version)
    now.advance(minutes=42)
    tasks.deliver(seeded, task.task_id, "vol_02", picked.version)
    assert sent[-1][0] == "+10000000001"
    assert f"{code} reached Shelter 01" in sent[-1][1]
    assert "11:42 PM" in sent[-1][1]
    timeline = api("GET", f"/items/{code}").json
    assert timeline["item"]["status"] == "delivered"
    assert [e["type"] for e in timeline["timeline"]][-2:] == ["ITEM_PICKED", "ITEM_DELIVERED"]


def test_sweep_expires_old_needs_and_frees_stock(flow: LocalWorkflow, seeded: Repo, now: Clock) -> None:
    need_items(seeded, deadline=now.at + timedelta(minutes=30))
    dispatch.dispatch_need(seeded, "ned_0a")
    for _ in range(12):
        now.advance(minutes=5)
        flow.tick()
        sweep.run(seeded)
    assert seeded.get(Need, "ned_0a").status is NeedStatus.expired
    assert seeded.get(StockLine, ("sit_cp_02", "blanket#adult")).available == 48
